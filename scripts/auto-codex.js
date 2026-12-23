#!/usr/bin/env node
// auto-codex.js: Codex CLI용 auto runner.
// auto.workflow.js(제어 흐름 단일 출처)를 그대로 로드하고, Workflow 도구의 agent()를 단계마다
// 새 `codex exec` 프로세스로 대신한다. 설계: tasks/harness-adapter-design.md §6.
//
// Usage (worktree에서): node <scriptsDir>/auto-codex.js [<TASK-ID>] [--model <m>] [--bypass-hook-trust] [--fix "<고칠 것>"]… [--force] [--stage-timeout <분>]
//   --fix: 검증 뒤 고칠 것을 fix 단계로 넘긴다 (반복 가능). 직전 검증 기록을 지우고 수정 → 재검증한다.
//   --force: 다른 실행이 이 worktree를 잠그고 있어도 넘겨받는다.
//   --stage-timeout: 한 단계의 제한 시간(기본 90분). 넘으면 그 단계의 프로세스를 끝내고 멈춘다.
// 잠금·답 반영·질문 게시·run-log는 scripts/auto-run.py가 한다 (Claude launcher와 같다).
// 환경변수: CODEX_BIN(기본 codex, .js면 node로 실행), PYTHON(기본 python3)
// exit: 0 completed·awaiting_approval·awaiting_answers / 1 그 밖의 status / 2 실행 전 중단(인자·worktree·등급)

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawn, spawnSync } = require('child_process')
const { contextPath } = require('./names')

// Claude 모델 등급 → Codex 추론 강도. 모델 자체는 사용자 Codex 설정(또는 --model)을 따른다.
const EFFORT = { haiku: 'low', sonnet: 'medium', opus: 'high' }

function parseArgs(argv) {
  const opts = { taskId: null, model: null, bypassHookTrust: false, fixItems: [], force: false, stageTimeout: 90 }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--model') opts.model = argv[++i]
    else if (a === '--bypass-hook-trust') opts.bypassHookTrust = true
    else if (a === '--force') opts.force = true
    else if (a === '--stage-timeout') {
      opts.stageTimeout = Number(argv[++i])
      if (!(opts.stageTimeout > 0)) throw new Error('--stage-timeout은 0보다 큰 분 단위 숫자다')
    } else if (a === '--fix') opts.fixItems.push(argv[++i])
    else if (!a.startsWith('-')) {
      if (opts.taskId) throw new Error(`TASK-ID는 하나만 받는다: ${opts.taskId}, ${a}`)
      opts.taskId = a
    }
    else throw new Error(`알 수 없는 옵션: ${a}`)
  }
  return opts
}

// codex --output-schema는 strict 형식(모든 키 required, additionalProperties false)을 요구한다.
// 선택 키는 null 허용으로 바꿔 required에 넣는다.
function strictify(schema) {
  if (!schema || typeof schema !== 'object') return schema
  const s = { ...schema }
  if (s.type === 'object' && s.properties) {
    const required = new Set(s.required || [])
    s.properties = Object.fromEntries(Object.entries(s.properties).map(([k, v]) => {
      let p = strictify(v)
      if (!required.has(k)) {
        const types = Array.isArray(p.type) ? p.type : [p.type]
        p = { ...p, type: types.includes('null') ? types : [...types, 'null'] }
        if (p.enum && !p.enum.includes(null)) p.enum = [...p.enum, null]
      }
      return [k, p]
    }))
    s.required = Object.keys(s.properties)
    s.additionalProperties = false
  }
  if (s.type === 'array' || (Array.isArray(s.type) && s.type.includes('array'))) {
    if (s.items) s.items = strictify(s.items)
  }
  return s
}

function readJson(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')) } catch { return null }
}

function quoteWin(a) {
  return /[\s"&|<>^]/.test(a) ? `"${a.replace(/"/g, '\\"')}"` : a
}

// codex가 띄운 셸·테스트 프로세스까지 끝낸다
function killTree(child) {
  if (process.platform === 'win32') spawnSync('taskkill', ['/T', '/F', '/PID', String(child.pid)])
  else try { process.kill(-child.pid, 'SIGKILL') } catch { child.kill('SIGKILL') }
}

let running = null
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { if (running) killTree(running); process.exit(130) })

function runCodex(bin, codexArgs, prompt, logFile, timeoutMs) {
  return new Promise((resolve) => {
    const out = fs.openSync(logFile, 'w')
    const io = { stdio: ['pipe', out, out], detached: process.platform !== 'win32' }   // 묶어서 끝내려고 프로세스 그룹을 나눈다
    let child
    if (bin.endsWith('.js')) {
      child = spawn(process.execPath, [bin, ...codexArgs], io)
    } else if (process.platform === 'win32') {
      // npm 설치 codex는 .cmd shim이라 셸 없이 spawn할 수 없다
      child = spawn([bin, ...codexArgs].map(quoteWin).join(' '), { ...io, shell: true })
    } else {
      child = spawn(bin, codexArgs, io)
    }
    running = child
    let timedOut = false
    const timer = setTimeout(() => { timedOut = true; killTree(child) }, timeoutMs)
    const finish = (r) => { if (running !== child) return; running = null; clearTimeout(timer); fs.closeSync(out); resolve(r) }
    child.on('error', (e) => finish({ code: -1, error: e.message }))
    child.on('close', (code) => finish({ code, timedOut }))
    child.stdin.on('error', () => {})   // 먼저 끝난 프로세스에 쓰면 나는 오류. 결과는 close가 정한다
    child.stdin.end(prompt)
  })
}

function makeAgent({ worktreePath, runDir, opts, bin }) {
  let seq = 0
  return async function agent(prompt, { label, model, schema }) {
    seq++
    const stem = `${String(seq).padStart(2, '0')}-${String(label).replace(/[^\w.-]+/g, '_')}`
    const schemaFile = path.join(runDir, `${stem}.schema.json`)
    const lastFile = path.join(runDir, `${stem}.last.json`)
    const logFile = path.join(runDir, `${stem}.log`)
    fs.writeFileSync(schemaFile, JSON.stringify(strictify(schema)))
    const codexArgs = [
      'exec', '-C', worktreePath,
      // 단계마다 커밋·push·Jira 호출을 하므로 샌드박스 안에서는 돌지 않는다 (harness-adapter-design §3.6)
      '-s', 'danger-full-access', '-c', 'approval_policy=never',
      '-c', `model_reasoning_effort=${EFFORT[model] || 'medium'}`,
      '--output-schema', schemaFile, '-o', lastFile,
    ]
    if (opts.model) codexArgs.push('-m', opts.model)
    if (opts.bypassHookTrust) codexArgs.push('--dangerously-bypass-hook-trust')
    codexArgs.push('-')
    const t0 = Date.now()
    console.log(`▶ ${label} (effort ${EFFORT[model] || 'medium'}) — 로그: ${logFile}`)
    const r = await runCodex(bin, codexArgs, prompt, logFile, opts.stageTimeout * 60000)
    const sec = Math.round((Date.now() - t0) / 1000)
    const result = readJson(lastFile)
    if (r.timedOut) {
      console.log(`  ✗ ${label} ${sec}s — 시간 초과`)
      throw new Error(`${opts.stageTimeout}분 안에 끝나지 않았다 (--stage-timeout으로 늘릴 수 있다). 로그: ${logFile}`)
    }
    if (r.code !== 0 || !result) {
      console.log(`  ✗ ${label} ${sec}s — codex exit ${r.code}${r.error ? ` (${r.error})` : ''}${result ? '' : ', 결과 JSON 없음'}`)
      if (!result) throw new Error(`codex exit ${r.code}${r.error ? ` (${r.error})` : ''}, 결과 없음. 로그: ${logFile}`)
      return result
    }
    console.log(`  ✓ ${label} ${sec}s — ${result.result}`)
    return result
  }
}

// scripts/auto-run.py 호출. 실패하면 이유를 던진다
function autoRun(sub, taskId, extra, input) {
  const py = spawnSync(process.env.PYTHON || 'python3', [path.join(__dirname, 'auto-run.py'), sub, taskId, ...extra], { input, encoding: 'utf8' })
  if (py.status !== 0) throw new Error((py.stderr || (py.error && py.error.message) || '').trim().split('\n').pop())
  return JSON.parse(py.stdout)
}

function show(taskId, out) {
  for (const n of out.notes || []) console.log(`⚠ ${n}`)
  console.log(`\n${render(taskId, out.result, out.open, out.approveLine)}`)
  if (!out.runLog) console.log('⚠ run-log 기록 실패 (결과에는 영향 없음)')
}

function render(taskId, r, open = [], approveLine = null) {
  const steps = (r.completedSteps || []).join(', ') || '없음'
  const pr = r.prUrl || '-'
  const unmet = (r.unmet || []).map((u) => `  - ${u}`).join('\n')
  const m = r.metrics || {}
  switch (r.status) {
    case 'completed':
      return `✅ 리뷰 요청 준비됨 — ${taskId}\n${m.issueResolved === 'unverified' ? '- ⚠ 이슈 재현은 사람이 확인해야 합니다 — verification.md "직접 확인할 것" 첫 줄\n' : ''}- 수용 조건: ${m.acMet}/${m.acTotal} 충족 (미확인 ${m.acUnverified})\n- fix loop: ${r.fixAttempts}회\n- PR: ${pr} (draft)\n\ndiff와 검증 결과를 직접 확인한 뒤 \`gh pr ready <번호>\`로 리뷰를 요청하세요. 머지는 코드 오너가 합니다.\n머지 뒤: \`$greenlight-done ${taskId}\``
    case 'awaiting_approval':
      return `⏸ 승인 대기 — ${taskId} (${r.artifact})\n- PR: ${pr} (draft)${r.gateDetail ? `\n- 승인 확인 결과 — ${r.gateDetail}` : ''}\n\n승인자가 PR에 아래 한 줄을 코멘트로 남기면 runner를 다시 실행해 이어서 진행합니다.\n\n    ${approveLine}`
    case 'awaiting_answers': {
      const inJira = open.filter((q) => q.commentUrl)
      const qs = open.map((q) => `- ${q.id}. ${q.text}\n${(q.options || []).map((o, i) => `    ${i + 1}. ${o.label}${o.effect ? ` — ${o.effect}` : ''}${i === 0 ? ' (제안)' : ''}`).join('\n')}`).join('\n')
      return `⏸ 답변 대기 — ${taskId} (${r.stage} 단계)\n${qs || '- (질문 기록 없음 — .greenlight-context.json questions 확인)'}\n- PR: ${pr} (draft)\n\n${inJira.length ? `Jira 코멘트에 답하면 runner를 다시 실행할 때 반영합니다: ${inJira[0].commentUrl}` : `답마다 아래처럼 기록한 뒤 runner를 다시 실행하면 ${r.stage} 단계부터 이어 갑니다.\n    python3 "${__dirname.replace(/\\/g, '/')}/context-update.py" ${taskId} - - .greenlight-context.json --questions '{"id":"<Q-NN>","answer":{"choice":"<고른 선택지>","note":""}}'`}`
    }
    case 'already_running':
      return `⏸ 이미 실행 중 — ${taskId}\n${r.reason}. 그 실행이 끝난 뒤 다시 실행하세요. 끝난 실행이 확실하면 --force를 붙입니다.`
    case 'level_unconfirmed':
      return `⏸ 등급이 확정되지 않아 멈췄습니다. Codex 세션에서 \`$greenlight-start ${taskId}\`로 등급을 확정하세요.`
    case 'aborted':
      return `❌ Auto 모드 중단${r.failedStage ? `: ${r.failedStage} 단계 실패` : ''}\n원인: ${r.reason}${r.retryable ? '\n일시적인 오류로 보입니다. 잠시 뒤 그대로 다시 실행해도 됩니다.' : ''}\n현재 진행: ${steps}\n해결 후 runner를 다시 실행하세요${r.failedStage ? `. 해당 단계만 직접 실행하려면 \`$greenlight-${r.failedStage === 'verify-fix' ? 'impl' : r.failedStage} ${taskId}\`` : ''}`
    case 'handed_over':
      return `⏹ 작업 담당자가 직접 보기로 했습니다 — ${taskId}\n직접 고쳐 커밋한 뒤 runner를 다시 실행하면 처음부터 검증합니다.`
    case 'scope_shortfall':
      return `❌ Auto 모드 중단 (scope shortfall): 미충족 수용 조건 ${m.acUnmet}/${m.acTotal}, Critical ${m.criticalCount}건${m.issueResolved === 'unresolved' ? ', 이슈 미해결' : ''} (기준: 미충족 2건 이상이면서 30% 초과, Critical 3건 이상, 또는 이슈 미해결)\n${unmet}\n단일 수정으로 메우기 어려운 누락으로 보여 자동 수정을 건너뜁니다. plan.md·spec.md를 고쳐 재승인받거나, 직접 보완한 뒤 \`$greenlight-verify ${taskId}\`, 또는 미충족 범위를 새 이슈로 나누세요.`
    case 'fix_unconverged':
      return `❌ Auto 모드 중단: 수정이 lint/typecheck/이 작업의 테스트(직전 검증이 검사 실패면 검사 명령까지)로 수렴하지 않았습니다 (inner loop ${r.innerLoopIterations}회)\n마지막 센서 출력: ${r.sensorSummary || '-'}\nworktree에서 직접 고친 뒤: \`$greenlight-verify ${taskId}\``
    case 'fix_exhausted':
      return `❌ Auto 모드 중단: 검증을 2회 수정 후에도 통과하지 못했습니다.\n미해결:\n${unmet}\n검증 결과: work/${taskId}/evidence/verification.md (L1은 PR 본문)`
    default:
      return `결과: ${JSON.stringify(r)}`
  }
}

async function main() {
  let opts
  try { opts = parseArgs(process.argv.slice(2)) } catch (e) { console.error(`❌ ${e.message}`); return 2 }
  const cwd = process.cwd()
  const ctxFile = contextPath(cwd)
  const ctx = readJson(ctxFile)
  if (!ctx) { console.error('❌ 이 디렉터리에 .greenlight-context.json이 없습니다. 작업 worktree에서 실행하세요.'); return 2 }
  const taskId = opts.taskId || ctx.taskId
  if (!taskId) { console.error('❌ TASK-ID를 찾지 못했습니다. 인자로 넘기세요.'); return 2 }

  let start
  try {
    start = autoRun('begin', taskId, ['--no-ask', '--pid', String(process.pid), ...(opts.force ? ['--force'] : []),
      ...opts.fixItems.filter(Boolean).flatMap((f) => ['--fix', f])])
  } catch (e) { console.error(`❌ ${e.message}`); return 2 }
  if (!start.ready) {
    show(taskId, start)
    return { awaiting_answers: 0, level_unconfirmed: 2 }[start.result.status] ?? 1
  }
  for (const n of start.notes) console.log(`⚠ ${n}`)
  const args = { ...start.args, harness: 'codex' }
  const level = args.level

  const runDir = fs.mkdtempSync(path.join(os.tmpdir(), `greenlight-auto-${taskId}-`))
  console.log(`🚀 Auto 모드 (Codex): ${taskId} (${level})\n완료된 단계: ${args.completedSteps.join(', ') || '없음'}\n다음 사람 게이트까지 진행합니다. 단계 로그: ${runDir}`)

  // auto.workflow.js는 Workflow 도구용 스크립트(최상위 await·return)라 함수 본문으로 감싸 실행한다
  const src = fs.readFileSync(path.join(__dirname, 'auto.workflow.js'), 'utf8').replace(/^export const meta =/m, 'const meta =')
  const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
  const workflow = new AsyncFunction('args', 'agent', 'log', src)
  const agent = makeAgent({ worktreePath: args.worktreePath, runDir, opts, bin: process.env.CODEX_BIN || 'codex' })
  let result
  try {
    result = await workflow(args, agent, (msg) => console.log(`· ${msg}`))
  } catch (e) {
    result = { status: 'aborted', failedStage: null, reason: `실행기 오류: ${e.message}`, completedSteps: args.completedSteps, level, prUrl: null }
  }
  const out = autoRun('end', taskId, ['--token', start.token], JSON.stringify(result))
  show(taskId, out)
  return ['completed', 'awaiting_approval', 'awaiting_answers'].includes(out.result.status) ? 0 : 1
}

if (require.main === module) {
  main().then((code) => process.exit(code), (e) => { console.error(`❌ ${e.stack || e}`); process.exit(1) })
}

module.exports = { strictify, parseArgs }
