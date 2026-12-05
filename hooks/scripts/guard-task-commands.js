#!/usr/bin/env node

/**
 * PreToolUse Hook: jira-task 작업 중에 에이전트가 실행하면 안 되는 명령을 거부한다.
 *
 * Why: 아래 규칙은 스킬 본문에 문장으로만 있었고 에이전트가 건너뛸 수 있었다.
 *   - 커밋은 단계가 만든 파일만 명시적으로 add한다 → `git add -A|--all|-u|.`, `git commit -a` 거부
 *   - pre-commit·pre-push 훅을 건너뛰지 않는다 → `git commit -n|--no-verify`, `git push --no-verify` 거부
 *   - draft 해제와 머지는 사람이 한다 (SD-COM-ROL-003, ROL-005) → `gh pr ready`, `gh pr merge` 거부
 *   - 산출물은 lint를 통과해야 커밋한다 → work/<KEY>/{intent,spec,plan}.md를 올리는 `git commit`에
 *     `sdlc-gate.py lint --key <KEY>`를 돌려 exit 1이면 거부 (v0.84.0)
 *   - 검증이 끝난 뒤 코드를 바꾸면 검증 기록이 맞지 않는다 → `verify`가 기록된 worktree에서
 *     `work/<KEY>/` 밖 파일을 올리는 `git commit` 거부. 검증 기록을 먼저 지워야 한다 (v0.87.0)
 *
 * 적용 범위: cwd(또는 상위)의 `.jira-context.json`이 진행 중인 태스크의 context일 때만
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

const MAX_UPWARD_LEVELS = 6;
const ADD_ALL = new Set(['.', './', ':/', '*', '--all', '--update']);
const GIT_GLOBAL_WITH_VALUE = new Set(['-C', '-c', '--git-dir', '--work-tree']);

function activeTask(cwd) {
  let dir = cwd;
  for (let i = 0; i <= MAX_UPWARD_LEVELS; i++) {
    try {
      const c = JSON.parse(fs.readFileSync(path.join(dir, '.jira-context.json'), 'utf8'));
      const done = Array.isArray(c.completedSteps) && c.completedSteps.includes('done');
      if (typeof c.taskId !== 'string' || done) return null;
      return { taskId: c.taskId, verified: Array.isArray(c.completedSteps) && c.completedSteps.includes('verify') };
    } catch {
      // 이 디렉터리에는 context가 없다 — 위로 올라간다
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return null;
}

function segments(command) {
  return command
    .replace(/<<-?\s*(['"]?)(\w+)\1[\s\S]*?\n\s*\2\b/g, ' ') // heredoc 본문
    .replace(/@(['"])[\s\S]*?\n\1@/g, ' ') // PowerShell here-string
    .replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, ' QUOTED ')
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

  if (t[0] === 'gh' && t[1] === 'pr' && (t[2] === 'ready' || t[2] === 'merge')) {
    if (t[2] === 'ready' && t.includes('--undo')) return null;
    return t[2] === 'ready'
      ? '에이전트는 draft를 풀지 않는다 (SD-COM-ROL-005). 검증 결과를 보고하고, `gh pr ready`는 작업 담당자가 실행한다.'
      : '에이전트는 PR을 머지하지 않는다 (SD-COM-ROL-003). 머지는 코드 오너가 한다.';
  }
  if (t[0] !== 'git') return null;

  t = t.slice(1);
  while (t[0] && t[0].startsWith('-')) t = t.slice(GIT_GLOBAL_WITH_VALUE.has(t[0]) ? 2 : 1);
  const [sub, ...args] = t;

  if (sub === 'add' && args.some((a) => ADD_ALL.has(a) || shortFlag(a, 'A') || shortFlag(a, 'u'))) {
    return '이번 단계가 만들거나 바꾼 파일만 경로를 적어 add한다 — `git add -A`·`--all`·`-u`·`.`는 쓰지 않는다. ' +
      '`git status --short`로 대상을 확인하고 `git add <파일…>`로 올린다.';
  }
  if (sub === 'commit') {
    if (args.includes('--no-verify') || args.some((a) => shortFlag(a, 'n'))) {
      return 'pre-commit 훅을 건너뛰지 않는다 (`--no-verify`·`-n` 금지). 훅이 막으면 멈추고 훅 출력을 보고한다.';
    }
    if (args.includes('--all') || args.some((a) => shortFlag(a, 'a'))) {
      return '`git commit -a`는 추적 중인 변경을 전부 올린다. 이번 단계의 파일만 `git add <파일…>`로 올린 뒤 커밋한다.';
    }
  }
  if (sub === 'push' && args.includes('--no-verify')) {
    return 'pre-push 훅을 건너뛰지 않는다 (`--no-verify` 금지). 훅이 막으면 멈추고 훅 출력을 보고한다.';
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

// verify가 기록된 뒤 work/<KEY>/ 밖 파일을 커밋하면 verification.md가 실제 코드와 달라진다.
// 스테이징된 파일과 같은 명령의 `git add <경로>`를 본다.
function afterVerify(segs, cwd, taskId) {
  const git = (...a) => spawnSync('git', a, { cwd, encoding: 'utf8' });
  const prefix = git('rev-parse', '--show-prefix');
  if (prefix.status !== 0) return null;
  const files = (git('diff', '--cached', '--name-only').stdout || '').split('\n').map((f) => f.trim()).filter(Boolean);
  for (const tokens of segs) {
    let t = tokens.slice();
    while (/^[A-Za-z_]\w*=/.test(t[0] || '')) t.shift();
    if (t[0] !== 'git') continue;
    t = t.slice(1);
    while (t[0] && t[0].startsWith('-')) t = t.slice(GIT_GLOBAL_WITH_VALUE.has(t[0]) ? 2 : 1);
    if (t[0] !== 'add') continue;
    for (const a of t.slice(1)) {
      if (a.startsWith('-') || a === 'QUOTED') continue;
      files.push(path.posix.normalize(prefix.stdout.trim() + a.replace(/\\/g, '/')));
    }
  }
  const outside = files.filter((f) => !f.startsWith(`work/${taskId}/`));
  if (!outside.length) return null;
  return `검증(verify)이 끝난 뒤에 코드를 바꾸는 커밋이다: ${outside.slice(0, 5).join(', ')}. 이대로 올리면 검증 결과가 실제 코드와 달라진다. ` +
    `먼저 검증 기록을 지운다 — \`jira-context-update.py ${taskId} - - <worktree ctx> <aggregate ctx> --remove-step verify\`. ` +
    `수정은 구현 단계(\`/jira-task impl ${taskId}\`, auto는 fixItems)에 맡기고, 끝나면 \`/jira-task verify ${taskId}\`로 다시 검증한다.`;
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
  const lintReason = committing ? artifactLint(command, input.cwd || process.cwd(), taskId) : null;
  const verifyReason = committing && task.verified ? afterVerify(segs, input.cwd || process.cwd(), taskId) : null;
  for (const reason of [...segs.map(judge), lintReason, verifyReason]) {
    if (!reason) continue;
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
