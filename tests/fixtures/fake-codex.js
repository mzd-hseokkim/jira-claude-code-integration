// auto-codex.js 테스트용 가짜 codex. `codex exec ... -o <file> -` 호출을 받아 단계별 결과 JSON을 쓴다.
// FAKE_CODEX_LOG: 호출 기록(JSONL), FAKE_CODEX_SCENARIO: pass | fix (첫 verify 미통과 → fix → 통과) | self (approach가 본인 승인)
//   | checks (첫 verify가 검사 명령 실패 → fix가 검사 통과) | checks-open (fix가 수렴하지 못함)
//   | ask (impl이 사람 확인이 필요한 질문을 남기고 awaiting_answers)
const fs = require('fs')

const argv = process.argv.slice(2)
if (process.env.FAKE_CODEX_SCENARIO === 'hang') {   // 손자 프로세스까지 남기고 끝나지 않는다
  const c = require('child_process').spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' })
  fs.writeFileSync(process.env.FAKE_CODEX_PID, String(c.pid))
  setInterval(() => {}, 1000)
  return
}
const val = (flag) => argv[argv.indexOf(flag) + 1]
const logFile = process.env.FAKE_CODEX_LOG
const prompt = fs.readFileSync(0, 'utf8')
const calls = fs.existsSync(logFile) ? fs.readFileSync(logFile, 'utf8').trim().split('\n').filter(Boolean).map(JSON.parse) : []

const fix = /검증 미통과 항목을 고쳐라/.test(prompt)
const step = fix ? 'verify-fix' : (/의 (\S+) 단계를 수행하라/.exec(prompt) || [])[1]
const schema = JSON.parse(fs.readFileSync(val('--output-schema'), 'utf8'))
fs.appendFileSync(logFile, JSON.stringify({ step, cd: val('-C'), argv, schemaStrict: schema.additionalProperties === false, prompt }) + '\n')

const steps = [...new Set(calls.map((c) => c.step).filter((s) => s && s !== 'verify-fix'))]
const verifyCount = calls.filter((c) => c.step === 'verify').length
const base = { step, result: 'success', cwdVerified: true, level: null, prUrl: 'https://github.com/o/r/pull/1', failureReason: null }
let out
const scenario = process.env.FAKE_CODEX_SCENARIO || 'pass'
const checks = scenario.startsWith('checks')
if (step === 'verify') {
  const pass = !['fix', 'checks', 'checks-open'].includes(scenario) || verifyCount > 0
  out = {
    ...base,
    completedStepsAfter: pass ? [...steps, 'verify'] : steps,
    metrics: { acTotal: 4, acMet: pass ? 4 : 3, acUnmet: pass ? 0 : 1, acUnverified: 0, checksPassed: pass || !checks, criticalCount: 0, warningCount: 0, infoCount: 0 },
    unmet: pass ? [] : [checks ? '검사 실패: format:check — src/a.ts' : 'AC-02 취소 권한 검사 누락 — src/order/cancel.ts:42'],
  }
} else if (step === 'verify-fix') {
  const checksExit = checks ? (scenario === 'checks' ? 0 : 1) : null
  out = { ...base, completedStepsAfter: steps, filesEdited: ['src/order/cancel.ts'], converged: scenario !== 'checks-open', innerLoopIterations: 2, sensorSummary: scenario === 'checks-open' ? 'format:check 1건' : null, checksExit, testDispute: null }
} else if (step === 'impl' && scenario === 'ask') {
  out = { ...base, result: 'awaiting_answers', completedStepsAfter: steps }
  const ctxFile = require('node:path').join(val('-C'), '.greenlight-context.json')
  fs.writeFileSync(ctxFile, JSON.stringify({ ...JSON.parse(fs.readFileSync(ctxFile, 'utf8')), questions: JSON.parse(process.env.FAKE_CODEX_QUESTIONS || '[]') }))
} else {
  out = { ...base, completedStepsAfter: [...steps, step], gateStatus: scenario === 'self' ? 'approved' : 'not_required', gateDetail: null, awaitingArtifact: 'spec·plan', awaitingKind: process.env.FAKE_CODEX_SCENARIO === 'self' ? 'none' : 'approval' }
}
fs.writeFileSync(val('-o'), JSON.stringify(out))
