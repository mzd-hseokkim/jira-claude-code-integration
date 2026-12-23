#!/usr/bin/env node

/**
 * PreToolUse Hook: enforce role-based write limits for greenlight stages.
 *
 * Why: the implementation session must not change tests (TA-COM-AGT-005), and the
 * verification session must not change code (SD-COM-VER-003). Each stage writes its
 * role to the worktree-local .greenlight-context.json `activeRole` and clears it at the end.
 * AGENT_ROLE env (used by the 03 test-automation reference hook) wins when set.
 *
 *   implementer  — writes to test files are denied
 *   verifier     — every write is denied except work/<KEY>/evidence/
 *   test-writer / none — allowed. 단, 역할 표시가 없어도 test-write가 끝난 태스크(completedSteps에
 *                        test-write, done 전)에서는 테스트 파일 쓰기를 막는다 (v0.87.0) — 단계 사이에
 *                        launcher 세션이 테스트를 고치거나 옮기는 길을 닫는다
 *
 * apply_patch (Codex): targets come from the patch's file headers.
 * Bash/PowerShell: only explicit write targets are judged (>, >>, tee, sed -i,
 * Set-Content/Add-Content/Out-File) plus the path arguments of rm, mv, git rm,
 * git mv, del, Remove-Item, Move-Item. 따옴표와 heredoc 안의 글은 명령으로 보지 않는다.
 * 그 밖의 방법으로 고친 테스트는 guard-task-commands.js가 커밋에서 잡는다.
 *
 * context는 cwd에서 위로 올라가며 찾고, 경로는 context가 있는 폴더 기준으로 판정한다.
 * context 파일이 깨져 역할을 알 수 없으면 저장소 안의 쓰기를 모두 거부한다.
 *
 * Input (stdin): {"tool_name": "...", "tool_input": {...}, "cwd": "..."}
 * Output: PreToolUse deny decision, or nothing (allow).
 */

const fs = require('fs');
const path = require('path');
const { findContext, nativePath } = require('./read-context');
const { record } = require('./deny-log');
const { contextPath, CONTEXT, OLD_CONTEXT } = require('../../scripts/names');

const TEST_FILE = [
  /(^|\/)(test|tests|__tests__)\//,
  /(^|\/)src\/test\//,
  /\.(test|spec)\.[^/]+$/,
  /(^|\/)test_[^/]*\.py$/,
  /_test\.(py|go)$/,
];
const EVIDENCE = /(^|\/)work\/[^/]+\/evidence\//;

const EDIT_TOOLS = new Set(['Edit', 'Write', 'MultiEdit', 'NotebookEdit']);
const PATCH_TARGET = /^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$/gm;
// 아래 패턴은 mask()가 따옴표 안의 글을 자리표(\u0001N\u0001)로 바꾼 명령에 적용한다
const SHELL_TARGETS = [
  /(?:^|[^0-9&>])>>?\s*([^\s"';&|<>]+)/g,
  /\btee\s+(?:-a\s+)?([^\s"';&|]+)/g,
  /\bsed\s+-i(?:\S*)?\s+\S+\s+([^\s"';&|]+)/g,
  /\b(?:Set-Content|Add-Content|Out-File)\b[^\n;|]*?(?:-(?:Path|FilePath)\s+)?(\u0001\d+\u0001)/gi,
];
// 삭제·이동: 명령 뒤의 경로 인자 전부가 대상이다 (옵션은 제외)
const SHELL_REMOVE = /(?:^|[;&|\n(]\s*)(?:git\s+)?(?:rm|mv|del|Remove-Item|Move-Item)\s+([^;&|\n)]+)/gi;

// → {role, root}. root는 context가 있는 폴더(없으면 cwd)이고 경로 판정의 기준이다.
function readRole(cwd) {
  const found = findContext(cwd);
  const root = found ? found.dir : cwd;
  if (process.env.AGENT_ROLE) return { role: process.env.AGENT_ROLE, root };
  if (!found) return { role: null, root };
  if (found.broken) return { role: 'unknown', root };
  const c = found.ctx;
  if (c.activeRole) return { role: c.activeRole, root };
  const steps = Array.isArray(c.completedSteps) ? c.completedSteps : [];
  return { role: typeof c.taskId === 'string' && steps.includes('test-write') && !steps.includes('done') ? 'implementer' : null, root };
}

// 따옴표 안의 글을 자리표로 바꾸고 heredoc 본문을 지운다. unmask는 자리표를 원래 글로 되돌린다.
function mask(command) {
  const quoted = [];
  const text = command
    .replace(/<<-?\s*(['"]?)(\w+)\1[\s\S]*?\n\s*\2\b/g, ' ')
    .replace(/@(['"])[\s\S]*?\n\1@/g, ' ')
    .replace(/"((?:[^"\\]|\\.)*)"|'([^']*)'/g, (_, a, b) => `\u0001${quoted.push(a === undefined ? b : a) - 1}\u0001`);
  return { text, unmask: (s) => s.replace(/\u0001(\d+)\u0001/g, (_, i) => quoted[i]) };
}

function isTestFile(r) {
  return !r.startsWith('work/') && TEST_FILE.some((re) => re.test(r));
}

// 저장소 밖(/tmp, scratchpad 등)은 판정 대상이 아니다 — PR 본문 임시 파일(pr-body.md)이 여기 쓰인다
const inside = (r) => r !== '..' && !r.startsWith('../') && !path.isAbsolute(r);

function targets(input, cwd, root) {
  const rel = (p) => path.relative(root, path.resolve(cwd, nativePath(p))).split(path.sep).join('/');
  const ti = input.tool_input || {};
  if (EDIT_TOOLS.has(input.tool_name)) {
    const p = ti.file_path || ti.notebook_path;
    return p ? [rel(p)].filter(inside) : [];
  }
  if (input.tool_name === 'apply_patch') {
    // Codex: 편집 대상은 패치 본문의 파일 헤더에만 있다
    return [...(ti.command || '').matchAll(PATCH_TARGET)].map((m) => rel(m[1].trim())).filter(inside);
  }
  if (input.tool_name !== 'Bash' && input.tool_name !== 'PowerShell') return [];
  const out = [];
  const { text, unmask } = mask(ti.command || '');
  for (const re of SHELL_TARGETS) {
    for (const m of text.matchAll(re)) {
      const p = unmask(m[1]);
      const r = rel(p);
      if (inside(r) && p !== '/dev/null' && p !== '$null') out.push(r);
    }
  }
  for (const m of text.matchAll(SHELL_REMOVE)) {
    for (const arg of m[1].trim().split(/\s+/)) {
      const p = unmask(arg);
      if (!p || p.startsWith('-')) continue;
      const r = rel(p);
      if (inside(r)) out.push(r);
    }
  }
  return out;
}

function main() {
  let input;
  try {
    input = JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch {
    return;
  }
  const cwd = input.cwd || process.cwd();
  // 옛 이름의 context가 있는 폴더에 새 이름으로 또 만들면 큐와 자격증명이 두 파일로 갈라진다
  const made = input.tool_name === 'Write' && String((input.tool_input || {}).file_path || '');
  if (made && path.basename(made) === CONTEXT) {
    const file = path.resolve(cwd, nativePath(made));
    if (contextPath(path.dirname(file)) !== file) {
      record(input, { guard: 'test-files', rule: 'context-second-name' });
      process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny',
        permissionDecisionReason: `이 폴더의 context 파일은 ${OLD_CONTEXT}이다(옛 이름, 계속 쓴다). 새로 만들지 말고 그 파일을 읽고 고친다.` } }));
      return;
    }
  }
  const { role, root } = readRole(cwd);
  if (role !== 'implementer' && role !== 'verifier' && role !== 'unknown') return;

  const files = targets(input, cwd, root);
  const blocked = role === 'implementer'
    ? files.filter(isTestFile)
    : role === 'verifier' ? files.filter((r) => !EVIDENCE.test(r)) : files;
  if (blocked.length === 0) return;

  const reason = role === 'implementer'
    ? `구현 세션은 테스트 파일을 고치지 않는다 (TA-COM-AGT-005): ${blocked.join(', ')}. ` +
      '테스트가 틀렸다고 판단되면 멈추고 사유를 보고한다 — 테스트는 test-write 단계(`/greenlight test-write`)만 고친다.'
    : role === 'verifier'
      ? `검증 세션은 코드를 고치지 않는다 (SD-COM-VER-003): ${blocked.join(', ')}. ` +
        'work/<KEY>/evidence/ 아래 증거 파일만 쓴다.'
      : `${contextPath(root)}을 읽지 못해 이 세션의 역할을 확인할 수 없다. 파일을 쓰지 않고 멈춘 뒤 ` +
        'context 파일이 깨졌다고 보고한다 — 사람이 파일을 고치거나 지워야 한다.';
  const rule = role === 'implementer' ? 'implementer-writes-test' : role === 'verifier' ? 'verifier-writes-code' : 'context-broken';
  record(input, { guard: 'test-files', rule, files: blocked });
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason: reason,
    },
  }));
}

if (require.main === module) main();

module.exports = { isTestFile };
