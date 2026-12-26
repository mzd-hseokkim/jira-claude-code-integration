// auto.workflow.js의 제어 흐름을 가짜 agent()로 시험한다. 단계 sub-agent의 보고를 믿지 않고 코드로 판정하는지 본다.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const SRC = fs.readFileSync(path.join(__dirname, '..', 'scripts', 'auto.workflow.js'), 'utf8').replace(/^export const meta/m, 'const meta')
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor

// handler(step, prompt, n) → 단계 보고. n은 그 단계의 몇 번째 호출인지(1부터)
async function run(args, handler) {
  const calls = []
  const agent = async (prompt, opts) => {
    const step = opts.label.split(':')[0]
    calls.push({ step, prompt, model: opts.model })
    return handler(step, prompt, calls.filter((c) => c.step === step).length)
  }
  const fn = new AsyncFunction('args', 'agent', 'log', 'phase', SRC)
  const result = await fn({ taskId: 'K-1', worktreePath: '/w', ctxFiles: ['/w/.greenlight-context.json'], scriptsDir: '/s', ...args }, agent, () => {}, () => {})
  return { result, steps: calls.map((c) => c.step), calls }
}

const ok = (step, extra = {}) => ({ step, result: 'success', cwdVerified: true, completedStepsAfter: [step], ...extra })
const PASS = { acTotal: 5, acMet: 5, acUnmet: 0, acUnverified: 0, checksPassed: true, criticalCount: 0, warningCount: 0, infoCount: 0, issueResolved: 'resolved' }
const verify = (metrics, recorded, unmet = []) => ({ ...ok('verify'), completedStepsAfter: recorded ? ['verify'] : [], metrics: { ...PASS, ...metrics }, unmet })
const fixed = ok('verify-fix', { converged: true, innerLoopIterations: 1 })
const IMPL_DONE = { level: 'L2', completedSteps: ['start', 'approach', 'test-write', 'impl'] }

test('verify: 수치와 기록이 모두 통과면 완료', async () => {
  const r = await run(IMPL_DONE, () => verify({}, true))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify'])
})

for (const [name, bad] of Object.entries({
  '미충족 수용 조건': { acMet: 4, acUnmet: 1 },
  '집계에서 빠진 수용 조건': { acMet: 3 },
  Critical: { criticalCount: 1 },
  '검사 실패': { checksPassed: false },
  '이슈 미해결': { issueResolved: 'unresolved' },
})) {
  test(`verify: 기록은 있지만 수치가 실패(${name})면 완료가 아니다`, async () => {
    const r = await run(IMPL_DONE, () => verify(bad, true))
    assert.equal(r.result.status, 'aborted')
    assert.equal(r.result.failedStage, 'verify')
    assert.match(r.result.reason, /판정 모순/)
    assert.ok(!r.result.completedSteps.includes('verify'))
    assert.deepEqual(r.steps, ['verify', 'verify'])
    assert.match(r.calls[1].prompt, /--remove-step verify/)
  })
}

test('verify: 수치는 통과인데 기록이 빠지면 수정하지 않고 다시 검증한다', async () => {
  const r = await run(IMPL_DONE, (step, p, n) => verify({}, n > 1))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'verify'])
})

test('verify: 미확인만 남으면 통과로 본다', async () => {
  const r = await run(IMPL_DONE, () => verify({ acMet: 4, acUnverified: 1, issueResolved: 'unverified', checksPassed: null }, true))
  assert.equal(r.result.status, 'completed')
})

test('verify: 미통과면 수정 뒤 재검증, 2회를 넘기면 fix_exhausted', async () => {
  const r = await run(IMPL_DONE, (step) => (step === 'verify' ? verify({ acMet: 4, acUnmet: 1 }, false, ['AC-02']) : fixed))
  assert.equal(r.result.status, 'fix_exhausted')
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'verify', 'verify-fix', 'verify'])
})

const APPROVED = { level: 'L2', completedSteps: ['start', 'approach'] }
for (const gateStatus of ['error', 'not_required']) {
  test(`test-write: L2가 success여도 gateStatus=${gateStatus}면 impl로 가지 않는다`, async () => {
    const r = await run(APPROVED, (step) => ok(step, { gateStatus, gateDetail: 'gh 실패' }))
    assert.equal(r.result.status, 'aborted')
    assert.equal(r.result.failedStage, 'test-write')
    assert.deepEqual(r.steps, ['test-write'])
  })
}

for (const step of ['start', 'approach', 'test-write', 'impl', 'verify']) {
  const before = ['start', 'approach', 'test-write', 'impl']
  const args = { level: 'L2', completedSteps: before.slice(0, step === 'verify' ? 4 : before.indexOf(step)) }
  const extra = { awaitingArtifact: 'spec', awaitingKind: 'none', gateStatus: 'approved', metrics: PASS, unmet: [] }
  test(`${step}: 질문을 남기면 답변 대기, 결정 요청이면 결정 대기`, async () => {
    const asked = await run(args, () => ({ ...ok(step, extra), result: 'awaiting_answers' }))
    assert.deepEqual([asked.result.status, asked.result.stage, asked.result.awaitingKind], ['awaiting_answers', step, 'answers'])
    if (step === 'start') return
    const decide = await run(args, () => ({ ...ok(step, extra), result: 'failed', decisionNeeded: 'D-01 a → b, 이유' }))
    assert.deepEqual([decide.result.status, decide.result.stage, decide.result.decision], ['awaiting_decision', step, 'D-01 a → b, 이유'])
    // 질문을 남기고 멈춘 단계가 decisionNeeded에 같은 질문을 적어도 결정 요청으로 바꾸지 않는다
    const both = await run(args, () => ({ ...ok(step, extra), result: 'awaiting_answers', decisionNeeded: 'Q-04 질문을 올렸다' }))
    assert.deepEqual([both.result.status, both.result.decision], ['awaiting_answers', undefined])
  })
}

test('test-write: L2·L3는 opus, L1은 sonnet으로 쓰고 구현은 sonnet이다', async () => {
  const models = async (level) => {
    const r = await run({ level, completedSteps: ['start', 'approach'] }, (step) => (step === 'verify' ? verify({}, true) : ok(step, { gateStatus: level === 'L1' ? 'not_required' : 'approved' })))
    return Object.fromEntries(r.calls.map((c) => [c.step, c.model]))
  }
  assert.deepEqual(await models('L3'), { 'test-write': 'opus', impl: 'sonnet', verify: 'opus' })
  assert.deepEqual(await models('L1'), { 'test-write': 'sonnet', impl: 'sonnet', verify: 'sonnet' })
})

test('test-write: L1은 승인 확인 없이 진행한다', async () => {
  const r = await run({ level: 'L1', completedSteps: ['start'] }, (step) => (step === 'verify' ? verify({}, true) : ok(step, { gateStatus: 'not_required' })))
  assert.equal(r.result.status, 'completed')
})

const TESTS_DONE = { level: 'L2', completedSteps: ['start', 'approach', 'test-write'] }
const dispute = { ...ok('impl'), result: 'failed', testDispute: 'a.test.ts가 spec과 반대다' }
const ruled = (extra) => ok('test-write', { gateStatus: 'approved', ...extra })

test('impl: 테스트 이견은 사람에게 묻지 않고 테스트 작성 세션이 고친 뒤 구현을 이어 간다', async () => {
  const r = await run(TESTS_DONE, (step, _p, n) => (step === 'verify' ? verify({}, true)
    : step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: 'abc1234' })
    : n === 1 ? dispute : ok('impl')))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['impl', 'test-write', 'impl', 'verify'])
  assert.match(r.calls[1].prompt, /a\.test\.ts가 spec과 반대다/)
  assert.match(r.calls[2].prompt, /테스트를 고쳤다 \(abc1234\)/)
})

test('impl: 테스트 작성 세션이 테스트가 맞다고 본 뒤에도 이견이 올라오면 양쪽 의견과 함께 사람에게 묻는다', async () => {
  const r = await run(TESTS_DONE, (step) => (step === 'test-write' ? ruled({ disputeRuling: 'upheld', disputeReason: 'AC-03' }) : dispute))
  assert.deepEqual([r.result.status, r.result.stage], ['test_dispute', 'impl'])
  assert.deepEqual(r.steps, ['impl', 'test-write', 'impl'])
  assert.match(r.result.testDispute, /a\.test\.ts가 spec과 반대다/)
  assert.match(r.result.testDispute, /테스트가 맞다고 봤다 — AC-03/)
})

test('impl: 테스트를 고쳤다고 하고 커밋이 없으면 중단한다', async () => {
  const r = await run(TESTS_DONE, (step) => (step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: null }) : dispute))
  assert.deepEqual([r.result.status, r.result.failedStage], ['aborted', 'test-write'])
  assert.match(r.result.reason, /커밋이 없다/)
})

test('impl: 테스트를 고친 뒤 올라온 다른 이견도 다시 판정하고, 3회를 채우면 사람에게 묻는다', async () => {
  const r = await run(TESTS_DONE, (step) => (step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: 'abc1234' }) : dispute))
  assert.deepEqual(r.steps, ['impl', 'test-write', 'impl', 'test-write', 'impl', 'test-write', 'impl'])
  assert.equal(r.result.status, 'test_dispute')
  assert.match(r.calls[1].prompt, /같은 원인으로 깨질 다른 테스트/)
})

test('사람이 테스트를 고치기로 한 이견은 다시 도는 test-write에 넘기고, 그 뒤 올라온 이견은 테스트 작성 세션이 판정한다', async () => {
  const r = await run({ level: 'L2', completedSteps: ['start', 'approach'], testDisputes: ['b.test.ts가 옛 모델을 전제로 한다'] },
    (step, _p, n) => (step === 'verify' ? verify({}, true)
      : step === 'test-write' ? ruled(n > 1 ? { disputeRuling: 'fixed', disputeCommit: 'abc1234' } : {})
      : n === 1 ? dispute : ok('impl')))
  assert.match(r.calls[0].prompt, /b\.test\.ts가 옛 모델을 전제로 한다/)
  assert.deepEqual(r.steps, ['test-write', 'impl', 'test-write', 'impl', 'verify'])
  assert.equal(r.result.status, 'completed')
})

const fixDispute = { ...fixed, result: 'failed', testDispute: 'x' }
const unmetOne = (extra = {}) => ({ ...verify({ acMet: 4, acUnmet: 1 }, false, ['AC-02']), ...extra })

test('verify-fix: 테스트 이견은 테스트 작성 세션이 고친 뒤 같은 항목을 다시 고친다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step === 'verify' ? (n === 1 ? unmetOne() : verify({}, true))
    : step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: 'abc1234' })
    : n === 1 ? fixDispute : fixed))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'test-write', 'verify-fix', 'verify'])
  assert.match(r.calls[3].prompt, /테스트를 고쳤다 \(abc1234\)/)
  assert.equal(r.result.fixAttempts, 1)   // 이견으로 끝내지 못한 수정은 세지 않는다
})

test('verify-fix: 테스트가 맞다는 판정 뒤에도 이견이 올라오면 멈춘 단계와 함께 사람에게 묻는다', async () => {
  const r = await run(IMPL_DONE, (step) => (step === 'verify' ? unmetOne()
    : step === 'test-write' ? ruled({ disputeRuling: 'upheld', disputeReason: 'AC-02' }) : fixDispute))
  assert.deepEqual([r.result.status, r.result.stage], ['test_dispute', 'verify-fix'])
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'test-write', 'verify-fix'])
  assert.match(r.result.testDispute, /테스트가 맞다고 봤다 — AC-02/)
})

test('verify: 미충족과 Critical이 많아도 수정을 건너뛰지 않는다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step !== 'verify' ? fixed
    : n === 1 ? verify({ acMet: 1, acUnmet: 4, criticalCount: 5 }, false, ['AC-01', 'AC-02']) : verify({}, true)))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'verify'])
})

test('verify: 이슈 미해결은 수정하지 않고 넘긴다', async () => {
  const r = await run(IMPL_DONE, () => verify({ issueResolved: 'unresolved' }, false, ['이슈 미해결']))
  assert.equal(r.result.status, 'scope_shortfall')
  assert.deepEqual(r.steps, ['verify'])
})

test('verify: 빠진 테스트는 테스트 작성 세션이 더한 뒤 수정으로 넘긴다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step === 'verify' ? (n === 1 ? unmetOne({ missingTests: ['AC-02 빈 목록 테스트 없음'] }) : verify({}, true))
    : step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: 'def5678' }) : fixed))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'test-write', 'verify-fix', 'verify'])
  assert.match(r.calls[1].prompt, /AC-02 빈 목록 테스트 없음/)
  assert.match(r.calls[2].prompt, /빠진 테스트를 더했다 \(def5678\)/)
  assert.match(r.calls[3].prompt, /빠진 테스트를 더했다 \(def5678\)/)
})

test('verify-fix: 수렴했다고 보고하면 검사 명령을 다시 돌리지 않았어도 재검증으로 넘긴다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step !== 'verify' ? { ...fixed, checksExit: 1 }
    : n === 1 ? verify({ checksPassed: false, criticalCount: 1 }, false, ['검사 실패: knip']) : verify({}, true)))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'verify'])
})

test('테스트 작성 세션을 부를 때 역할 표시 명령을 넘긴다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step === 'verify' ? (n === 1 ? unmetOne({ missingTests: ['AC-02 테스트 없음'] }) : verify({}, true))
    : step === 'test-write' ? ruled({ disputeRuling: 'fixed', disputeCommit: 'def5678' }) : fixed))
  assert.match(r.calls[1].prompt, /"activeRole":"test-writer"/)
})

test('verify-fix: 수정이 수렴하지 못하면 남은 항목을 같이 돌려준다', async () => {
  const r = await run(IMPL_DONE, (step) => (step === 'verify' ? unmetOne() : { ...fixed, converged: false, sensorSummary: 'lint 2건' }))
  assert.deepEqual([r.result.status, r.result.unmet, r.result.sensorSummary], ['fix_unconverged', ['AC-02'], 'lint 2건'])
})

test('수정 요청이 있으면 고친 뒤 재검증하고, 수정 커밋과 함께 요청을 지우게 한다', async () => {
  const r = await run({ level: 'L2', completedSteps: [...IMPL_DONE.completedSteps, 'verify'], fixItems: ['a.ts:1 — 문구'] }, (step) => (step === 'verify' ? verify({}, true) : fixed))
  assert.deepEqual(r.steps, ['verify-fix', 'verify'])
  assert.match(r.calls[0].prompt, /"pendingFix":null/)
})

test('테스트를 다시 쓰기로 했으면 test-write부터 돌고, 남은 수정 요청은 구현 뒤에 이어 간다', async () => {
  const r = await run({ level: 'L2', completedSteps: ['start', 'approach'], fixItems: ['a.ts:1'] },
    (step) => (step === 'verify' ? verify({}, true) : step === 'verify-fix' ? fixed : ok(step, { gateStatus: 'approved' })))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['test-write', 'impl', 'verify-fix', 'verify'])
})

test('sub-agent가 죽거나 빈 결과를 주면 다시 실행해도 되는 중단으로 끝낸다', async () => {
  const boom = await run(IMPL_DONE, () => { throw new Error('usage limit reached') })
  assert.deepEqual([boom.result.status, boom.result.failedStage, boom.result.retryable], ['aborted', 'verify', true])
  assert.match(boom.result.reason, /usage limit reached/)
  assert.equal((await run(IMPL_DONE, () => null)).result.retryable, true)
  const env = await run(IMPL_DONE, () => ({ ...verify({}, false), result: 'failed', failureReason: 'gh 503', retryable: true }))
  assert.equal(env.result.retryable, true)
  const real = await run(IMPL_DONE, () => ({ ...verify({}, false), result: 'failed', failureReason: 'Docker 없음' }))
  assert.equal(real.result.retryable, false)
})

test('verify: 미통과를 failed로 보고해도 중단하지 않고 수정으로 넘긴다', async () => {
  const r = await run(IMPL_DONE, (step, _p, n) => (step !== 'verify' ? fixed : n === 1
    ? { ...verify({ acMet: 4, acUnmet: 1 }, false, ['AC-02']), result: 'failed', failureReason: '검증 미통과', retryable: false }
    : verify({}, true)))
  assert.equal(r.result.status, 'completed')
  assert.deepEqual(r.steps, ['verify', 'verify-fix', 'verify'])
})

test('수정 횟수는 끊긴 실행까지 합쳐 센다', async () => {
  const bad = (step) => (step === 'verify' ? verify({ acMet: 4, acUnmet: 1 }, false, ['AC-02']) : fixed)
  const one = await run({ ...IMPL_DONE, fixAttempts: 1 }, bad)
  assert.equal(one.result.status, 'fix_exhausted')
  assert.deepEqual(one.steps, ['verify', 'verify-fix', 'verify'])
  assert.doesNotMatch(one.calls[0].prompt, /\[verify-delta-mode\]/)   // 다시 시작한 실행의 첫 검증은 전체를 본다
  assert.match(one.calls[1].prompt, /"fixAttempts":2/)
  assert.deepEqual((await run({ ...IMPL_DONE, fixAttempts: 2 }, bad)).steps, ['verify'])
})

test('stopAfter=approach면 본인 승인이어도 구현으로 넘어가지 않는다', async () => {
  const r = await run({ level: 'L2', completedSteps: ['start'], stopAfter: 'approach' }, (step) => ok(step, { awaitingArtifact: 'plan', awaitingKind: 'none' }))
  assert.deepEqual([r.result.status, r.steps], ['plan_ready', ['approach']])
  const wait = await run({ level: 'L2', completedSteps: ['start'], stopAfter: 'approach' }, (step) => ok(step, { awaitingArtifact: 'plan', awaitingKind: 'approval' }))
  assert.equal(wait.result.status, 'awaiting_approval')
})
