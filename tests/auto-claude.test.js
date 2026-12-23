const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { spawn, spawnSync } = require('node:child_process')
const { decide, parseArgs, changes, touched, stageLines } = require('../scripts/auto-claude.js')

const RUNNER = path.join(__dirname, '..', 'scripts', 'auto-claude.js')
const FAKE = path.join(__dirname, 'fixtures', 'fake-claude.js')

function worktree(ctx = {}) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-'))
  fs.writeFileSync(path.join(d, '.greenlight-context.json'), JSON.stringify({ taskId: 'DEMO-1', worktreePath: d, repoRoot: d, ...ctx }))
  return d
}

function run(cwd, statuses, argv = [], repo = cwd) {
  const log = path.join(repo, 'calls.jsonl')
  const p = spawnSync(process.execPath, [RUNNER, 'DEMO-1', '--interval', '0', ...argv], {
    cwd, encoding: 'utf8',
    env: { ...process.env, CLAUDE_BIN: FAKE, FAKE_CLAUDE_LOG: log, FAKE_CLAUDE_STATUSES: statuses, FAKE_CLAUDE_REPO: repo },
  })
  const calls = fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split('\n').map(JSON.parse) : []
  return { code: p.status, out: p.stdout + p.stderr, calls }
}

test('decide: status별 다음 행동', () => {
  assert.deepEqual(decide({ status: 'completed' }), { action: 'done' })
  assert.deepEqual(decide({ status: 'awaiting_answers' }), { action: 'wait', signal: 'answers' })
  assert.deepEqual(decide({ status: 'awaiting_approval', artifact: 'spec·plan' }), { action: 'wait', signal: 'approval', artifacts: ['plan'] })
  assert.deepEqual(decide({ status: 'awaiting_approval' }).artifacts, ['plan'])
  assert.equal(decide({ status: 'level_unconfirmed' }).code, 2)
  assert.equal(decide({ status: 'aborted', retryable: true }, 0).action, 'wait')
  assert.equal(decide({ status: 'aborted', retryable: true }, 3).action, 'stop')
  assert.equal(decide({ status: 'aborted' }).action, 'stop')
  assert.equal(decide({ status: 'fix_exhausted' }).action, 'stop')
})

test('changes: 새로 끝난 단계, 바뀐 역할, 새 커밋만 알린다', () => {
  const a = { steps: ['start'], role: null, head: 'aaa1 spec' }
  assert.deepEqual(changes(a, a), [])
  assert.deepEqual(changes(a, { steps: ['start', 'test-write'], role: 'implementer', head: 'bbb2 feat' }),
    ['단계 완료: test-write', '구현 중', '커밋 bbb2 feat'])
  assert.deepEqual(changes({ ...a, role: 'implementer' }, a), [])   // 역할이 지워진 것은 알리지 않는다
})

test('changes·touched: 새 작업 파일은 바로 알리고, 다시 고친 파일은 따로 모은다', () => {
  const a = { steps: [], role: null, head: 'h', files: { 'src/a.ts': 1 } }
  const b = { ...a, files: { 'src/a.ts': 2, 't/1.ts': 1, 't/2.ts': 1, 't/3.ts': 1, 't/4.ts': 1 } }
  assert.deepEqual(changes(a, b), ['작업 파일: t/1.ts, t/2.ts, t/3.ts 외 1개'])
  assert.deepEqual(touched(a, b), ['src/a.ts'])
  assert.deepEqual(changes(b, b), [])
  assert.deepEqual(touched(b, b), [])
})

test('stageLines: workflow 기록에서 단계 시작과 결과를 한 줄씩 만든다', () => {
  assert.deepEqual(stageLines([
    { type: 'launched' },
    { type: 'started', agentId: 'a1', label: 'impl:K-1' },
    { type: 'result', agentId: 'a1', result: { step: 'impl', result: 'failed', testDispute: 'a.test.ts가\nspec과 반대다' } },
    { type: 'started', agentId: 'a2', label: 'test-write:K-1' },
    { type: 'result', agentId: 'a2', result: { step: 'test-write', result: 'success' } },
  ]), ['▶ impl 단계 시작', '⏸ impl 멈춤: 테스트 이견 — a.test.ts가 spec과 반대다', '▶ test-write 단계 시작', '✓ test-write 끝'])
})

test('parseArgs: TASK-ID가 없거나 모르는 옵션이면 거부', () => {
  assert.throws(() => parseArgs([]))
  assert.throws(() => parseArgs(['DEMO-1', '--nope']))
  assert.throws(() => parseArgs(['DEMO-1', 'DEMO-2']), /하나만/)
  assert.equal(parseArgs(['DEMO-1', '--once']).once, true)
})

test('완료: 무인 실행 설정으로 한 번 실행하고 exit 0', () => {
  const d = worktree()
  const r = run(d, 'completed')
  assert.equal(r.code, 0, r.out)
  assert.equal(r.calls.length, 1)
  const c = r.calls[0]
  assert.equal(c.headless, '1')
  assert.equal(c.ceiling, '0')
  assert.deepEqual(c.argv.slice(0, 2), ['-p', '/greenlight auto DEMO-1'])
  assert.ok(c.argv.includes('acceptEdits') && c.argv.includes('--max-budget-usd'))
  assert.equal(JSON.parse(c.argv[c.argv.indexOf('--settings') + 1]).enableWorkflows, true)
  assert.match(r.out, /리뷰 요청 준비됨/)
  assert.match(r.out, /누적 \$1\.50/)
})

test('--once: 답변 대기면 기다리지 않고 exit 0', () => {
  const r = run(worktree(), 'awaiting_answers', ['--once'])
  assert.equal(r.code, 0, r.out)
  assert.equal(r.calls.length, 1)
  assert.match(r.out, /답변 대기/)
})

test('일시적 오류: 다시 실행해 완료하면 exit 0', () => {
  const r = run(worktree(), 'aborted!,aborted!,completed')
  assert.equal(r.code, 0, r.out)
  assert.equal(r.calls.length, 3)
})

test('일시적 오류가 이어지면 3번 다시 실행한 뒤 exit 1', () => {
  const r = run(worktree(), 'aborted!')
  assert.equal(r.code, 1, r.out)
  assert.equal(r.calls.length, 4)
})

test('다시 실행해도 되는 오류가 아니면 바로 exit 1', () => {
  const r = run(worktree(), 'fix_exhausted')
  assert.equal(r.code, 1, r.out)
  assert.equal(r.calls.length, 1)
})

test('run-log에 결과가 없으면 exit 1', () => {
  const r = run(worktree(), 'none')
  assert.equal(r.code, 1, r.out)
  assert.match(r.out, /run-log에 남지 않았습니다/)
})

test('사용량 한도·네트워크 오류로 끊겨 run-log가 없어도 다시 실행해 이어 간다', () => {
  const r = run(worktree(), 'limit,network,network,network,network,completed')   // 비용 없는 실패는 횟수로 끊지 않는다
  assert.equal(r.code, 0, r.out)
  assert.equal(r.calls.length, 6)
  assert.match(r.out, /5-hour limit/)
})

test('비용이 든 실행이 진행 없이 계속 끊기면 3번 다시 실행한 뒤 exit 1', () => {
  const r = run(worktree(), 'limit$')
  assert.equal(r.code, 1, r.out)
  assert.equal(r.calls.length, 4)
})

test('다시 실행해도 풀리지 않는 오류는 원인을 보여 주고 끝낸다', () => {
  const auth = run(worktree(), 'auth')
  assert.deepEqual([auth.code, auth.calls.length], [1, 1])
  assert.match(auth.out, /Invalid API key/)
  assert.match(run(worktree(), 'budget').out, /비용 상한\(\$20\)/)
})

test('한도가 풀리는 시각이 최대 대기 시간 뒤면 기다리지 않고 waiting으로 끝낸다', () => {
  const d = new Date(Date.now() + 3 * 86400000)
  process.env.FAKE_CLAUDE_LIMIT = `You've hit your weekly limit · resets ${d.toLocaleString('en-US', { month: 'short' })} ${d.getDate()}, 3pm`
  try {
    const r = runJson(worktree(), 'limit')
    const f = r.events.at(-1)
    assert.deepEqual([r.code, f.outcome, f.signal, f.status, f.retryable], [0, 'waiting', 'retry', 'aborted', true])
    assert.ok(Date.parse(f.retryAt) > Date.now() + 86400000)
  } finally { delete process.env.FAKE_CLAUDE_LIMIT }
})

test('resetAt: 한도 문구에서 풀리는 시각을 읽는다(1분 여유)', () => {
  const { resetAt } = require('../scripts/auto-claude.js')
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone
  const at = (...a) => new Date(...a).getTime()
  const now = at(2026, 11, 22, 18, 17)
  assert.equal(resetAt(`You've hit your 5-hour limit · resets 8:40pm (${tz}) · out of usage credits`, now), at(2026, 11, 22, 20, 41))
  assert.equal(resetAt('resets 2am', now), at(2026, 11, 23, 2, 1))
  assert.equal(resetAt('resets 6:16pm', now), now + 60000)   // 방금 지났다
  assert.equal(resetAt('resets Dec 25, 3pm', now), at(2026, 11, 25, 15, 1))
  assert.equal(resetAt('resets Jan 2 at 12am', now), at(2027, 0, 2, 0, 1))
  assert.equal(resetAt('resets 8pm (Nowhere/City)', now), null)
  assert.equal(resetAt('Connection refused', now), null)
})

test('메인 레포에서 실행하면 aggregate의 worktree에서 claude를 돌린다', () => {
  const main = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-main-'))
  const wt = worktree({ repoRoot: main })
  fs.writeFileSync(path.join(main, '.greenlight-context.json'), JSON.stringify({ tasks: [{ key: 'DEMO-1', worktreePath: wt }] }))
  const r = run(main, 'completed', [], main)
  assert.equal(r.code, 0, r.out)
  assert.equal(fs.realpathSync(r.calls[0].cwd), fs.realpathSync(wt))
})

test('worktree를 찾지 못하면 exit 2', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-none-'))
  const r = run(d, 'completed')
  assert.equal(r.code, 2, r.out)
  assert.equal(r.calls.length, 0)
})

test('검증 미통과로 멈추면 수치와 지적이 적힌 곳을 알린다', () => {
  const { verdict } = require('../scripts/auto-claude.js')
  const m = { acTotal: 22, acUnmet: 3, acUnverified: 6, criticalCount: 3 }
  const out = verdict({ status: 'scope_shortfall', metrics: m }, 'DEMO-1')
  assert.match(out, /22건 중 미충족 3, 미확인 6, Critical 3건/)
  assert.match(out, /work\/DEMO-1\/evidence\/verification\.md/)
  assert.equal(verdict({ status: 'aborted', metrics: m }, 'DEMO-1'), null)
})

test('시작 카드: 플러그인 이름·버전, 작업, 다음 단계를 보여 주고 줄 폭이 같다', () => {
  const { card, nextStage } = require('../scripts/auto-claude.js')
  const version = require('../.claude-plugin/plugin.json').version
  const r = run(worktree({ level: 'L2', branch: 'feature/DEMO-1', completedSteps: ['start', 'approach', 'test-write'] }), 'completed')
  assert.match(r.out, new RegExp(`greenlight v${version.replace(/\\./g, '\\.')}`))
  assert.match(r.out, /작업\s+DEMO-1 \(L2\)/)
  assert.match(r.out, /다음 단계\s+impl/)
  assert.equal(nextStage({ level: 'L1', completedSteps: ['start'] }), 'test-write')
  assert.equal(nextStage({ level: 'L3', completedSteps: ['start'] }), 'approach')
  assert.equal(nextStage({ completedSteps: ['approach', 'test-write', 'impl', 'verify'] }), 'pr')
  const lines = card('제목 abc', [['작업', 'DEMO-1'], ['worktree', 'C:/한글/경로']]).split('\n')
  const w = (l) => [...l].reduce((n, c) => n + (/[가-힣]/.test(c) ? 2 : 1), 0)
  assert.equal(new Set(lines.map(w)).size, 1)
})

test('완료 출력: 미확인·Warning 건수와 직접 확인할 것을 보여 준다', () => {
  const { leftovers } = require('../scripts/auto-claude.js')
  const d = worktree()
  fs.mkdirSync(path.join(d, 'work', 'DEMO-1', 'evidence'), { recursive: true })
  fs.writeFileSync(path.join(d, 'work', 'DEMO-1', 'evidence', 'verification.md'),
    '**결과**: 검증 통과\n\n**직접 확인할 것**:\n1. AC-15 캡처 비교가 없다\n2. AC-04 재발 경우는 테스트가 없다\n\n## 수용 조건별 판정\n')
  const m = { acTotal: 15, acMet: 14, acUnmet: 0, acUnverified: 1, criticalCount: 0, warningCount: 2 }
  const out = leftovers({ metrics: m }, 'DEMO-1', d)
  assert.match(out, /15건 중 충족 14, 미확인 1 · Warning 2건/)
  assert.match(out, /직접 확인할 것:\n {2}1\. AC-15 캡처 비교가 없다\n {2}2\. AC-04/)
  assert.doesNotMatch(out, /수용 조건별 판정/)
  assert.match(out, /그대로 두기로 함/)
  const clean = leftovers({ metrics: { ...m, acMet: 15, acUnverified: 0, warningCount: 0 } }, 'DEMO-1', fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-')))
  assert.doesNotMatch(clean, /직접 확인/)
  assert.equal(leftovers({}, 'DEMO-1', d), '')
})

// --json: stdout 줄마다 JSON 이벤트, 사람용 출력은 stderr
function runJson(cwd, statuses, argv = []) {
  const p = spawnSync(process.execPath, [RUNNER, 'DEMO-1', '--json', '--interval', '0', ...argv], {
    cwd, encoding: 'utf8',
    env: { ...process.env, CLAUDE_BIN: FAKE, FAKE_CLAUDE_LOG: path.join(cwd, 'calls.jsonl'), FAKE_CLAUDE_STATUSES: statuses, FAKE_CLAUDE_REPO: cwd },
  })
  return { code: p.status, err: p.stderr, events: p.stdout.split('\n').filter(Boolean).map(JSON.parse) }
}

test('--json 완료: stdout은 이벤트뿐이고 finished로 끝난다', () => {
  const r = runJson(worktree({ level: 'L2' }), 'completed')
  assert.deepEqual(r.events.map((e) => e.type), ['started', 'run_started', 'run_finished', 'finished'])
  assert.ok(r.events.every((e) => e.schemaVersion === 1 && e.taskId === 'DEMO-1' && e.timestamp))
  const f = r.events.at(-1)
  assert.deepEqual([f.outcome, f.status, f.exitCode, r.code, f.totalCostUsd, f.prUrl], ['done', 'completed', 0, 0, 1.5, 'https://github.com/o/r/pull/1'])
  assert.match(r.err, /리뷰 요청 준비됨/)
})

test('--json 답 대기: 완료와 구분되고 질문과 선택지를 싣는다', () => {
  const questions = [
    { id: 'Q-01', text: '끝난 질문', options: [{ label: 'a' }, { label: 'b' }], answer: { choice: 'a' } },
    { id: 'Q-02', text: '경고를 고칠까요?', class: 'blocking', options: [{ label: '고친다' }, { label: '그대로 둔다' }], commentUrl: 'https://j/1' },
  ]
  const want = [{ id: 'Q-02', text: '경고를 고칠까요?', class: 'blocking', options: ['고친다', '그대로 둔다'], commentUrl: 'https://j/1' }]
  const once = runJson(worktree({ questions }), 'awaiting_answers', ['--once'])
  const f = once.events.at(-1)
  assert.deepEqual([f.type, f.outcome, f.signal, f.exitCode, once.code], ['finished', 'waiting', 'answers', 0, 0])
  assert.deepEqual(f.questions, want)
})

test('--json 대기 시간 초과: waiting 뒤에 finished(waiting)로 끝난다', () => {
  const r = runJson(worktree(), 'already_running,completed')
  assert.deepEqual(r.events.map((e) => e.type), ['started', 'run_started', 'run_finished', 'waiting', 'resumed', 'run_started', 'run_finished', 'finished'])
  assert.equal(r.events[3].signal, 'retry')
  const t = runJson(worktree(), 'awaiting_answers', ['--wait-hours', '0'])
  assert.deepEqual(t.events.slice(-2).map((e) => [e.type, e.outcome]), [['waiting', undefined], ['finished', 'waiting']])
})

test('--json 사람이 봐야 하는 중단과 실행 오류를 구분한다', () => {
  const stop = runJson(worktree(), 'aborted')
  assert.deepEqual([stop.events.at(-1).outcome, stop.events.at(-1).reason, stop.code], ['needs_human', 'fake', 1])
  assert.deepEqual([runJson(worktree(), 'level_unconfirmed').events.at(-1).outcome, runJson(worktree(), 'handed_over').events.at(-1).outcome], ['needs_human', 'needs_human'])
  const none = runJson(worktree(), 'none')
  assert.deepEqual([none.events.at(-1).outcome, none.events.at(-1).error, none.code], ['error', 'no_result', 1])
  const bad = runJson(worktree(), 'completed', ['--nope'])
  assert.deepEqual([bad.events.length, bad.events[0].type, bad.events[0].error, bad.code], [1, 'finished', 'invalid_arguments', 2])
  const lost = runJson(fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-none-')), 'completed')
  assert.deepEqual([lost.events[0].error, lost.code], ['worktree_not_found', 2])
})

test('--json 중지 신호: 마지막 이벤트는 finished(interrupted)다', { skip: process.platform === 'win32' }, async () => {
  const d = worktree()
  const p = spawn(process.execPath, [RUNNER, 'DEMO-1', '--json', '--interval', '60'], {
    cwd: d, env: { ...process.env, CLAUDE_BIN: FAKE, FAKE_CLAUDE_LOG: path.join(d, 'calls.jsonl'), FAKE_CLAUDE_STATUSES: 'already_running', FAKE_CLAUDE_REPO: d },
  })
  let out = ''
  p.stdout.on('data', (c) => { out += c; if (/"type":"waiting"/.test(out)) p.kill('SIGTERM') })
  const code = await new Promise((r) => p.on('close', r))
  const last = JSON.parse(out.trim().split('\n').at(-1))
  assert.deepEqual([code, last.type, last.outcome, last.killedBy], [130, 'finished', 'interrupted', 'SIGTERM'])
})

test('진행 이벤트: 기계가 읽는 필드를 싣는다', () => {
  const { stageEvents, changeEvents } = require('../scripts/auto-claude.js')
  const { message, ...stage } = stageEvents([{ type: 'started', agentId: 'a', label: 'impl:K-1' }, { type: 'result', agentId: 'a', result: { result: 'failed', failureReason: '오류' } }])[1]
  assert.deepEqual(stage, { kind: 'stage_finished', stage: 'impl', ok: false, reason: '오류' })
  assert.equal(message, '⏸ impl 멈춤: 오류')
  const commit = changeEvents({ steps: [], head: 'a1 x' }, { steps: [], head: 'b2 feat: 새 기능' })[0]
  assert.deepEqual([commit.kind, commit.sha, commit.subject], ['commit', 'b2', 'feat: 새 기능'])
})
