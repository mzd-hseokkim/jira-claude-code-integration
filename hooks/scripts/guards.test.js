const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

// 테스트의 hook 실행이 사용자의 guard 기록에 섞이지 않게 한다
const GUARD_LOG = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'guard-log-')), 'guard-log.jsonl');
process.env.JIRA_GUARD_LOG = GUARD_LOG;

function run(script, input, env = {}) {
  const e = { ...process.env, ...env };
  if (!('AGENT_ROLE' in env)) delete e.AGENT_ROLE;
  const p = spawnSync(process.execPath, [path.join(__dirname, script)], { input: JSON.stringify(input), env: e, encoding: 'utf8' });
  return p.stdout ? JSON.parse(p.stdout).hookSpecificOutput.permissionDecision : 'allow';
}

function workdir(role) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'guard-'));
  if (role) fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify({ activeRole: role }));
  return d;
}

const bash = (command, cwd) => ({ tool_name: 'Bash', tool_input: { command }, cwd });
const edit = (file_path, cwd) => ({ tool_name: 'Edit', tool_input: { file_path }, cwd });

// ─── guard-worktree-remove ───────────────────────────────────────────────

// process.platform을 바꿔 hook을 실행한다 (-r preload).
function runOn(platform, script, input) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'guard-platform-'));
  const preload = path.join(d, 'platform.js');
  fs.writeFileSync(preload, `Object.defineProperty(process, 'platform', { value: ${JSON.stringify(platform)} });\n`);
  const p = spawnSync(process.execPath, ['-r', preload, path.join(__dirname, script)], { input: JSON.stringify(input), encoding: 'utf8' });
  return p.stdout ? JSON.parse(p.stdout).hookSpecificOutput.permissionDecision : 'allow';
}

test('W1: Windows에서 git worktree remove → deny (Bash·PowerShell, 옵션·체인 포함)', () => {
  assert.equal(runOn('win32', 'guard-worktree-remove.js', bash('git worktree remove ../p_worktree/K-1')), 'deny');
  assert.equal(runOn('win32', 'guard-worktree-remove.js', bash('cd .. && git -C repo worktree remove --force K-1')), 'deny');
  assert.equal(runOn('win32', 'guard-worktree-remove.js', { tool_name: 'PowerShell', tool_input: { command: 'git worktree remove K-1' } }), 'deny');
});

test('W2: 다른 worktree 명령과 clean-worktree.py → allow', () => {
  assert.equal(runOn('win32', 'guard-worktree-remove.js', bash('git worktree list')), 'allow');
  assert.equal(runOn('win32', 'guard-worktree-remove.js', bash('git worktree add ../p_worktree/K-1 -b feature/K-1')), 'allow');
  assert.equal(runOn('win32', 'guard-worktree-remove.js', bash('python3 scripts/clean-worktree.py K-1')), 'allow');
});

test('W3: macOS·Linux에서는 git이 링크를 따라가지 않으므로 allow', () => {
  assert.equal(runOn('darwin', 'guard-worktree-remove.js', bash('git worktree remove ../wt')), 'allow');
  assert.equal(runOn('linux', 'guard-worktree-remove.js', bash('git worktree remove --force ../wt')), 'allow');
});

// ─── guard-approval ──────────────────────────────────────────────────────

test('A1: gh pr comment에 승인 토큰 → deny', () => {
  assert.equal(run('guard-approval.js', bash('gh pr comment 7 --body "APPROVE plan 3f1b7d5"')), 'deny');
});

test('A2: SHA 자리를 비운 안내 → allow', () => {
  assert.equal(run('guard-approval.js', bash('gh pr comment 7 --body "APPROVE plan <SHA> (SHA = 3f1b7d5)"')), 'allow');
});

test('A3: gh pr review --approve → deny', () => {
  assert.equal(run('guard-approval.js', bash('gh pr review 7 --approve')), 'deny');
});

test('A4: body-file 안의 토큰 → deny', () => {
  const d = workdir();
  fs.writeFileSync(path.join(d, 'c.md'), '검토함\nAPPROVE spec abcdef0\n');
  assert.equal(run('guard-approval.js', bash('gh pr comment 7 --body-file c.md', d)), 'deny');
});

test('A5: gh·curl이 아닌 명령은 판정하지 않음', () => {
  assert.equal(run('guard-approval.js', bash('grep "APPROVE plan 3f1b7d5" tests/x.py')), 'allow');
});

// ─── guard-test-files ────────────────────────────────────────────────────

test('T1: implementer가 테스트 파일 Edit → deny', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'src/order.test.ts'), d)), 'deny');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'tests/test_order.py'), d)), 'deny');
});

test('T2: implementer가 운영 코드·spec.md Edit → allow', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'src/order.ts'), d)), 'allow');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'work/K-1/spec.md'), d)), 'allow');
});

test('T3: implementer가 Bash 리다이렉트로 테스트 파일 쓰기 → deny', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', bash('echo x >> src/__tests__/a.js', d)), 'deny');
  assert.equal(run('guard-test-files.js', bash("sed -i 's/a/b/' tests/test_x.py", d)), 'deny');
  assert.equal(run('guard-test-files.js', bash('npm test > /tmp/out.log 2>&1', d)), 'allow');
});

test('T4: verifier는 evidence만 쓸 수 있음', () => {
  const d = workdir('verifier');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'src/order.ts'), d)), 'deny');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'work/K-1/evidence/verification.md'), d)), 'allow');
  assert.equal(run('guard-test-files.js', bash('npm test 2>&1 | tee work/K-1/evidence/test.log', d)), 'allow');
});

test('T5: test-writer와 역할 없음 → allow', () => {
  assert.equal(run('guard-test-files.js', edit('tests/test_x.py', workdir('test-writer'))), 'allow');
  assert.equal(run('guard-test-files.js', edit('tests/test_x.py', workdir())), 'allow');
});

test('T6: AGENT_ROLE 환경변수가 파일보다 우선', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'tests/test_x.py'), d), { AGENT_ROLE: 'test-writer' }), 'allow');
});

test('T7: Codex apply_patch는 패치 헤더의 경로로 판정', () => {
  const patch = (body, cwd) => ({ tool_name: 'apply_patch', tool_input: { command: `*** Begin Patch\n${body}\n*** End Patch` }, cwd });
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', patch('*** Update File: tests/test_x.py\n@@\n-a\n+b', d)), 'deny');
  assert.equal(run('guard-test-files.js', patch(`*** Add File: ${path.join(d, 'src', 'a.test.ts')}\n+x`, d)), 'deny');
  assert.equal(run('guard-test-files.js', patch('*** Update File: src/a.ts\n*** Move to: tests/test_a.py', d)), 'deny');
  assert.equal(run('guard-test-files.js', patch('*** Update File: src/order.py\n@@\n-a\n+b', d)), 'allow');
  const v = workdir('verifier');
  assert.equal(run('guard-test-files.js', patch('*** Add File: work/K-1/evidence/verification.md\n+x', v)), 'allow');
  assert.equal(run('guard-test-files.js', patch('*** Update File: src/order.py\n@@\n-a\n+b', v)), 'deny');
});

test('T9: implementer가 테스트 파일을 지우거나 옮기면 → deny', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', bash('rm -f tests/test_x.py', d)), 'deny');
  assert.equal(run('guard-test-files.js', bash('npm test && git rm src/order.test.ts', d)), 'deny');
  assert.equal(run('guard-test-files.js', bash('git mv tests/test_x.py tests/skip_x.txt', d)), 'deny');
  assert.equal(run('guard-test-files.js', bash('mv src/a.ts src/__tests__/a.ts', d)), 'deny');
  assert.equal(run('guard-test-files.js', { tool_name: 'PowerShell', tool_input: { command: 'Remove-Item "tests/test_x.py"' }, cwd: d }), 'deny');
});

test('T10: 운영 코드 삭제·이동, rm이 아닌 명령 → allow / verifier는 evidence 밖 삭제 deny', () => {
  const d = workdir('implementer');
  assert.equal(run('guard-test-files.js', bash('rm src/legacy.ts && git mv src/a.ts src/b.ts', d)), 'allow');
  assert.equal(run('guard-test-files.js', bash('npm rm jest', d)), 'allow');
  assert.equal(run('guard-test-files.js', bash(`rm ${path.join(os.tmpdir(), 'tests', 'out.log')}`, d)), 'allow');
  const v = workdir('verifier');
  assert.equal(run('guard-test-files.js', bash('rm src/order.ts', v)), 'deny');
  assert.equal(run('guard-test-files.js', bash('rm work/K-1/evidence/old.log', v)), 'allow');
});

test('T8: 저장소 밖 임시 파일(PR 본문)은 어떤 도구로든 판정하지 않음', () => {
  const v = workdir('verifier');
  const tmp = path.join(os.tmpdir(), 'pr-body-K-1.md');
  assert.equal(run('guard-test-files.js', edit(tmp, v)), 'allow');
  assert.equal(run('guard-test-files.js', { tool_name: 'apply_patch', tool_input: { command: `*** Begin Patch\n*** Add File: ${tmp}\n+x\n*** End Patch` }, cwd: v }), 'allow');
  const i = workdir('implementer');
  assert.equal(run('guard-test-files.js', edit(path.join(os.tmpdir(), 'tests', 'test_x.py'), i)), 'allow');
});

test('T11: 역할 표시가 없어도 test-write가 끝난 태스크에서는 테스트 파일 쓰기 → deny', () => {
  const mk = (ctx) => { const d = workdir(); fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify(ctx)); return d; };
  const d = mk({ taskId: 'K-1', completedSteps: ['start', 'test-write', 'impl'] });
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'src/order.test.ts'), d)), 'deny');
  assert.equal(run('guard-test-files.js', bash('git mv src/a.test.ts src/a.int.test.ts', d)), 'deny');
  assert.equal(run('guard-test-files.js', edit(path.join(d, 'src/order.ts'), d)), 'allow');
  // test-write 전, 완료된 태스크, test-writer 역할은 그대로 허용
  assert.equal(run('guard-test-files.js', edit('src/order.test.ts', mk({ taskId: 'K-1', completedSteps: ['start'] }))), 'allow');
  assert.equal(run('guard-test-files.js', edit('src/order.test.ts', mk({ taskId: 'K-1', completedSteps: ['test-write', 'done'] }))), 'allow');
  assert.equal(run('guard-test-files.js', edit('src/order.test.ts', mk({ taskId: 'K-1', completedSteps: ['test-write'], activeRole: 'test-writer' }))), 'allow');
});

// ─── guard-task-commands ─────────────────────────────────────────────────

function taskdir(ctx = { taskId: 'K-1', completedSteps: ['init', 'start'] }) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'guard-task-'));
  if (ctx) fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify(ctx));
  return d;
}
const cmd = (command, d) => run('guard-task-commands.js', bash(command, d));

test('C1: 전부 올리는 add·commit → deny', () => {
  const d = taskdir();
  for (const c of ['git add -A', 'git add --all', 'git add .', 'git add -u', 'git add -Av', 'git -C sub add .',
    'cd src && git add . && git commit -m "x"', 'git commit -am "x"', 'git commit -a -m x', 'git commit --all -m x']) {
    assert.equal(cmd(c, d), 'deny', c);
  }
});

test('C2: 경로를 적은 add와 보통 커밋 → allow', () => {
  const d = taskdir();
  for (const c of ['git add src/a.ts tests/a.test.ts', 'git add work/K-1/evidence/', 'git add .gitignore ./src/a.ts',
    'git add -N src/new.ts', 'git commit -m "feat: add -A 금지 규칙"', 'git commit --amend -m x', 'git status --short',
    'git log --all --oneline', 'echo git add -A', 'grep -rn "git add ." skills']) {
    assert.equal(cmd(c, d), 'allow', c);
  }
});

test('C3: heredoc·따옴표 안의 글은 명령으로 보지 않음', () => {
  const d = taskdir();
  assert.equal(cmd("git commit -F - <<'EOF'\nfix: 훅 추가\n\ngit add -A\ngh pr merge 7\nEOF", d), 'allow');
  assert.equal(cmd('git commit -m "$(cat <<\'EOF\'\ngit commit -a 금지\nEOF\n)"', d), 'allow');
  assert.equal(cmd('gh pr comment 7 --body "검증 통과. gh pr ready 7 을 실행해 주세요"', d), 'allow');
});

test('C4: 훅 건너뛰기 → deny', () => {
  const d = taskdir();
  for (const c of ['git commit --no-verify -m x', 'git commit -n -m x', 'git commit -nm x', 'git push --no-verify']) {
    assert.equal(cmd(c, d), 'deny', c);
  }
  assert.equal(cmd('git push -n origin feature/K-1', d), 'allow'); // push의 -n은 dry-run
});

test('C5: draft 해제·머지 → deny, 상태 조회와 draft 되돌리기 → allow', () => {
  const d = taskdir();
  assert.equal(cmd('gh pr ready 7', d), 'deny');
  assert.equal(cmd('gh pr merge 7 --squash', d), 'deny');
  assert.equal(cmd('gh pr view 7 --json isDraft && gh pr merge 7', d), 'deny');
  assert.equal(cmd('gh pr ready 7 --undo', d), 'allow');
  assert.equal(cmd('gh pr view 7 --json state,mergeable', d), 'allow');
  assert.equal(cmd('gh pr create --draft --title x --body-file b.md', d), 'allow');
  assert.equal(run('guard-task-commands.js', { tool_name: 'PowerShell', tool_input: { command: 'gh pr ready 7' }, cwd: d }), 'deny');
});

test('C6: 진행 중인 태스크 context가 없으면 판정하지 않음', () => {
  for (const d of [taskdir(null), taskdir({ jira: { url: 'u' }, tasks: [{ taskId: 'K-1' }] }),
    taskdir({ taskId: 'K-1', completedSteps: ['init', 'start', 'verify', 'done'] })]) {
    assert.equal(cmd('git add -A', d), 'allow');
    assert.equal(cmd('gh pr merge 7', d), 'allow');
  }
});

test('C7: worktree의 하위 디렉터리에서 실행해도 context를 찾음', () => {
  const d = taskdir();
  const sub = path.join(d, 'packages', 'api');
  fs.mkdirSync(sub, { recursive: true });
  assert.equal(cmd('git add -A', sub), 'deny');
});

test('C8: 산출물을 올리는 커밋은 lint --key를 통과해야 함', () => {
  const d = taskdir({ taskId: 'K-1', completedSteps: ['start'], cachedIssue: { issuetype: '버그' } });
  const g = (...a) => spawnSync('git', a, { cwd: d, encoding: 'utf8' });
  g('init', '-q', '-b', 'main');
  fs.mkdirSync(path.join(d, 'work', 'K-1'), { recursive: true });
  const spec = path.join(d, 'work', 'K-1', 'spec.md');
  fs.writeFileSync(spec, '# 명세\n\n## 수용 조건\n\n- AC-01: 설정한 환경에서 다르면 표시\n');
  // add와 commit을 한 명령으로 체인해도 명령 안의 경로로 잡는다
  assert.equal(cmd('git add work/K-1/spec.md && git commit -m "docs(K-1): spec"', d), 'deny');
  // 이미 스테이징된 산출물도 잡는다
  g('add', 'work/K-1/spec.md');
  assert.equal(cmd('git commit -m "docs(K-1): spec"', d), 'deny');
  fs.writeFileSync(spec, '# 명세\n\n## 버그\n\n- 현재 동작: 오타 행도 사용 가능\n\n## 수용 조건\n\n- AC-01 [재현]: 재현 절차를 그대로 밟으면 다르다고 보인다\n');
  g('add', 'work/K-1/spec.md');
  assert.equal(cmd('git commit -m "docs(K-1): spec"', d), 'allow');
  // 산출물이 없는 커밋은 lint를 돌리지 않는다
  assert.equal(cmd('git add src/a.ts && git commit -m "feat(K-1): x"', taskdir()), 'allow');
});

test('C9: verify가 기록된 뒤 work/<KEY>/ 밖 파일을 올리는 커밋 → deny', () => {
  const d = taskdir({ taskId: 'K-1', completedSteps: ['start', 'test-write', 'impl', 'verify'] });
  const g = (...a) => spawnSync('git', a, { cwd: d, encoding: 'utf8' });
  g('init', '-q', '-b', 'main');
  fs.mkdirSync(path.join(d, 'src'));
  fs.mkdirSync(path.join(d, 'work', 'K-1', 'evidence'), { recursive: true });
  fs.writeFileSync(path.join(d, 'src', 'a.ts'), 'x');
  fs.writeFileSync(path.join(d, 'work', 'K-1', 'evidence', 'verification.md'), 'x');
  // 같은 명령의 add 경로로 잡는다 (하위 폴더에서 실행해도)
  assert.equal(cmd('git add src/a.ts && git commit -m "fix(K-1): x"', d), 'deny');
  assert.equal(cmd('git add a.ts && git commit -m "fix(K-1): x"', path.join(d, 'src')), 'deny');
  // 증거·산출물 커밋은 허용
  assert.equal(cmd('git add work/K-1/evidence/ && git commit -m "docs(K-1): verification"', d), 'allow');
  g('add', 'work/K-1/evidence/verification.md');
  assert.equal(cmd('git commit -m "docs(K-1): verification"', d), 'allow');
  // 이미 스테이징된 코드도 잡는다
  g('add', 'src/a.ts');
  assert.equal(cmd('git commit -m "fix(K-1): x"', d), 'deny');
  // 검증 기록을 지우면 커밋할 수 있다
  fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify({ taskId: 'K-1', completedSteps: ['start', 'test-write', 'impl'] }));
  assert.equal(cmd('git commit -m "fix(K-1): x"', d), 'allow');
});

test('C10: test-writer의 테스트 커밋은 test-failure-check.py 판정 기록과 내용이 같아야 함', () => {
  const d = taskdir({ taskId: 'K-1', completedSteps: ['start'], activeRole: 'test-writer' });
  const g = (...a) => spawnSync('git', a, { cwd: d, encoding: 'utf8' });
  g('init', '-q', '-b', 'main');
  fs.mkdirSync(path.join(d, 'tests'));
  fs.mkdirSync(path.join(d, 'src'));
  fs.writeFileSync(path.join(d, 'tests', 'a.test.ts'), 'test("AC-01", () => {})\n');
  fs.writeFileSync(path.join(d, 'src', 'a.ts'), 'export function a() { throw new Error("not implemented") }\n');
  const report = path.join(d, 'report.xml');
  fs.writeFileSync(report, '<testsuite><testcase name="AC-01"><failure type="AssertionError" message="x"/></testcase></testsuite>');
  // 판정 기록이 없으면 거부 — 같은 명령의 add 대상(폴더 포함)과 이미 스테이징된 파일 모두
  assert.equal(cmd('git add tests/a.test.ts && git commit -m "test(K-1): AC-01"', d), 'deny');
  assert.equal(cmd('git add tests/ && git commit -m "test(K-1): AC-01"', d), 'deny');
  // 껍데기만 올리는 커밋은 판정하지 않는다
  assert.equal(cmd('git add src/a.ts && git commit -m "chore(K-1): 껍데기"', d), 'allow');
  const check = spawnSync('python', [path.join(__dirname, '..', '..', 'scripts', 'test-failure-check.py'), report, '--tests', 'tests/a.test.ts'], { cwd: d, encoding: 'utf8' });
  assert.equal(check.status, 0, check.stdout + check.stderr);
  assert.equal(cmd('git add tests/a.test.ts && git commit -m "test(K-1): AC-01"', d), 'allow');
  // 판정 뒤 테스트를 고치면 다시 판정해야 한다
  fs.appendFileSync(path.join(d, 'tests', 'a.test.ts'), 'test("AC-02", () => {})\n');
  g('add', 'tests/a.test.ts');
  assert.equal(cmd('git commit -m "test(K-1): AC-01"', d), 'deny');
  // test-writer가 아니면 판정하지 않는다
  fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify({ taskId: 'K-1', completedSteps: ['start'] }));
  assert.equal(cmd('git commit -m "test(K-1): AC-01"', d), 'allow');
});

// ─── deny-log ────────────────────────────────────────────────────────────

const logLines = () => (fs.existsSync(GUARD_LOG) ? fs.readFileSync(GUARD_LOG, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)) : []);

test('L1: 거부마다 규칙 ID·태스크·역할을 한 줄 남기고 명령 본문은 남기지 않음', () => {
  fs.rmSync(GUARD_LOG, { force: true });
  const d = taskdir({ taskId: 'K-9', completedSteps: ['start', 'test-write'], activeRole: 'implementer' });
  assert.equal(cmd('git add -A', d), 'deny');
  assert.equal(run('guard-test-files.js', { ...edit('tests/a.test.ts', d), session_id: 's-1' }), 'deny');
  assert.equal(run('guard-approval.js', bash('gh pr comment 7 --body "APPROVE plan 3f1b7d5 secret-xyz"', d)), 'deny');
  const lines = logLines();
  assert.deepEqual(lines.map((l) => [l.guard, l.rule, l.decision]), [
    ['task-commands', 'git-add-all', 'deny'],
    ['test-files', 'implementer-writes-test', 'deny'],
    ['approval', 'approve-token', 'deny'],
  ]);
  assert.equal(lines[1].taskId, 'K-9');
  assert.equal(lines[1].role, 'implementer');
  assert.equal(lines[1].session, 's-1');
  assert.deepEqual(lines[1].files, ['tests/a.test.ts']);
  assert.ok(!fs.readFileSync(GUARD_LOG, 'utf8').includes('secret-xyz'));
});

test('L2: 허용은 기록하지 않음, JIRA_GUARD_LOG=off면 기록 안 함', () => {
  fs.rmSync(GUARD_LOG, { force: true });
  const d = taskdir();
  assert.equal(cmd('git add src/a.ts', d), 'allow');
  assert.equal(run('guard-task-commands.js', bash('git add -A', d), { JIRA_GUARD_LOG: 'off' }), 'deny');
  assert.deepEqual(logLines(), []);
});
