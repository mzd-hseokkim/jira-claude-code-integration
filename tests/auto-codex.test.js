const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { spawnSync } = require('node:child_process')
const { strictify } = require('../scripts/auto-codex.js')

const RUNNER = path.join(__dirname, '..', 'scripts', 'auto-codex.js')
const FAKE = path.join(__dirname, 'fixtures', 'fake-codex.js')

function worktree(ctx) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-codex-'))
  fs.writeFileSync(path.join(d, '.greenlight-context.json'), JSON.stringify({ taskId: 'DEMO-1', worktreePath: d, repoRoot: d, ...ctx }))
  return d
}

function run(cwd, scenario = 'pass', argv = [], env = {}) {
  const log = path.join(cwd, 'calls.jsonl')
  const p = spawnSync(process.execPath, [RUNNER, ...argv], {
    cwd, encoding: 'utf8',
    // 실행한 사람의 Jira 설정으로 실제 Jira를 부르지 않게 한다
    env: { ...process.env, JIRA_URL: '', JIRA_USERNAME: '', JIRA_API_TOKEN: '', HOME: cwd, USERPROFILE: cwd,
      CODEX_BIN: FAKE, FAKE_CODEX_LOG: log, FAKE_CODEX_SCENARIO: scenario, ...env },
  })
  const calls = fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split('\n').map(JSON.parse) : []
  return { code: p.status, out: p.stdout + p.stderr, calls }
}

test('strictify: 모든 키 required, 선택 키는 null 허용, 중첩 객체도', () => {
  const s = strictify({
    type: 'object', required: ['a'],
    properties: { a: { type: 'string' }, b: { type: 'string', enum: ['x'] }, c: { type: 'array', items: { type: 'string' } },
      m: { type: 'object', required: ['n'], properties: { n: { type: 'integer' } } } },
  })
  assert.deepEqual(s.required, ['a', 'b', 'c', 'm'])
  assert.equal(s.additionalProperties, false)
  assert.deepEqual(s.properties.b, { type: ['string', 'null'], enum: ['x', null] })
  assert.deepEqual(s.properties.c.type, ['array', 'null'])
  assert.equal(s.properties.m.additionalProperties, false)
})

test('L1: start → test-write → impl → verify, 단계마다 새 codex exec, cwd는 worktree', () => {
  const d = worktree({ level: 'L1' })
  const r = run(d)
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['start', 'test-write', 'impl', 'verify'])
  for (const c of r.calls) {
    assert.equal(fs.realpathSync.native(c.cd), fs.realpathSync.native(d))   // Windows 임시 경로는 짧은 이름(RUNNER~1)으로 올 수 있다
    assert.ok(c.schemaStrict)
    assert.ok(c.argv.includes('danger-full-access'))
    assert.match(c.prompt, /\$greenlight-/)
    assert.doesNotMatch(c.prompt, /StructuredOutput|Bash 도구만/)
  }
  assert.ok(r.calls[0].argv.includes('model_reasoning_effort=low'))   // start = haiku
  assert.match(r.out, /리뷰 요청 준비됨/)
})

test('verify 미통과 → fix(implementer) → delta 재검증 → 통과', () => {
  const d = worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl'] })
  const r = run(d, 'fix')
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['verify', 'verify-fix', 'verify'])
  assert.match(r.calls[1].prompt, /AC-02 취소 권한 검사 누락/)
  assert.match(r.calls[2].prompt, /\[verify-delta-mode\]/)
})

test('직전 검증이 검사 명령 실패면 fix가 검사 명령을 센서로 돌리고, 통과해야 재검증으로 넘긴다', () => {
  const d = worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl'] })
  const r = run(d, 'checks')
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['verify', 'verify-fix', 'verify'])
  assert.match(r.calls[1].prompt, /검사 명령: 직전 검증이 검사 명령 실패로 끝났다/)
  assert.match(r.calls[1].prompt, /exit 0이어야 green/)

  const open = run(worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl'] }), 'checks-open')
  assert.deepEqual(open.calls.map((c) => c.step), ['verify', 'verify-fix'])
  assert.match(open.out, /답변 대기/)   // 수렴하지 못하면 남은 항목을 질문으로 올린다
})

test('직전 검증이 검사를 통과했으면 fix는 검사 명령을 돌리지 않는다', () => {
  const r = run(worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl'] }), 'fix')
  assert.doesNotMatch(r.calls[1].prompt, /검사 명령: 직전 검증이/)
})

test('검증 뒤 수정 요청(--fix): 검증 기록을 무효로 하고 fix → 재검증', () => {
  const d = worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl', 'verify'] })
  const r = run(d, 'pass', ['--fix', '실패 알림이 남는다 — src/a.ts:10'])
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['verify-fix', 'verify'])
  assert.match(r.calls[0].prompt, /실패 알림이 남는다/)
  assert.match(r.calls[0].prompt, /--remove-step verify/)
  assert.match(r.calls[1].prompt, /\[verify-delta-mode\]/)
})

test('L2 승인 전: approach 뒤 승인 대기로 멈춤', () => {
  const d = worktree({ level: 'L2', completedSteps: ['start'] })
  const r = run(d)
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['approach'])
  assert.match(r.out, /대기/)
})

test('L2 본인 승인: approach 뒤 멈추지 않고 verify까지', () => {
  const d = worktree({ level: 'L2', completedSteps: ['start'] })
  const r = run(d, 'self')
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['approach', 'test-write', 'impl', 'verify'])
  assert.match(r.out, /리뷰 요청 준비됨/)
})

test('등급 미확정이면 codex를 부르지 않는다', () => {
  const d = worktree({})
  const r = run(d)
  assert.equal(r.code, 2)
  assert.equal(r.calls.length, 0)
  assert.match(r.out, /\$greenlight-start DEMO-1/)
})

test('worktree가 아닌 곳에서 실행하면 중단', () => {
  const d = worktree({ level: 'L1', worktreePath: path.join(os.tmpdir(), 'elsewhere') })
  const r = run(d)
  assert.equal(r.code, 2)
  assert.equal(r.calls.length, 0)
})

test('후반 단계 질문: impl이 질문을 남기면 aborted가 아니라 답변 대기, 재실행은 impl부터', () => {
  const d = worktree({ level: 'L1', completedSteps: ['start', 'test-write'] })
  // fake codex는 질문을 기록하지 않으므로 impl 호출 뒤에 기록되는 것처럼 미리 넣지 않고, 렌더링만 본다
  fs.writeFileSync(path.join(d, '.greenlight-context.json'), JSON.stringify({
    ...JSON.parse(fs.readFileSync(path.join(d, '.greenlight-context.json'), 'utf8')),
    questions: [{ id: 'Q-01', artifact: 'impl', text: '만료 토큰은 401입니까 403입니까?', via: 'session', options: [{ label: '401' }, { label: '403' }] }],
  }))
  // Ready 확인을 지나도록 질문은 impl이 실행되는 동안 기록된 것으로 둔다
  const ctxFile = path.join(d, '.greenlight-context.json')
  const asked = JSON.parse(fs.readFileSync(ctxFile, 'utf8')).questions
  fs.writeFileSync(ctxFile, JSON.stringify({ ...JSON.parse(fs.readFileSync(ctxFile, 'utf8')), questions: [] }))
  const r = run(d, 'ask', [], { FAKE_CODEX_QUESTIONS: JSON.stringify(asked) })
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['impl'])
  assert.match(r.out, /만료 토큰은 401입니까/)
  assert.match(r.calls[0].prompt, /result=awaiting_answers/)
  assert.match(r.out, /답변 대기 — DEMO-1 \(impl 단계\)/)
  const log = fs.readFileSync(path.join(d, 'docs', 'run-log', '_index.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)
  assert.equal(log.at(-1).stoppedAt, 'impl')
  assert.equal(log.at(-1).awaitingKind, 'answers')
})

test('Ready 확인: 답 없는 질문이 있으면 codex를 띄우지 않고 답변 대기, run-log에 남긴다', () => {
  const d = worktree({
    level: 'L2', completedSteps: ['start'],
    questions: [{ id: 'Q-01', artifact: 'spec', origin: 'refine', via: 'session', class: 'blocking', text: '담당자 매핑 기준은?', options: [{ label: '이메일' }, { label: '수동 매핑' }] }],
  })
  const r = run(d)
  assert.equal(r.code, 0, r.out)
  assert.equal(r.calls.length, 0)
  assert.match(r.out, /답변 대기 — DEMO-1 \(approach 단계\)/)
  assert.match(r.out, /Q-01\. 담당자 매핑 기준은\?/)
  const log = fs.readFileSync(path.join(d, 'docs', 'run-log', '_index.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)
  assert.deepEqual([log[0].status, log[0].stoppedAt, log[0].questions.open], ['awaiting_answers', 'approach', 1])
})

test('Ready 확인: 질문에 답이 있으면 그대로 진행', () => {
  const d = worktree({
    level: 'L2', completedSteps: ['start'],
    questions: [{ id: 'Q-01', artifact: 'spec', via: 'session', text: 'x', options: [{ label: 'a' }, { label: 'b' }], answer: { choice: 'a' } }],
  })
  const r = run(d)
  assert.equal(r.code, 0, r.out)
  assert.deepEqual(r.calls.map((c) => c.step), ['approach'])
})

test('실행 중인 runner가 있으면 codex를 띄우지 않고, 끝난 실행의 잠금은 다음 실행을 막지 않는다', () => {
  const d = worktree({ level: 'L1' })
  fs.writeFileSync(path.join(d, '.jira-auto.lock'), JSON.stringify({ token: 't', pid: process.pid }))
  const busy = run(d)
  assert.equal(busy.code, 1, busy.out)
  assert.equal(busy.calls.length, 0)
  assert.match(busy.out, /이미 실행 중/)
  const forced = run(d, 'pass', ['--force'])
  assert.equal(forced.code, 0, forced.out)
  assert.ok(!fs.existsSync(path.join(d, '.jira-auto.lock')))
})

test('수정 요청은 실행이 끝나지 못해도 남아 다음 실행이 이어 간다', () => {
  const d = worktree({ level: 'L1', completedSteps: ['start', 'test-write', 'impl', 'verify'] })
  run(d, 'checks-open', ['--fix', 'a.ts:10 문구'])
  fs.rmSync(path.join(d, 'calls.jsonl'), { force: true })
  // 수정이 수렴하지 못하면 질문이 된다. 답이 없으면 기다린다
  assert.match(run(d).out, /답변 대기/)
  const ctxFile = path.join(d, '.greenlight-context.json')
  const ctx = JSON.parse(fs.readFileSync(ctxFile, 'utf8'))
  ctx.questions[0].answer = { choice: '한 번 더 고친다' }
  fs.writeFileSync(ctxFile, JSON.stringify(ctx))
  const r = run(d)
  assert.deepEqual(r.calls.map((c) => c.step), ['verify-fix', 'verify'])
  assert.match(r.calls[0].prompt, /a\.ts:10 문구/)
})

test('단계가 제한 시간을 넘으면 띄운 프로세스까지 끝내고, 다시 실행할 수 있게 멈춘다', async () => {
  const d = worktree({ level: 'L1' })
  const pidFile = path.join(d, 'pid')
  const r = run(d, 'hang', ['--stage-timeout', '0.05'], { FAKE_CODEX_PID: pidFile })
  assert.equal(r.code, 1, r.out)
  assert.match(r.out, /시간 초과/)
  assert.match(r.out, /다시 실행해도 됩니다/)
  await new Promise((ok) => setTimeout(ok, 500))
  assert.throws(() => process.kill(Number(fs.readFileSync(pidFile, 'utf8')), 0))
  assert.ok(!fs.existsSync(path.join(d, '.jira-auto.lock')))
})
