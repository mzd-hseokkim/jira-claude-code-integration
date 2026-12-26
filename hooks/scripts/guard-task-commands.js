#!/usr/bin/env node

/**
 * PreToolUse Hook: greenlight 작업 중에 에이전트가 실행하면 안 되는 명령을 거부한다.
 *
 * Why: 아래 규칙은 스킬 본문에 문장으로만 있었고 에이전트가 건너뛸 수 있었다.
 *   - 커밋은 단계가 만든 파일만 명시적으로 add한다 → `git add -A|--all|-u|.`, `git commit -a` 거부
 *   - pre-commit·pre-push 훅을 건너뛰지 않는다 → `git commit -n|--no-verify`, `git push --no-verify` 거부
 *   - draft 해제와 머지는 사람이 한다 (SD-COM-ROL-003, ROL-005) → `gh pr ready`, `gh pr merge` 거부
 *   - 산출물은 lint를 통과해야 커밋한다 → work/<KEY>/{intent,spec,plan}.md를 올리는 `git commit`에
 *     `sdlc-gate.py lint --key <KEY>`를 돌려 exit 1이면 거부 (v0.84.0)
 *   - 검증이 끝난 뒤 코드를 바꾸면 검증 기록이 맞지 않는다 → `verify`가 기록된 worktree에서
 *     `work/<KEY>/` 밖 파일을 올리는 `git commit` 거부. 검증 기록을 먼저 지워야 한다 (v0.87.0)
 *   - 테스트는 올바른 이유로 실패할 때만 커밋한다 → test-writer가 테스트 파일을 올리는 `git commit`은
 *     `test-failure-check.py`가 남긴 판정 기록의 내용 해시와 파일마다 같아야 한다 (v0.89.0)
 *   - 테스트는 test-write 단계만 고친다 → test-write가 끝난 뒤 test-writer가 아닌 세션이 테스트 파일을
 *     올리는 `git commit` 거부. 셸로 고친 테스트(`git checkout <rev> -- tests/…` 등)를 여기서 잡는다
 *   - context 파일이 깨져 있으면 커밋을 거부한다 — 위 판정을 할 수 없는 상태다
 *
 * 적용 범위: cwd(또는 상위)의 `.greenlight-context.json`이 진행 중인 태스크의 context일 때만
 * (`taskId`가 있고 `done`이 기록되지 않음). 플러그인을 설치만 한 저장소의 일반 작업과
 * 메인 레포의 aggregate(`tasks[]`)는 판정하지 않는다.
 *
 * 따옴표·heredoc 안의 글(커밋 메시지, PR 본문)은 명령으로 보지 않는다.
 *
 * Input (stdin): {"tool_name": "Bash"|"PowerShell", "tool_input": {"command": "..."}, "cwd": "..."}
 * Output: PreToolUse deny decision, or nothing (allow).
 */

const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { isTestFile } = require('./guard-test-files');
const { findContext } = require('./read-context');
const { record } = require('./deny-log');
const { contextPath } = require('../../scripts/names');

const ADD_ALL = new Set(['.', './', ':/', '*', '--all', '--update']);
const GIT_GLOBAL_WITH_VALUE = new Set(['-C', '-c', '--git-dir', '--work-tree']);
const GH_WITH_VALUE = new Set(['-R', '--repo', '--hostname']);

function activeTask(cwd) {
  const found = findContext(cwd);
  if (!found) return null;
  if (found.broken) return { broken: contextPath(found.dir) };
  const c = found.ctx;
  const steps = Array.isArray(c.completedSteps) ? c.completedSteps : [];
  if (typeof c.taskId !== 'string' || steps.includes('done')) return null;
  return {
    taskId: c.taskId,
    verified: steps.includes('verify'),
    testsWritten: steps.includes('test-write'),
    role: c.activeRole || null,
  };
}

function segments(command) {
  return command
    .replace(/<<-?\s*(['"]?)(\w+)\1[\s\S]*?\n\s*\2\b/g, ' ') // heredoc 본문
    .replace(/@(['"])[\s\S]*?\n\1@/g, ' ') // PowerShell here-string
    .replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, ' QUOTED ')
    .replace(/[\\`]\r?\n/g, ' ') // 줄 이어 쓰기
    .replace(/[(){}`]/g, ' ')
    .split(/\n|;|&&|\|\||\||&/)
    .map((s) => s.trim().split(/\s+/))
    .filter((t) => t[0]);
}

const shortFlag = (token, letter) => /^-[a-zA-Z]+$/.test(token) && token.includes(letter);

function isCommit(tokens) {
  let t = tokens.slice();
  while (/^[A-Za-z_]\w*=/.test(t[0] || '')) t.shift();
  if (t[0] !== 'git') return false;
  t = t.slice(1);
  while (t[0] && t[0].startsWith('-')) t = t.slice(GIT_GLOBAL_WITH_VALUE.has(t[0]) ? 2 : 1);
  return t[0] === 'commit';
}

function judge(tokens) {
  let t = tokens.slice();
  while (/^[A-Za-z_]\w*=/.test(t[0] || '')) t.shift(); // VAR=x git …

  if (t[0] === 'gh') {
    // `gh -R o/r pr merge`처럼 옵션이 앞에 와도 하위 명령을 찾는다
    const pos = [];
    for (let i = 1; i < t.length; i++) {
      if (GH_WITH_VALUE.has(t[i])) i++;
      else if (!t[i].startsWith('-')) pos.push(t[i]);
    }
    const merge = ['gh-pr-merge', '에이전트는 PR을 머지하지 않는다 (SD-COM-ROL-003). 머지는 코드 오너가 한다.'];
    if (pos[0] === 'pr' && (pos[1] === 'ready' || pos[1] === 'merge')) {
      if (pos[1] === 'ready' && t.includes('--undo')) return null;
      return pos[1] === 'ready'
        ? ['gh-pr-ready', '에이전트는 draft를 풀지 않는다 (SD-COM-ROL-005). 검증 결과를 보고하고, `gh pr ready`는 작업 담당자가 실행한다.']
        : merge;
    }
    const put = t.some((a, i) => /^(-X|--method)$/.test(a) ? /^put$/i.test(t[i + 1] || '') : /^(-X|--method=)put$/i.test(a));
    if (pos[0] === 'api' && put && pos.some((p) => /\/pulls\/\d+\/merge\b/.test(p))) return merge;
    return null;
  }
  if (t[0] !== 'git') return null;

  t = t.slice(1);
  while (t[0] && t[0].startsWith('-')) t = t.slice(GIT_GLOBAL_WITH_VALUE.has(t[0]) ? 2 : 1);
  const [sub, ...args] = t;

  if (sub === 'add' && args.some((a) => ADD_ALL.has(a) || shortFlag(a, 'A') || shortFlag(a, 'u'))) {
    return ['git-add-all', '이번 단계가 만들거나 바꾼 파일만 경로를 적어 add한다 — `git add -A`·`--all`·`-u`·`.`는 쓰지 않는다. ' +
      '`git status --short`로 대상을 확인하고 `git add <파일…>`로 올린다.'];
  }
  if (sub === 'commit') {
    if (args.includes('--no-verify') || args.some((a) => shortFlag(a, 'n'))) {
      return ['commit-no-verify', 'pre-commit 훅을 건너뛰지 않는다 (`--no-verify`·`-n` 금지). 훅이 막으면 멈추고 훅 출력을 보고한다.'];
    }
    if (args.includes('--all') || args.some((a) => shortFlag(a, 'a'))) {
      return ['commit-all', '`git commit -a`는 추적 중인 변경을 전부 올린다. 이번 단계의 파일만 `git add <파일…>`로 올린 뒤 커밋한다.'];
    }
  }
  if (sub === 'push' && args.includes('--no-verify')) {
    return ['push-no-verify', 'pre-push 훅을 건너뛰지 않는다 (`--no-verify` 금지). 훅이 막으면 멈추고 훅 출력을 보고한다.'];
  }
  return null;
}

// 산출물(intent·spec·plan)을 올리는 커밋이면 sdlc-gate.py lint --key를 돌려 위반 시 거부한다.
// approach 지침의 lint 호출을 에이전트가 건너뛰거나 --key를 빼도 커밋에서 막힌다.
const ARTIFACT = (taskId) => new RegExp(`(?:^|[\\s"'/])(work/${taskId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/(?:intent|spec|plan)\\.md)\\b`, 'g');

function artifactLint(command, cwd, taskId) {
  const files = new Set([...command.matchAll(ARTIFACT(taskId))].map((m) => m[1]));
  const top = spawnSync('git', ['rev-parse', '--show-toplevel'], { cwd, encoding: 'utf8' });
  if (top.status !== 0) return null;
  cwd = top.stdout.trim();
  const staged = spawnSync('git', ['diff', '--cached', '--name-only', '--', `work/${taskId}/`], { cwd, encoding: 'utf8' });
  for (const f of (staged.stdout || '').split('\n')) {
    if (/\/(intent|spec|plan)\.md$/.test(f.trim())) files.add(f.trim());
  }
  const exists = [...files].filter((f) => fs.existsSync(path.join(cwd, f)));
  if (!exists.length) return null;
  const script = path.join(__dirname, '..', '..', 'scripts', 'sdlc-gate.py');
  for (const py of ['python3', 'python']) {
    const p = spawnSync(py, [script, 'lint', '--key', taskId, ...exists], { cwd, encoding: 'utf8' });
    let out;
    try { out = JSON.parse(p.stdout); } catch { continue; } // 인터프리터가 없거나 스텁이면 다음 후보
    if (p.status !== 1 || !out || out.ok !== false) return null;
    const lines = (out.findings || []).slice(0, 5)
      .map((f) => `${f.file}:${f.line}${f.rule ? ` [${f.rule}]` : ''} ${f.message || out.howto || ''}`.trim());
    return `산출물 lint 위반 — 고친 뒤 다시 커밋한다 (open-questions는 고치지 말고 approach Step 2.5로 묻는다):\n${lines.join('\n')}`;
  }
  return null; // python이 없으면 막지 않는다
}

// 같은 명령의 `git add <경로>` 인자 (옵션·따옴표 제외)
function addArgs(segs) {
  const out = [];
  for (const tokens of segs) {
    let t = tokens.slice();
    while (/^[A-Za-z_]\w*=/.test(t[0] || '')) t.shift();
    if (t[0] !== 'git') continue;
    t = t.slice(1);
    while (t[0] && t[0].startsWith('-')) t = t.slice(GIT_GLOBAL_WITH_VALUE.has(t[0]) ? 2 : 1);
    if (t[0] !== 'add') continue;
    out.push(...t.slice(1).filter((a) => !a.startsWith('-') && a !== 'QUOTED'));
  }
  return out;
}

// verify가 기록된 뒤 work/<KEY>/ 밖 파일을 커밋하면 verification.md가 실제 코드와 달라진다.
// 스테이징된 파일과 같은 명령의 `git add <경로>`를 본다.
function afterVerify(segs, cwd, taskId) {
  const git = (...a) => spawnSync('git', a, { cwd, encoding: 'utf8' });
  const prefix = git('rev-parse', '--show-prefix');
  if (prefix.status !== 0) return null;
  const files = (git('diff', '--cached', '--name-only').stdout || '').split('\n').map((f) => f.trim()).filter(Boolean);
  for (const a of addArgs(segs)) files.push(path.posix.normalize(prefix.stdout.trim() + a.replace(/\\/g, '/')));
  const outside = files.filter((f) => !f.startsWith(`work/${taskId}/`));
  if (!outside.length) return null;
  return `검증(verify)이 끝난 뒤에 코드를 바꾸는 커밋이다: ${outside.slice(0, 5).join(', ')}. 이대로 올리면 검증 결과가 실제 코드와 달라진다. ` +
    `먼저 검증 기록을 지운다 — \`context-update.py ${taskId} - - <worktree ctx> <aggregate ctx> --remove-step verify\`. ` +
    `수정은 구현 단계(\`/greenlight impl ${taskId}\`, auto는 fixItems)에 맡기고, 끝나면 \`/greenlight verify ${taskId}\`로 다시 검증한다.`;
}

// test-write가 끝난 뒤에는 test-writer만 테스트 파일을 커밋한다. 편집 도구와 리다이렉트는
// guard-test-files.js가 막고, 그 밖의 방법으로 바뀐 테스트는 스테이징된 파일로 여기서 잡는다.
function testsAfterTestWrite(segs, cwd) {
  const git = (...a) => (spawnSync('git', ['-c', 'core.quotepath=off', ...a], { cwd, encoding: 'utf8' }).stdout || '')
    .split('\n').map((f) => f.trim()).filter(Boolean);
  const args = addArgs(segs);
  const files = new Set([
    ...git('diff', '--cached', '--name-only', '--no-renames'),
    ...(args.length ? git('ls-files', '--full-name', '-m', '-o', '-d', '--exclude-standard', '--', ...args) : []),
  ]);
  const tests = [...files].filter(isTestFile);
  if (!tests.length) return null;
  return `test-write가 끝난 뒤에 테스트 파일을 바꾸는 커밋이다: ${tests.slice(0, 5).join(', ')}. 테스트는 test-write 단계만 고친다 ` +
    '(TA-COM-AGT-005). 테스트 변경을 커밋에서 빼고(`git restore --staged --worktree <파일>`), 테스트가 틀렸다고 판단되면 멈추고 사유를 보고한다.';
}

// test-writer가 올리는 테스트 파일(스테이징됨 + 같은 명령의 add 대상)마다 test-failure-check.py가
// exit 0으로 남긴 내용 해시와 같아야 한다. 판정 뒤 테스트를 고쳤으면 다시 판정해야 한다.
function testFailureCheck(segs, cwd) {
  const top = spawnSync('git', ['rev-parse', '--show-toplevel', '--absolute-git-dir'], { cwd, encoding: 'utf8' });
  if (top.status !== 0) return null;
  const [root, gitDir] = top.stdout.trim().split('\n');
  const git = (dir, ...a) => (spawnSync('git', ['-c', 'core.quotepath=off', ...a], { cwd: dir, encoding: 'utf8' }).stdout || '')
    .split('\n').map((f) => f.trim()).filter(Boolean);
  const args = addArgs(segs);
  const files = new Set([
    ...git(root, 'diff', '--cached', '--name-only', '--diff-filter=d'),
    ...(args.length ? git(cwd, 'ls-files', '--full-name', '-m', '-o', '--exclude-standard', '--', ...args) : []),
  ]);
  const tests = [...files].filter((f) => isTestFile(f) && fs.existsSync(path.join(root, f)));
  if (!tests.length) return null;
  let recorded = {};
  try {
    recorded = JSON.parse(fs.readFileSync(path.join(gitDir, 'test-failure-check.json'), 'utf8')).files || {};
  } catch {
    // 판정 기록이 없다 — 아래에서 전부 미판정으로 거부한다
  }
  const hashes = git(root, 'hash-object', '--', ...tests);
  const unchecked = tests.filter((f, i) => recorded[f] !== hashes[i]);
  if (!unchecked.length) return null;
  return `실패 원인을 스크립트로 판정하지 않았거나 판정 뒤 바뀐 테스트 파일이다: ${unchecked.slice(0, 5).join(', ')}. ` +
    '새로 쓰거나 고친 테스트를 JUnit XML 보고서를 내게 실행하고 `test-failure-check.py <보고서…> --tests <테스트 파일…>`이 ' +
    'exit 0일 때 커밋한다 (test-write Step 3).';
}

function main() {
  let input;
  try {
    input = JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch {
    return;
  }
  const tool = input.tool_name || '';
  if (tool !== 'Bash' && tool !== 'PowerShell') return;
  const command = (input.tool_input && input.tool_input.command) || '';
  if (!/\b(git|gh)\b/.test(command)) return;

  const task = activeTask(input.cwd || process.cwd());
  if (!task) return;
  const { taskId } = task;

  const segs = segments(command);
  const committing = segs.some(isCommit);
  if (task.broken) {
    const hit = segs.map(judge).find(Boolean) || (committing
      ? ['context-broken', `${task.broken}을 읽지 못해 이 작업의 단계와 역할을 확인할 수 없다. 커밋하지 않고 멈춘 뒤 context 파일이 깨졌다고 보고한다.`]
      : null);
    if (hit) {
      const [rule, reason] = hit;
      record(input, { guard: 'task-commands', rule });
      process.stdout.write(JSON.stringify({
        hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason: reason },
      }));
    }
    return;
  }
  const lintReason = committing ? artifactLint(command, input.cwd || process.cwd(), taskId) : null;
  const verifyReason = committing && task.verified ? afterVerify(segs, input.cwd || process.cwd(), taskId) : null;
  const testReason = committing && task.role === 'test-writer' ? testFailureCheck(segs, input.cwd || process.cwd()) : null;
  const roleReason = committing && task.role !== 'test-writer' && (task.role === 'implementer' || task.testsWritten)
    ? testsAfterTestWrite(segs, input.cwd || process.cwd()) : null;
  const found = [
    ...segs.map(judge),
    lintReason && ['artifact-lint', lintReason],
    verifyReason && ['commit-after-verify', verifyReason],
    testReason && ['test-failure-unchecked', testReason],
    roleReason && ['test-after-test-write', roleReason],
  ];
  for (const hit of found) {
    if (!hit) continue;
    const [rule, reason] = hit;
    record(input, { guard: 'task-commands', rule });
    process.stdout.write(JSON.stringify({
      hookSpecificOutput: {
        hookEventName: 'PreToolUse',
        permissionDecision: 'deny',
        permissionDecisionReason: `${reason} (${taskId} 작업 중)`,
      },
    }));
    return;
  }
}

main();
