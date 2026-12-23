// auto-claude.js 테스트용 가짜 claude. 호출을 기록하고 FAKE_CLAUDE_STATUSES(쉼표 구분)의 n번째 status로 run-log 한 줄을 남긴다.
// status가 `none`이면 run-log를 남기지 않는다. `limit`·`network`·`auth`·`budget`은 run-log 없이 그 오류로 끝난다(`$`를 붙이면 비용이 든 실행). `aborted!`는 retryable인 aborted다.
const fs = require('fs')
const path = require('path')

const logFile = process.env.FAKE_CLAUDE_LOG
const calls = fs.existsSync(logFile) ? fs.readFileSync(logFile, 'utf8').trim().split('\n').filter(Boolean) : []
fs.appendFileSync(logFile, JSON.stringify({
  argv: process.argv.slice(2), cwd: process.cwd(),
  headless: process.env.GREENLIGHT_HEADLESS, ceiling: process.env.CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS,
}) + '\n')

const statuses = (process.env.FAKE_CLAUDE_STATUSES || 'completed').split(',')
const status = statuses[Math.min(calls.length, statuses.length - 1)]
const ERRORS = {
  limit: { terminal_reason: 'api_error', api_error_status: 429, api_error: 'usage_limit_reached', result: process.env.FAKE_CLAUDE_LIMIT || "You've hit your 5-hour limit" },
  network: { terminal_reason: 'api_error', api_error_status: null, api_error: 'connection_failed', result: 'API Error: Connection refused (ECONNREFUSED)' },
  auth: { terminal_reason: 'api_error', api_error_status: 401, api_error: 'authentication_failed', result: 'Invalid API key' },
  budget: { subtype: 'error_max_budget_usd' },
}
const error = ERRORS[status.replace('$', '')]
if (error) {
  process.stdout.write(JSON.stringify({ is_error: true, total_cost_usd: status.endsWith('$') ? 1.5 : 0, ...error }))
  process.exitCode = 1
  return
}
if (status !== 'none') {
  const dir = path.join(process.env.FAKE_CLAUDE_REPO, 'docs', 'run-log')
  fs.mkdirSync(dir, { recursive: true })
  fs.appendFileSync(path.join(dir, '_index.jsonl'), JSON.stringify({
    taskId: 'DEMO-1', kind: 'auto', timestamp: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
    status: status.replace('!', ''), retryable: status.endsWith('!') || null, reason: 'fake', prUrl: 'https://github.com/o/r/pull/1',
  }) + '\n')
}
process.stdout.write(JSON.stringify({ total_cost_usd: 1.5, is_error: false }))
