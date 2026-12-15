#!/usr/bin/env node

/**
 * PreToolUse Hook: enforce role-based write limits for jira-task stages.
 *
 * Why: the implementation session must not change tests (TA-COM-AGT-005), and the
 * verification session must not change code (SD-COM-VER-003). Each stage writes its
 * role to the worktree-local .jira-context.json `activeRole` and clears it at the end.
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
 * git mv, del, Remove-Item, Move-Item. The role file itself is editable by the agent;
 * CI and the review checklist are the final check.
 *
 * Input (stdin): {"tool_name": "...", "tool_input": {...}, "cwd": "..."}
 * Output: PreToolUse deny decision, or nothing (allow).
 */

const fs = require('fs');
const path = require('path');
const { record } = require('./deny-log');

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
const SHELL_TARGETS = [
  /(?:^|[^0-9&>])>>?\s*["']?([^\s"';&|<>]+)/g,
  /\btee\s+(?:-a\s+)?["']?([^\s"';&|]+)/g,
  /\bsed\s+-i(?:\S*)?\s+(?:'[^']*'|"[^"]*"|\S+)\s+["']?([^\s"';&|]+)/g,
  /\b(?:Set-Content|Add-Content|Out-File)\b[^\n;|]*?(?:-(?:Path|FilePath)\s+)?["']([^"']+)["']/gi,
];
// 삭제·이동: 명령 뒤의 경로 인자 전부가 대상이다 (옵션은 제외)
const SHELL_REMOVE = /(?:^|[;&|\n(]\s*)(?:git\s+)?(?:rm|mv|del|Remove-Item|Move-Item)\s+([^;&|\n)]+)/gi;

function readRole(cwd) {
  if (process.env.AGENT_ROLE) return process.env.AGENT_ROLE;
  try {
    const c = JSON.parse(fs.readFileSync(path.join(cwd, '.jira-context.json'), 'utf8'));
    if (c.activeRole) return c.activeRole;
    const steps = Array.isArray(c.completedSteps) ? c.completedSteps : [];
    return typeof c.taskId === 'string' && steps.includes('test-write') && !steps.includes('done') ? 'implementer' : null;
  } catch {
    return null;
  }
}

function rel(cwd, p) {
  return path.relative(cwd, path.resolve(cwd, p)).split(path.sep).join('/');
}

function isTestFile(r) {
  return !r.startsWith('work/') && TEST_FILE.some((re) => re.test(r));
}

// 저장소 밖(/tmp, scratchpad 등)은 판정 대상이 아니다 — PR 본문 임시 파일(pr-body.md)이 여기 쓰인다
const inside = (r) => r !== '..' && !r.startsWith('../') && !path.isAbsolute(r);

function targets(input, cwd) {
  const ti = input.tool_input || {};
  if (EDIT_TOOLS.has(input.tool_name)) {
    const p = ti.file_path || ti.notebook_path;
    return p ? [rel(cwd, p)].filter(inside) : [];
  }
  if (input.tool_name === 'apply_patch') {
    // Codex: 편집 대상은 패치 본문의 파일 헤더에만 있다
    return [...(ti.command || '').matchAll(PATCH_TARGET)].map((m) => rel(cwd, m[1].trim())).filter(inside);
  }
  if (input.tool_name !== 'Bash' && input.tool_name !== 'PowerShell') return [];
  const out = [];
  for (const re of SHELL_TARGETS) {
    for (const m of (ti.command || '').matchAll(re)) {
      const r = rel(cwd, m[1]);
      if (inside(r) && m[1] !== '/dev/null' && m[1] !== '$null') out.push(r);
    }
  }
  for (const m of (ti.command || '').matchAll(SHELL_REMOVE)) {
    for (const arg of m[1].trim().split(/\s+/)) {
      const p = arg.replace(/^["']|["']$/g, '');
      if (!p || p.startsWith('-')) continue;
      const r = rel(cwd, p);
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
  const role = readRole(cwd);
  if (role !== 'implementer' && role !== 'verifier') return;

  const files = targets(input, cwd);
  const blocked = role === 'implementer'
    ? files.filter(isTestFile)
    : files.filter((r) => !EVIDENCE.test(r));
  if (blocked.length === 0) return;

  const reason = role === 'implementer'
    ? `구현 세션은 테스트 파일을 고치지 않는다 (TA-COM-AGT-005): ${blocked.join(', ')}. ` +
      '테스트가 틀렸다고 판단되면 멈추고 사유를 보고한다 — 테스트는 test-write 단계(`/jira-task test-write`)만 고친다.'
    : `검증 세션은 코드를 고치지 않는다 (SD-COM-VER-003): ${blocked.join(', ')}. ` +
      'work/<KEY>/evidence/ 아래 증거 파일만 쓴다.';
  record(input, { guard: 'test-files', rule: role === 'implementer' ? 'implementer-writes-test' : 'verifier-writes-code', files: blocked });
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
