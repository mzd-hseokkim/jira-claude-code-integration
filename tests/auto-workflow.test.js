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
    calls.push({ step, prompt })
    return handler(step, prompt, calls.filter((c) => c.step === step).length)
  }
  const fn = new AsyncFunction('args', 'agent', 'log', 'phase', SRC)
  const result = await fn({ taskId: 'K-1', worktreePath: '/w', ctxFiles: ['/w/.jira-context.json'], scriptsDir: '/s', ...args }, agent, () => {}, () => {})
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
  })
}

test('test-write: L1은 승인 확인 없이 진행한다', async () => {
  const r = await run({ level: 'L1', completedSteps: ['start'] }, (step) => (step === 'verify' ? verify({}, true) : ok(step, { gateStatus: 'not_required' })))
  assert.equal(r.result.status, 'completed')
})

test('impl: 테스트가 틀렸다는 보고는 실패가 아니라 테스트 이견으로 멈춘다', async () => {
  const r = await run({ level: 'L2', completedSteps: ['start', 'approach', 'test-write'] }, (step) => ({ ...ok(step), result: 'failed', testDispute: 'a.test.ts가 spec과 반대다' }))
  assert.deepEqual([r.result.status, r.result.stage, r.result.testDispute], ['test_dispute', 'impl', 'a.test.ts가 spec과 반대다'])
})

test('verify-fix: 테스트 이견에 멈춘 단계를 남긴다', async () => {
  const r = await run(IMPL_DONE, (step) => (step === 'verify' ? verify({ acMet: 4, acUnmet: 1 }, false, ['AC-02']) : { ...fixed, result: 'failed', testDispute: 'x' }))
  assert.deepEqual([r.result.status, r.result.stage], ['test_dispute', 'verify-fix'])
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
