#!/usr/bin/env node
// auto-claude.js: `claude -p "/jira-task auto <KEY>"`를 무인 실행 설정으로 돌리고, 사람을 기다리며 멈추면
// LLM 없이 재개 신호만 확인하다가 이어서 실행한다. 신호와 status별 행동은 docs/run-log/README.md "외부 실행기 계약".
//
// Usage (메인 레포나 작업 worktree에서):
//   node <scriptsDir>/auto-claude.js <TASK-ID> [--once] [--interval <초>] [--wait-hours <시간>] [--budget <USD>] [--permission-mode <모드>] [--json]
//   --once: 한 번만 실행하고 끝낸다(기다리지 않는다).
//   --interval: 재개 신호를 확인하는 간격(기본 120초).
//   --wait-hours: 신호를 기다리는 최대 시간(기본 12). 넘으면 끝내고, 같은 명령으로 이어 간다.
//   --budget: 실행 한 번의 비용 상한(`claude --max-budget-usd`, 기본 20).
//   --permission-mode: 기본 acceptEdits.
//   --json: stdout에는 JSON 이벤트만 한 줄에 하나씩 쓰고, 사람이 읽는 출력은 stderr로 보낸다. 형식은 docs/run-log/README.md "jira-auto --json".
// 환경변수: CLAUDE_BIN(기본 claude, .js면 node로 실행), PYTHON(기본 python3)
// exit: 0 completed·plan_ready, 기다리다 끝냄(--once·대기 시간 초과) / 1 사람이 봐야 하는 중단 / 2 실행 전 중단(인자·worktree·등급)

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawn, spawnSync } = require('child_process')

const TOOLS = 'Skill,Workflow,Agent,Bash'
const SETTINGS = '{"enableWorkflows":true}'   // Pro 요금제는 Workflow 도구가 기본으로 꺼져 있다
const MAX_RETRY = 3   // 일시적 오류가 진행 없이 이어질 때 다시 실행하는 횟수. 비용이 들지 않은 실패는 세지 않는다
const MAX_BACKOFF = 900   // 일시적 오류 뒤 다시 실행하기까지의 최대 간격(초)

function parseArgs(argv) {
  const opts = { taskId: null, once: false, interval: 120, waitHours: 12, budget: 20, permissionMode: 'acceptEdits', json: false }
  const num = (flag, v, min) => {
    const n = Number(v)
    if (!(n >= min)) throw new Error(`${flag}은 ${min} 이상의 숫자다`)
    return n
  }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--once') opts.once = true
    else if (a === '--json') opts.json = true
    else if (a === '--interval') opts.interval = num(a, argv[++i], 0)
    else if (a === '--wait-hours') opts.waitHours = num(a, argv[++i], 0)
    else if (a === '--budget') opts.budget = num(a, argv[++i], 0)
    else if (a === '--permission-mode') opts.permissionMode = argv[++i]
    else if (!a.startsWith('-')) {
      if (opts.taskId) throw new Error(`TASK-ID는 하나만 받는다: ${opts.taskId}, ${a}`)
      opts.taskId = a
    }
    else throw new Error(`알 수 없는 옵션: ${a}`)
  }
  if (!opts.taskId) throw new Error('TASK-ID를 인자로 넘긴다')
  return opts
}

// --json이면 stdout은 이벤트 전용이다. finished 뒤에는 아무 이벤트도 쓰지 않는다
let json = false, taskKey = null, finished = false
const say = (text) => (json ? console.error : console.log)(text)
function emit(type, data) {
  if (!json || finished) return
  finished = type === 'finished'
  process.stdout.write(`${JSON.stringify({ schemaVersion: 1, type, taskId: taskKey, timestamp: new Date().toISOString(), ...data })}\n`)
}
// 파이프에 쓴 이벤트가 다 나간 뒤에 끝낸다
const quit = (code) => process.stdout.write('', () => process.exit(code))

function readJson(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')) } catch { return null }
}

// cwd가 그 태스크의 worktree면 cwd, 메인 레포면 aggregate tasks[]의 worktreePath
function findWorktree(cwd, taskId) {
  const ctx = readJson(path.join(cwd, '.jira-context.json'))
  if (!ctx) return null
  if (!Array.isArray(ctx.tasks)) return ctx.taskId === taskId ? cwd : null
  const t = ctx.tasks.find((x) => (x.taskId || x.key) === taskId)
  return t && t.worktreePath && fs.existsSync(t.worktreePath) ? t.worktreePath : null
}

// run-log 한 줄 → 다음 행동. retries는 지금까지 이어진 일시적 오류 횟수
function decide(entry, retries = 0) {
  switch (entry.status) {
    case 'completed':
    case 'plan_ready':
      return { action: 'done' }
    case 'awaiting_answers':
      return { action: 'wait', signal: 'answers' }
    case 'awaiting_approval':
      // L2의 "spec·plan"은 plan 승인 하나로 확인한다(sdlc-gate.py check는 L2의 spec을 받지 않는다)
      return { action: 'wait', signal: 'approval', artifacts: [String(entry.artifact || 'plan').split('·').pop()] }
    case 'already_running':
      return { action: 'wait', signal: 'retry' }
    case 'level_unconfirmed':
      return { action: 'stop', code: 2 }
    case 'aborted':
      if (entry.retryable && (entry.free || retries < MAX_RETRY)) return { action: 'wait', signal: 'retry', retry: true }
      return { action: 'stop', code: 1 }
    default:
      return { action: 'stop', code: 1 }
  }
}

// claude가 API 오류(사용량 한도, 네트워크, 서버 오류)로 끝나면 세션이 run-log를 남기지 못한다.
// 다시 실행하면 될 오류면 run-log 한 줄을 대신할 결과를, 아니면 null을 돌려준다
function apiFailure(out, completedSteps = []) {
  if (!out.is_error || out.terminal_reason !== 'api_error') return null
  const s = Number(out.api_error_status) || 0
  const text = String(out.result || out.api_error || 'API 오류')
  const temporary = s ? s === 408 || s === 429 || s >= 500
    : /connect|network|time[d_ ]*out|socket|overloaded|fetch failed|ECONN|ENOTFOUND|EAI_AGAIN/i.test(`${out.api_error} ${text}`)
  if (!temporary) return null
  return { status: 'aborted', retryable: true, reason: text, completedSteps, free: !(Number(out.total_cost_usd) > 0) }
}

// "resets 8:40pm (Asia/Seoul)", "resets Dec 25, 3pm (Asia/Seoul)" → 다시 실행할 시각(ms). 읽지 못하면 null
function resetAt(text, now = Date.now()) {
  const m = /resets (?:at )?(?:([a-z]{3})[a-z]* (\d{1,2})(?:,| at)* )?(\d{1,2})(?::(\d{2}))? ?([ap])m(?: \(([^)]+)\))?/i.exec(text || '')
  if (!m || (m[6] && m[6] !== Intl.DateTimeFormat().resolvedOptions().timeZone)) return null
  const d = new Date(now)
  d.setHours((Number(m[3]) % 12) + (m[5].toLowerCase() === 'p' ? 12 : 0), Number(m[4] || 0), 0, 0)
  if (m[1]) {
    const month = 'janfebmaraprmayjunjulaugsepoctnovdec'.indexOf(m[1].toLowerCase()) / 3
    if (!Number.isInteger(month) || month < 0) return null
    d.setMonth(month, Number(m[2]))
    if (d.getTime() < now - 86400000) d.setFullYear(d.getFullYear() + 1)
  } else if (d.getTime() < now - 3600000) d.setDate(d.getDate() + 1)   // 방금 지난 시각은 내일이 아니라 지금이다
  return Math.max(d.getTime(), now) + 60000
}

function lastEntry(logFile, taskId, sinceMs) {
  let lines
  try { lines = fs.readFileSync(logFile, 'utf8').trim().split('\n') } catch { return null }
  for (let i = lines.length - 1; i >= 0; i--) {
    let e
    try { e = JSON.parse(lines[i]) } catch { continue }
    if (e.taskId !== taskId || e.kind !== 'auto') continue
    return Date.parse(e.timestamp) >= sinceMs - 1000 ? e : null   // timestamp는 초 단위
  }
  return null
}

function quoteWin(a) {
  return /[\s"&|<>^]/.test(a) ? `"${a.replace(/"/g, '\\"')}"` : a
}

let running = null
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { if (running) running.kill(); emit('finished', { outcome: 'interrupted', exitCode: 130, killedBy: sig }); quit(130) })

function runClaude(bin, args, cwd, logFile) {
  return new Promise((resolve) => {
    const out = fs.openSync(logFile, 'w')
    const io = { cwd, stdio: ['ignore', out, 'inherit'],
      env: { ...process.env, JIRA_TASK_HEADLESS: '1', CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS: '0' } }
    let child
    if (bin.endsWith('.js')) child = spawn(process.execPath, [bin, ...args], io)
    else if (process.platform === 'win32') child = spawn([bin, ...args].map(quoteWin).join(' '), { ...io, shell: true })
    else child = spawn(bin, args, io)
    running = child
    const finish = (code) => { if (running !== child) return; running = null; fs.closeSync(out); resolve(code) }
    child.on('error', () => finish(-1))
    child.on('close', finish)
  })
}

function py(script, args, cwd) {
  const r = spawnSync(process.env.PYTHON || 'python3', [path.join(__dirname, script), ...args], { cwd, encoding: 'utf8' })
  if (r.error) throw new Error(`${script}를 실행하지 못했다: ${r.error.message} (PYTHON 환경변수로 python 실행 파일을 지정한다)`)
  return r
}

// 재개 신호. LLM을 쓰지 않는다. 반영하지 않은 답은 이유를 한 번씩 알린다
const told = new Set()
function signaled(step, taskId, worktree) {
  if (step.signal === 'answers') {
    const r = py('jira-cli.py', ['answers', 'pull', taskId, '--ctx', path.join(worktree, '.jira-context.json')], worktree)
    let out
    try { out = JSON.parse(r.stdout) } catch { return false }
    for (const g of out.ignored || []) {
      if (told.has(g.url)) continue
      told.add(g.url)
      emit('answer_ignored', { reason: g.reason, url: g.url, openQuestions: out.open || [] })
      say(`  ⚠ 반영하지 않은 답: ${g.reason} — ${g.url}\n    답을 기다리는 질문: ${(out.open || []).join(', ')}`)
    }
    return out.all_answered === true
  }
  if (step.signal === 'approval') {
    return step.artifacts.every((a) => py('sdlc-gate.py', ['check', taskId, a], worktree).status === 0)
  }
  return Date.now() >= (step.at || 0)   // retry: 정한 시각이 되면 다시 실행한다
}

// 검증 미통과로 멈춘 실행은 reason이 없다 — 수치와 지적이 적힌 곳을 알린다.
const VERIFY_STOPS = {
  scope_shortfall: '한 번의 자동 수정으로 메우기 어려운 누락으로 보여 수정을 건너뛰었습니다',
  fix_exhausted: '자동 수정을 두 번 했지만 검증을 통과하지 못했습니다',
  fix_unconverged: '자동 수정이 lint·typecheck·테스트를 통과하지 못했습니다',
}
function verdict(entry, taskId) {
  const m = entry.metrics
  if (!VERIFY_STOPS[entry.status] || !m) return null
  return `검증 미통과 — 수용 조건 ${m.acTotal}건 중 미충족 ${m.acUnmet}, 미확인 ${m.acUnverified}, Critical ${m.criticalCount}건. ${VERIFY_STOPS[entry.status]}.\n지적 내용: Jira의 Verification 코멘트와 work/${taskId}/evidence/verification.md\n고칠 것을 Jira 코멘트에 \`FIX <고칠 것>\`으로 남기고 다시 실행하면 수정부터 이어 갑니다. 직접 보완했으면 대화 세션에서 \`/jira-task verify ${taskId}\`로 다시 검증합니다.`
}

// 통과했어도 사람이 봐야 할 것: 미확인 건수와 verification.md의 "직접 확인할 것"
function manualChecks(taskId, worktree) {
  let text = ''
  try { text = fs.readFileSync(path.join(worktree, 'work', taskId, 'evidence', 'verification.md'), 'utf8') } catch { /* L1은 없다 */ }
  return ((text.match(/\*\*직접 확인할 것\*\*:[^\n]*\n?((?:[ \t]*\S[^\n]*\n?)*)/) || [])[0] || '')
    .replace(/\*\*직접 확인할 것\*\*:/, '').split(/\r?\n/).map((l) => l.trim()).filter((l) => l && l !== '없음')
}

function leftovers(entry, taskId, worktree) {
  const m = entry.metrics
  if (!m) return ''
  const todo = manualChecks(taskId, worktree)
  const head = `- 수용 조건 ${m.acTotal}건 중 충족 ${m.acMet}, 미확인 ${m.acUnverified} · Warning ${m.warningCount || 0}건${m.warningCount ? '(그대로 두기로 함)' : ''}`   // 경고가 남으면 auto-run.py가 먼저 묻는다
  if (!m.acUnverified && !todo.length) return `\n${head}`
  return `\n${head}\n⚠ 리뷰를 요청하기 전에 직접 확인할 것${todo.length ? `:\n${todo.map((l) => `  ${l.length > 300 ? `${l.slice(0, 300)}…` : l}`).join('\n')}` : ` — work/${taskId}/evidence/verification.md`}`
}

const openQuestions = (worktree) => ((readJson(path.join(worktree, '.jira-context.json')) || {}).questions || []).filter((q) => !q.answer)

function describe(taskId, entry, worktree) {
  const pr = entry.prUrl ? `\n- PR: ${entry.prUrl}` : ''
  switch (entry.status) {
    case 'completed': return `✅ 리뷰 요청 준비됨 — ${taskId}${pr}${leftovers(entry, taskId, worktree)}\n고칠 것은 Jira 코멘트나 PR에 \`FIX <고칠 것>\`으로 남기고 같은 명령을 다시 실행합니다.`
    case 'plan_ready': return `✅ 계획까지 작성됨 — ${taskId}${pr}`
    case 'awaiting_answers': {
      const open = openQuestions(worktree)
      const url = (open.find((q) => q.commentUrl) || {}).commentUrl
      return `⏸ 답변 대기 — ${taskId} (${entry.stoppedAt || '-'} 단계)\n${open.map((q) => `- ${q.id}. ${q.text}`).join('\n')}${url ? `\nJira 코멘트에 \`ANSWER ${open[0].id} <번호>\` 형식으로 답합니다: ${url}` : ''}`
    }
    case 'awaiting_approval': return `⏸ 승인 대기 — ${taskId} (${entry.artifact || 'plan'})${pr}${entry.gateDetail ? `\n- ${entry.gateDetail}` : ''}`
    case 'already_running': return `⏸ 이미 실행 중 — ${taskId}. ${entry.reason || ''}`
    case 'level_unconfirmed': return `⏸ 등급이 확정되지 않았습니다. 대화 세션에서 \`/jira-task start ${taskId}\`로 확정한 뒤 다시 실행합니다.`
    case 'handed_over': return `⏹ 작업 담당자가 직접 보기로 했습니다 — ${taskId}${pr}\n직접 고쳐 커밋한 뒤 같은 명령을 다시 실행하면 처음부터 검증합니다. 고칠 것을 Jira 코멘트나 PR에 \`FIX <고칠 것>\`으로 남기고 다시 실행하면 수정부터 이어 갑니다.`
    default: return `❌ 중단 — ${taskId} (${entry.status}${entry.failedStage ? `, ${entry.failedStage} 단계` : ''})\n원인: ${entry.reason || verdict(entry, taskId) || '-'}${pr}`
  }
}

const sleep = (sec) => new Promise((r) => setTimeout(r, sec * 1000))

// 실행 중 진행 표시. `claude -p`는 끝날 때만 출력하므로 worktree의 context와 커밋이 바뀌는 것을 읽어 보여 준다
const ROLES = { 'test-writer': '테스트 작성', implementer: '구현', verifier: '검증' }

// 커밋 전 작업 파일: git status의 경로와 수정 시각
function dirtyFiles(worktree) {
  const st = spawnSync('git', ['status', '--porcelain=v1', '-z', '-uall'], { cwd: worktree, encoding: 'utf8' })
  const parts = (st.stdout || '').split('\0').filter(Boolean)
  const files = {}
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i].slice(3)
    if (/^[RC]/.test(parts[i])) i++   // 이름 바꾸기는 다음 항목이 원래 경로
    try { files[p] = fs.statSync(path.join(worktree, p)).mtimeMs } catch { files[p] = 0 }
  }
  return files
}

function snapshot(worktree) {
  const ctx = readJson(path.join(worktree, '.jira-context.json')) || {}
  const git = spawnSync('git', ['log', '-1', '--format=%h %s'], { cwd: worktree, encoding: 'utf8' })
  return { steps: ctx.completedSteps || [], role: ctx.activeRole || null, head: (git.stdout || '').trim(), files: dirtyFiles(worktree) }
}

const fileList = (ps) => `${ps.slice(0, 3).join(', ')}${ps.length > 3 ? ` 외 ${ps.length - 3}개` : ''}`

// 진행 이벤트. message는 사람이 읽는 줄이고 나머지 필드는 --json이 그대로 내보낸다
function changeEvents(prev, cur) {
  const out = cur.steps.filter((s) => !prev.steps.includes(s)).map((s) => ({ kind: 'step_completed', step: s, message: `단계 완료: ${s}` }))
  if (cur.role && cur.role !== prev.role) out.push({ kind: 'role_changed', role: cur.role, message: `${ROLES[cur.role] || cur.role} 중` })
  if (cur.head && cur.head !== prev.head) out.push({ kind: 'commit', sha: cur.head.split(' ')[0], subject: cur.head.replace(/^\S+ ?/, ''), message: `커밋 ${cur.head}` })
  const added = Object.keys(cur.files || {}).filter((p) => !(p in (prev.files || {})))
  if (added.length) out.push({ kind: 'files_added', files: added.slice(0, 50), message: `작업 파일: ${fileList(added)}` })
  return out
}
const changes = (prev, cur) => changeEvents(prev, cur).map((e) => e.message)

// 이미 알린 파일을 다시 고친 것. 조용한 구간 요약에 쓴다
const touched = (prev, cur) => Object.keys(cur.files || {}).filter((p) => p in (prev.files || {}) && cur.files[p] !== prev.files[p])

// Workflow가 단계마다 남기는 기록(~/.claude/projects/<경로>/<세션>/subagents/workflows/<실행>/journal.jsonl).
// Claude Code 내부 형식이라 못 읽으면 조용히 건너뛴다
function journal(worktree, t0) {
  try {
    const dir = path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'projects', path.resolve(worktree).replace(/[^A-Za-z0-9]/g, '-'))
    const files = fs.readdirSync(dir).flatMap((s) => {
      const w = path.join(dir, s, 'subagents', 'workflows')
      return fs.existsSync(w) ? fs.readdirSync(w).map((r) => path.join(w, r, 'journal.jsonl')) : []
    }).filter((f) => fs.existsSync(f) && fs.statSync(f).mtimeMs >= t0)
    files.sort((a, b) => fs.statSync(a).mtimeMs - fs.statSync(b).mtimeMs)
    if (!files.length) return []
    return fs.readFileSync(files[files.length - 1], 'utf8').split('\n').filter(Boolean).map((l) => { try { return JSON.parse(l) } catch { return {} } })
  } catch { return [] }
}

function stageEvents(events) {
  const names = new Map()
  return events.flatMap((e) => {
    if (e.type === 'started') {
      const stage = String(e.label || '').split(':')[0]
      names.set(e.agentId, stage)
      return [{ kind: 'stage_started', stage, message: `▶ ${stage} 단계 시작` }]
    }
    if (e.type !== 'result') return []
    const r = e.result || {}, ok = r.result === 'success', stage = names.get(e.agentId) || r.step || null
    const why = String(r.testDispute ? `테스트 이견 — ${r.testDispute}` : r.failureReason || '').replace(/\s+/g, ' ').slice(0, 160)
    return [{ kind: 'stage_finished', stage, ok, reason: why || null, message: `${ok ? '✓' : '⏸'} ${stage || '단계'} ${ok ? '끝' : '멈춤'}${why ? `: ${why}` : ''}` }]
  })
}
const stageLines = (events) => stageEvents(events).map((e) => e.message)

function watch(worktree, t0, run) {
  let prev = snapshot(worktree), quiet = 0, shown = 0
  const edited = new Set()
  const report = (e) => {
    emit('progress', { run, elapsedSec: Math.round((Date.now() - t0) / 1000), ...e })
    say(`  · [${Math.round((Date.now() - t0) / 60000)}분] ${e.message}`)
  }
  const timer = setInterval(() => {
    const cur = snapshot(worktree)
    const stages = stageEvents(journal(worktree, t0))
    const events = [...stages.slice(shown), ...changeEvents(prev, cur)]
    for (const p of touched(prev, cur)) edited.add(p)
    shown = Math.max(shown, stages.length)
    prev = cur
    quiet = events.length ? 0 : quiet + 1
    events.forEach(report)
    if (quiet && quiet % 20 === 0) {
      report({ kind: 'quiet', quietSec: quiet * 15, files: [...edited].slice(0, 50), message: `진행 중 (${quiet / 4}분째 새 커밋·단계 기록 없음${edited.size ? `, 그동안 수정: ${fileList([...edited])}` : ''})` })
      edited.clear()
    }
  }, 15000)
  return () => clearInterval(timer)
}

// 시작할 때 보여 주는 카드. 한글·전각 글자는 두 칸으로 센다
const width = (s) => [...s].reduce((n, c) => n + (/[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/.test(c) ? 2 : 1), 0)

function nextStage(ctx) {
  const done = ctx.completedSteps || []
  const order = ctx.level === 'L1' ? ['test-write', 'impl', 'verify'] : ['approach', 'test-write', 'impl', 'verify']
  return order.find((s) => !done.includes(s)) || (done.includes('pr') ? 'done' : 'pr')
}

function card(title, rows) {
  const label = Math.max(...rows.map(([k]) => width(k)))
  const lines = rows.map(([k, v]) => `${k}${' '.repeat(label - width(k))}  ${v}`)
  const w = Math.max(width(title), ...lines.map(width))
  const row = (s) => `│ ${s}${' '.repeat(w - width(s))} │`
  return [`╭${'─'.repeat(w + 2)}╮`, row(title), `├${'─'.repeat(w + 2)}┤`, ...lines.map(row), `╰${'─'.repeat(w + 2)}╯`].join('\n')
}

function banner(taskId, ctx, worktree, opts, runDir) {
  const plugin = readJson(path.join(__dirname, '..', '.claude-plugin', 'plugin.json')) || {}
  const done = ctx.completedSteps || []
  return card(`${plugin.name || 'jira-integration'} v${plugin.version || '?'} · Auto 무인 실행`, [
    ['작업', `${taskId}${ctx.level ? ` (${ctx.level})` : ''}`],
    ['다음 단계', nextStage(ctx)],
    ['끝난 단계', done.length ? done.join(' → ') : '-'],
    ['브랜치', ctx.branch || '-'],
    ['worktree', worktree],
    ['실행 설정', `권한 ${opts.permissionMode}, 실행당 상한 $${opts.budget}`],
    ['실행 출력', runDir],
  ])
}

// 기다리는 것. waiting과, 기다리지 않고 끝낸 finished에 같은 모양으로 싣는다
function pending(step, worktree) {
  const open = step.signal === 'answers' ? openQuestions(worktree) : []
  return {
    signal: step.signal, artifacts: step.artifacts || [], retryAt: step.at ? new Date(step.at).toISOString() : null,
    questions: open.map((q) => ({ id: q.id, text: q.text, class: q.class || 'blocking', options: (q.options || []).map((o) => o.label), commentUrl: q.commentUrl || null })),
  }
}

async function main() {
  json = process.argv.includes('--json')   // 인자 오류도 이벤트로 알린다
  const fail = (code, error, message, more = {}) => {
    console.error(`❌ ${message}`)
    emit('finished', { outcome: 'error', exitCode: code, error, message, ...more })
    return code
  }
  let opts
  try { opts = parseArgs(process.argv.slice(2)) } catch (e) { return fail(2, 'invalid_arguments', e.message) }
  const { taskId } = opts
  taskKey = taskId
  const worktree = findWorktree(process.cwd(), taskId)
  if (!worktree) return fail(2, 'worktree_not_found', `${taskId}의 worktree를 찾지 못했습니다. 메인 레포나 그 작업의 worktree에서 실행하고, 없으면 \`/jira-task start ${taskId}\`부터 합니다.`)
  const ctx = readJson(path.join(worktree, '.jira-context.json')) || {}
  const logFile = path.join(ctx.repoRoot || worktree, 'docs', 'run-log', '_index.jsonl')
  const runDir = fs.mkdtempSync(path.join(os.tmpdir(), `jira-auto-${taskId}-`))
  const bin = process.env.CLAUDE_BIN || 'claude'
  const args = ['-p', `/jira-task auto ${taskId}`, '--permission-mode', opts.permissionMode, '--allowedTools', TOOLS,
    '--settings', SETTINGS, '--output-format', 'json', '--max-budget-usd', String(opts.budget)]
  say(banner(taskId, ctx, worktree, opts, runDir))
  emit('started', {
    pluginVersion: (readJson(path.join(__dirname, '..', '.claude-plugin', 'plugin.json')) || {}).version || null,
    level: ctx.level || null, nextStage: nextStage(ctx), completedSteps: ctx.completedSteps || [], branch: ctx.branch || null, worktree,
    permissionMode: opts.permissionMode, budgetUsd: opts.budget, outputDir: runDir,
  })

  let cost = 0, retries = 0, fails = 0, failSince = 0   // fails·failSince: 진행 없이 이어진 일시적 오류
  for (let n = 1; ; n++) {
    const t0 = Date.now()
    const outFile = path.join(runDir, `run-${n}.json`)
    say(`\n▶ 실행 ${n}`)
    emit('run_started', { run: n })
    const before = snapshot(worktree)
    const unwatch = watch(worktree, t0, n)
    const code = await runClaude(bin, args, worktree, outFile)
    unwatch()
    const out = readJson(outFile) || {}
    cost += Number(out.total_cost_usd) || 0
    const after = snapshot(worktree)
    const entry = lastEntry(logFile, taskId, t0) || apiFailure(out, after.steps)
    say(`  ${Math.round((Date.now() - t0) / 1000)}s, 비용 $${(Number(out.total_cost_usd) || 0).toFixed(2)} (누적 $${cost.toFixed(2)})`)
    const denied = (out.permission_denials || []).map((d) => d.tool_name || '?')
    if (denied.length) say(`  ⚠ 권한이 거부된 호출 ${denied.length}건: ${[...new Set(denied)].join(', ')} — 출력: ${outFile}`)
    const result = entry && {
      status: entry.status, stoppedAt: entry.stoppedAt || null, failedStage: entry.failedStage || null, reason: entry.reason || null,
      retryable: entry.retryable === true, prUrl: entry.prUrl || null, completedSteps: entry.completedSteps || [], metrics: entry.metrics || null,
    }
    emit('run_finished', {
      run: n, ...(result || { status: null }), durationSec: Math.round((Date.now() - t0) / 1000), costUsd: Number(out.total_cost_usd) || 0,
      totalCostUsd: cost, deniedTools: [...new Set(denied)], claudeExitCode: code, outputFile: outFile,
    })
    if (!entry) {
      const why = out.subtype === 'error_max_budget_usd' ? `실행 한 번의 비용 상한($${opts.budget})에 닿았습니다. 같은 명령으로 이어 가고, 상한은 --budget으로 바꿉니다`
        : String(out.result || out.subtype || '').slice(0, 500) || '출력이 없습니다. claude가 비정상 종료했을 수 있습니다'
      return fail(1, 'no_result', `실행 결과가 run-log에 남지 않았습니다 (claude exit ${code}).\n원인: ${why}\n출력: ${outFile}`, { totalCostUsd: cost })
    }
    say(describe(taskId, entry, worktree))
    if (after.head !== before.head || String(after.steps) !== String(before.steps)) retries = fails = 0
    const step = decide(entry, retries)
    if (step.retry) {
      if (!fails++) failSince = Date.now()
      if (!entry.free) retries++
      step.at = resetAt(entry.reason) || Date.now() + Math.min(opts.interval * 2 ** (fails - 1), Math.max(MAX_BACKOFF, opts.interval)) * 1000
    } else retries = fails = 0
    const finish = (outcome, exitCode, more = {}) => { emit('finished', { outcome, exitCode, ...result, totalCostUsd: cost, ...more }); return exitCode }
    if (step.action === 'done') return finish('done', 0, { manualChecks: entry.status === 'completed' ? manualChecks(taskId, worktree) : [] })
    if (step.action === 'stop') return finish('needs_human', step.code)
    const waiting = pending(step, worktree)
    if (opts.once) return finish('waiting', 0, waiting)

    const until = (step.retry ? failSince : Date.now()) + opts.waitHours * 3600000
    if (step.at > until) {
      say(`⏸ ${new Date(step.at).toLocaleString('ko-KR')} 이후에 다시 실행할 수 있어, 최대 대기 시간(${opts.waitHours}시간)을 넘으므로 끝냅니다. 그 뒤 같은 명령으로 이어 갑니다.`)
      return finish('waiting', 0, waiting)
    }
    emit('waiting', { status: entry.status, ...waiting, intervalSec: opts.interval, until: new Date(until).toISOString() })
    say(`… ${step.at ? `${new Date(step.at).toLocaleString('ko-KR')}에 다시 실행합니다` : `${{ answers: '답을', approval: '승인을', retry: '다시 실행할 때를' }[step.signal]} 기다립니다 (${opts.interval}초 간격)`}. Ctrl+C로 끝내도 같은 명령으로 이어 갑니다.`)
    for (;;) {
      await sleep(opts.interval)
      if (signaled(step, taskId, worktree)) { emit('resumed', { signal: step.signal }); break }
      if (Date.now() >= until) { say(`⏸ ${opts.waitHours}시간 동안 신호가 없어 끝냅니다. 같은 명령으로 이어 갑니다.`); return finish('waiting', 0, waiting) }
    }
  }
}

if (require.main === module) {
  main().then(quit, (e) => {
    console.error(`❌ ${e.stack || e}`)
    emit('finished', { outcome: 'error', exitCode: 1, error: 'internal_error', message: String(e.message || e) })
    quit(1)
  })
}

module.exports = { parseArgs, decide, apiFailure, resetAt, findWorktree, lastEntry, changes, changeEvents, touched, stageLines, stageEvents, verdict, card, nextStage, leftovers }
