const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { spawnSync } = require('node:child_process')
const { decide, parseArgs, changes, touched, stageLines } = require('../scripts/auto-claude.js')

const RUNNER = path.join(__dirname, '..', 'scripts', 'auto-claude.js')
const FAKE = path.join(__dirname, 'fixtures', 'fake-claude.js')

function worktree(ctx = {}) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-'))
  fs.writeFileSync(path.join(d, '.jira-context.json'), JSON.stringify({ taskId: 'DEMO-1', worktreePath: d, repoRoot: d, ...ctx }))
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
  assert.deepEqual(decide({ status: 'awaiting_approval', artifact: 'spec·plan' }), { action: 'wait', signal: 'approval', artifacts: ['spec', 'plan'] })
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
  assert.deepEqual(c.argv.slice(0, 2), ['-p', '/jira-task auto DEMO-1'])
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

test('메인 레포에서 실행하면 aggregate의 worktree에서 claude를 돌린다', () => {
  const main = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-claude-main-'))
  const wt = worktree({ repoRoot: main })
  fs.writeFileSync(path.join(main, '.jira-context.json'), JSON.stringify({ tasks: [{ key: 'DEMO-1', worktreePath: wt }] }))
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
  assert.match(r.out, new RegExp(`jira-integration v${version.replace(/\\./g, '\\.')}`))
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
