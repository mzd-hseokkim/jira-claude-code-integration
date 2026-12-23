#!/usr/bin/env node

/**
 * PreToolUse Hook: block the agent from writing records that only a person may write.
 *
 * Why: scripts/sdlc-gate.py accepts a PR comment line `APPROVE <intent|spec|plan> <sha>`
 * from an approver account as the artifact approval (SD-COM-GAT-005). A local agent
 * usually runs `gh` under the same account as the developer, so it could post that
 * line itself. Agents must not approve (SD-COM-ROL-002), so:
 *   - `gh pr review --approve` is denied
 *   - gh / curl / pms-cli calls whose command text or body file carries the token are denied
 *     (SHA 자리에 `$변수`를 넣은 줄도 같다)
 *   - 질문의 답(`ANSWER Q-NN <번호>`), 사전 위임(`DELEGATE defaultable`), 수정 요청(`FIX <고칠 것>`)
 *     줄이 든 글을 PR·이슈에 쓰는 호출도 거부한다
 *   - 본문 파일을 읽지 못하면 내용을 확인할 수 없으므로 거부한다
 * A placeholder such as `APPROVE plan <SHA>` has no hex SHA and passes.
 *
 * Input (stdin): {"tool_name": "Bash"|"PowerShell", "tool_input": {"command": "..."}, "cwd": "..."}
 * Output: PreToolUse deny decision, or nothing (allow).
 */

const fs = require('fs');
const os = require('os');
const path = require('path');
const { nativePath } = require('./read-context');
const { record } = require('./deny-log');

const TOKEN = /\bAPPROVE\s+(intent|spec|plan)\s+(?:[0-9a-f]{7,40}\b|\$[\w{(])/i;
const CHANNEL = /\b(gh|curl|pms-cli\.py|jira-cli\.py|Invoke-RestMethod|Invoke-WebRequest|irm|iwr)\b/i;
const GH_OPTS = '(?:-\\S+(?:[ \\t]+[^-\\s]\\S*)?\\s+)*';
const GH_APPROVE = new RegExp(`\\bgh\\s+${GH_OPTS}pr\\s+${GH_OPTS}review\\b[^\\n;&|]*(--approve\\b|\\s-a\\b)`);
const TAG = '<[a-zA-Z/][^<>\\n]*>(?:&nbsp;)*';   // HTML 본문(Easy Redmine)에서는 태그 바로 뒤도 줄의 시작이다
const LINE_HEAD = '(?:^|\\n|\\\\n|["\'=]|' + TAG + ')[ \\t]*(?:[-*+>][ \\t]+)?[*_`]*(?:\\[~[^\\]\\n]*\\][ \\t,:]*)*[ \\t*_`{]*';   // 사람 언급 뒤에 이어 쓴 줄도 본다
// 수정 요청도 사람만 쓴다 — sdlc-gate.py가 `FIX <고칠 것>`으로 시작하는 줄을 사람의 요청으로 읽는다
const FIX_LINE = /(?:^|\n|\\n|["'=]|<[a-zA-Z/][^<>\n]*>(?:&nbsp;)*)[ \t]*(?:[-*+][ \t]+)?\**FIX\**(?:[ \t]*:|[ \t])[ \t]*\S/;
// 질문의 답과 사전 위임 — pms-cli.py가 사람의 코멘트에서 읽는 줄
const HUMAN_LINE = new RegExp(`${LINE_HEAD}(?:ANSWER[ \\t:]+Q-?\\d|DELEGATE[ \\t]+defaultable\\b)`, 'i');
const PR_WRITE = /\bgh\s+(?:-\S+\s+\S+\s+)*(?:pr\s+(?:comment|review)|issue\s+comment|api)\b|\b(?:curl|Invoke-RestMethod|Invoke-WebRequest|irm|iwr)\b/i;
const BODY_FILES = [
  /(?:--body-file|--input)(?:\s+|=)(?:"([^"]+)"|'([^']+)'|(\S+))/g,
  /\s-F\s+(?:"([^"=]+)"|'([^'=]+)'|([^\s"'=]+))(?=\s|$)/g, // gh pr·issue의 -F <파일>. `-F key=value`는 필드다
  /\s(?:-d|--data(?:-binary|-urlencode)?|--json|-[fF]|--field|--form)\s+["']?(?:[\w.[\]-]+=)?@()()([^\s"']+)/g,
];

function deny(input, rule, reason) {
  record(input, { guard: 'approval', rule });
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason: reason,
    },
  }));
}

// 본문 파일 경로 → 읽을 수 있는 절대 경로. 셸 변수가 남으면 null.
function resolveFile(cwd, raw) {
  let p = raw
    .replace(/^~(?=[\\/]|$)/, os.homedir())
    .replace(/\$\{(\w+)\}|\$env:(\w+)|\$(\w+)|%(\w+)%/g, (m, a, b, c, d) => process.env[a || b || c || d] || m);
  if (/[$%`]/.test(p)) return null;
  return path.resolve(cwd, nativePath(p));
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
  const command = ((input.tool_input && input.tool_input.command) || '').replace(/[\\`]\r?\n/g, ' ');

  // 승인 명령은 따옴표·heredoc 밖에 있을 때만 명령이다 (커밋 메시지나 파일 본문에 적힌 글은 제외)
  const bare = command
    .replace(/<<-?\s*(['"]?)(\w+)\1[\s\S]*?\n\s*\2\b/g, ' ')
    .replace(/@(['"])[\s\S]*?\n\1@/g, ' ')
    .replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, ' QUOTED ');
  if (GH_APPROVE.test(bare)) {
    return deny(input, 'gh-pr-approve', '에이전트는 PR을 승인하지 않는다 (SD-COM-ROL-002). 승인은 코드 오너가 직접 한다.');
  }
  if (!CHANNEL.test(command)) return;

  const writesPr = PR_WRITE.test(command);
  const texts = [command];
  const unreadable = [];
  const cwd = input.cwd || process.cwd();
  for (const re of BODY_FILES) {
    for (const m of command.matchAll(re)) {
      const raw = m[1] || m[2] || (m[3] || '').replace(/[;&|)]+$/, '');
      if (raw === '-') continue; // stdin — heredoc이면 본문이 명령 안에 있다
      const file = resolveFile(cwd, raw);
      try {
        texts.push(fs.readFileSync(file, 'utf8'));
      } catch {
        // 같은 명령이 만드는 파일이면 본문이 명령 안에 있다
        if (command.split(raw).length <= 2) unreadable.push(raw);
      }
    }
  }

  if (texts.some((t) => TOKEN.test(t))) {
    return deny(input, 'approve-token', '승인 토큰(APPROVE <intent|spec|plan> <SHA>)이 든 글은 쓸 수 없다 — 승인은 승인자가 본인 계정으로 남긴다 ' +
      '(SD-COM-GAT-005, ROL-002). 승인 요청에는 `APPROVE plan <SHA>`처럼 SHA 자리를 비운 안내와 SHA를 따로 적는다.');
  }
  if (writesPr && texts.some((t) => HUMAN_LINE.test(t))) {
    return deny(input, 'answer-delegate-line', '답(`ANSWER Q-NN <번호>`)과 위임(`DELEGATE defaultable`) 줄은 사람이 Jira에 직접 남긴다. 에이전트는 쓸 수 없다. ' +
      '받은 답을 알릴 때는 다른 말로 시작한다.');
  }
  if (writesPr && texts.some((t) => FIX_LINE.test(t))) {
    return deny(input, 'fix-line', '`FIX`로 시작하는 줄은 사람이 PR에 남기는 수정 요청이라 에이전트가 쓸 수 없다. 알릴 내용이면 다른 말로 시작한다.');
  }
  if (unreadable.length) {
    deny(input, 'body-file-unreadable', `본문 파일을 읽지 못해 내용을 확인할 수 없다: ${unreadable.join(', ')}. 파일을 먼저 만들고, 변수 없이 실제 경로(절대 경로 권장)를 적어 다시 실행한다.`);
  }
}

main();
