#!/usr/bin/env node

/**
 * PreToolUse Hook: jira-task 작업 중에 에이전트가 실행하면 안 되는 명령을 거부한다.
 *
 * Why: 아래 규칙은 스킬 본문에 문장으로만 있었고 에이전트가 건너뛸 수 있었다.
 *   - 커밋은 단계가 만든 파일만 명시적으로 add한다 → `git add -A|--all|-u|.`, `git commit -a` 거부
 *   - pre-commit·pre-push 훅을 건너뛰지 않는다 → `git commit -n|--no-verify`, `git push --no-verify` 거부
 *   - draft 해제와 머지는 사람이 한다 (SD-COM-ROL-003, ROL-005) → `gh pr ready`, `gh pr merge` 거부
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

const MAX_UPWARD_LEVELS = 6;
const ADD_ALL = new Set(['.', './', ':/', '*', '--all', '--update']);
const GIT_GLOBAL_WITH_VALUE = new Set(['-C', '-c', '--git-dir', '--work-tree']);

function activeTask(cwd) {
  let dir = cwd;
  for (let i = 0; i <= MAX_UPWARD_LEVELS; i++) {
    try {
      const c = JSON.parse(fs.readFileSync(path.join(dir, '.jira-context.json'), 'utf8'));
      const done = Array.isArray(c.completedSteps) && c.completedSteps.includes('done');
      return typeof c.taskId === 'string' && !done ? c.taskId : null;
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

  const taskId = activeTask(input.cwd || process.cwd());
  if (!taskId) return;

  for (const tokens of segments(command)) {
    const reason = judge(tokens);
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
