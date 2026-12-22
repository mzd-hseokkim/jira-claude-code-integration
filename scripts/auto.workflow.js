export const meta = {
  name: 'jira-task-auto',
  description: 'Jira task를 다음 사람 게이트까지 자동 진행 (start→approach | test-write→impl→verify + fix loop)',
  phases: [
    { title: 'Start' },
    { title: 'Approach' },
    { title: 'Test-write' },
    { title: 'Impl' },
    { title: 'Verify' },
    { title: 'Fix' },
  ],
}

// 설계: tasks/sdlc-alignment-design.md §8 (구 설계: tasks/auto-workflow-design.md)
// launcher(skills/jira-task-auto/SKILL.md)가 등급을 확정하고 args를 조립해 호출한다. 반환 객체로 한국어 요약을 렌더링한다.
// 이 스크립트는 제어 흐름(순서·게이트·triage·fix loop)만 담당 — 판단 작업은 전부 agent()에 위임.
// 잠금·답 반영·질문 게시·run-log는 scripts/auto-run.py가 실행 앞뒤에서 한다. awaiting_decision·test_dispute와 검증 미통과로 끝난 결과(scope_shortfall·fix_exhausted·fix_unconverged), 통과했지만 남은 경고(context verifyResult.warnings)도 거기서 질문이 된다.
// 멈추는 곳: L2·L3 승인 대기(approach 뒤, 또는 승인 확인 실패) / 답변 대기(단계가 사람 확인이 필요한 질문을 남김) / 리뷰 요청 준비됨(verify 통과). draft 해제와 머지는 사람.
// 단계마다 새 sub-agent라 test-write / impl / verify는 서로 다른 컨텍스트다 (TA-COM-AGT-001, SD-COM-VER-003).

const {
  taskId,
  worktreePath,
  completedSteps = [],
  level: initialLevel = null,   // launcher가 확정한 등급 (context level)
  ctxFiles = [],
  scriptsDir = null,            // 플러그인 scripts/ 절대 경로 — launcher가 lookup을 1회 끝내고 넘긴다
  harness = 'claude-code',      // 'codex'면 scripts/auto-codex.js가 agent()를 codex exec로 대신한다
  fixItems = [],                // 검증 뒤 작업 담당자가 고치라고 한 항목 — launcher가 직접 고치지 않고 fix 단계로 넘긴다
  fixAttempts: priorFixAttempts = 0,   // 끊긴 실행까지 합쳐 검증 미통과로 고친 횟수
  stopAfter = null,             // 'approach'면 구현으로 넘어가지 않고 멈춘다 (loop plan — build가 base를 맞춘 뒤 잇는다)
  testDisputes = [],            // 사람이 "테스트를 고친다"고 답한 이견 — 다시 도는 test-write에 그대로 넘긴다
} = args

const codex = harness === 'codex'
const worktreeCtx = ctxFiles[0] || `${worktreePath}/.jira-context.json`
const done = new Set(completedSteps)
if (fixItems.length) done.delete('verify')   // 고치면 직전 검증은 무효 — fix 단계가 context에서도 지운다
let level = initialLevel

// ---------- 스키마 ----------

const STAGE_SCHEMA = {
  type: 'object',
  required: ['step', 'result', 'cwdVerified', 'completedStepsAfter'],
  properties: {
    step: { type: 'string' },
    // awaiting_answers: 사람 확인이 필요한 질문을 context questions에 기록하고 멈춤 (실패가 아니다)
    result: { type: 'string', enum: ['success', 'failed', 'awaiting_answers'] },
    cwdVerified: { type: 'boolean' },
    completedStepsAfter: { type: 'array', items: { type: 'string' } },
    level: { type: ['string', 'null'], enum: ['L1', 'L2', 'L3', null] },
    prUrl: { type: ['string', 'null'] },
    failureReason: { type: ['string', 'null'] },
    retryable: { type: ['boolean', 'null'], description: 'result=failed일 때만. 네트워크 오류, 사용량 한도, 서버 일시 오류처럼 아무것도 고치지 않고 나중에 다시 실행하면 될 실패면 true' },
    // 약속 장부의 바꾸기(skills/_shared/ledger.md): "<D-NN> 무엇을 → 무엇으로, 이유" 한 줄. 없으면 null
    decisionNeeded: { type: ['string', 'null'] },
  },
}

const IMPL_SCHEMA = {
  type: 'object',
  required: STAGE_SCHEMA.required,
  properties: {
    ...STAGE_SCHEMA.properties,
    testDispute: { type: ['string', 'null'] },      // 테스트 자체가 틀렸다는 판단이면 사유 (테스트는 고치지 않는다)
  },
}

const APPROACH_SCHEMA = {
  type: 'object',
  required: [...STAGE_SCHEMA.required, 'awaitingArtifact', 'awaitingKind'],
  properties: {
    ...STAGE_SCHEMA.properties,
    awaitingArtifact: { type: ['string', 'null'], enum: ['intent', 'spec', 'plan', 'spec·plan', null] },
    // approval: 승인 요청함 / answers: 미결 질문에 답을 기다림 (승인 요청 전)
    awaitingKind: { type: 'string', enum: ['approval', 'answers', 'none'] },
  },
}

const TEST_WRITE_SCHEMA = {
  type: 'object',
  required: [...STAGE_SCHEMA.required, 'gateStatus'],
  properties: {
    ...STAGE_SCHEMA.properties,
    // sdlc-gate.py check 결과: L1은 'not_required', 재실행(planApproval 있음)은 'approved'
    gateStatus: { type: 'string', enum: ['approved', 'not_approved', 'error', 'not_required'] },
    gateDetail: { type: ['string', 'null'] },   // not_approved/error면 스크립트 출력의 사유·승인자·howto 요약
  },
}

const DISPUTE_SCHEMA = {
  type: 'object',
  required: [...TEST_WRITE_SCHEMA.required, 'disputeRuling'],
  properties: {
    ...TEST_WRITE_SCHEMA.properties,
    disputeRuling: { type: 'string', enum: ['fixed', 'upheld'] },   // 테스트를 고쳤다 / 테스트가 명세대로다
    disputeCommit: { type: ['string', 'null'] },                    // fixed면 테스트를 고친 커밋
    disputeReason: { type: ['string', 'null'] },                    // upheld면 근거 (spec의 AC 번호)
  },
}

const VERIFY_SCHEMA = {
  type: 'object',
  required: [...STAGE_SCHEMA.required, 'metrics', 'unmet'],
  properties: {
    ...STAGE_SCHEMA.properties,
    metrics: {
      type: 'object',
      required: ['acTotal', 'acMet', 'acUnmet', 'acUnverified', 'checksPassed', 'criticalCount', 'warningCount', 'infoCount', 'issueResolved'],
      properties: {
        acTotal: { type: 'integer' },
        acMet: { type: 'integer' },
        acUnmet: { type: 'integer' },
        acUnverified: { type: 'integer' },
        checksPassed: { type: ['boolean', 'null'] },
        criticalCount: { type: 'integer' },
        warningCount: { type: 'integer' },
        infoCount: { type: 'integer' },
        // 수용 조건과 별개로 이슈 재현 절차가 해결됐는지 (agents/jira-reviewer.md 2.6)
        issueResolved: { type: 'string', enum: ['resolved', 'unresolved', 'unverified', 'n/a'] },
      },
    },
    // fix agent 입력 — 미충족 AC·Critical·실패 검사를 한 줄씩 (본문 전체 금지)
    unmet: { type: 'array', items: { type: 'string' } },
    // unmet 중 plan·spec이 적어 둔 테스트가 없어서 미충족인 항목 — 테스트 작성 세션이 더한다
    missingTests: { type: 'array', items: { type: 'string' } },
  },
}

const FIX_SCHEMA = {
  type: 'object',
  required: [...STAGE_SCHEMA.required, 'converged', 'innerLoopIterations'],
  properties: {
    ...STAGE_SCHEMA.properties,
    filesEdited: { type: 'array', items: { type: 'string' } },
    converged: { type: 'boolean' },                 // inner sensor loop이 green으로 끝났는가
    innerLoopIterations: { type: 'integer' },
    sensorSummary: { type: ['string', 'null'] },    // 미수렴 시 마지막 센서 출력 요약
    checksExit: { type: ['integer', 'null'] },      // 마지막 verify-checks.py exit code, 돌리지 않았으면 null
    testDispute: { type: ['string', 'null'] },      // 테스트 자체가 틀렸다는 판단이면 사유 (테스트는 고치지 않는다)
  },
}

// ---------- 공통 프롬프트 조각 ----------

const scriptPath = (name) => (scriptsDir ? `${scriptsDir}/${name}` : name)

const guardHeader = [
  `먼저 pwd로 현재 디렉터리를 확인하라. "${worktreePath}"가 아니면 어떤 작업도 수행하지 말고`,
  `cwdVerified=false, result=failed, failureReason="cwd mismatch"로 즉시 반환하라. 일치하면 cwdVerified=true.`,
  ``,
  `호출 비용 규칙 (도구 호출 1회 ≈ 10초 — 의식 호출을 줄여라):`,
  codex
    ? `- 즉석 스크립트 작성 금지. 스킬의 명령을 그대로 실행한다.`
    : `- 셸 명령은 Bash 도구만 쓴다. PowerShell 도구·즉석 스크립트 작성 금지.`,
  scriptsDir
    ? `- 플러그인 스크립트는 전부 "${scriptsDir}/" 아래에 있다 (jira-cli.py, jira-context-update.py, sdlc-gate.py, verify-checks.py, test-failure-check.py, append-review-log-wrapper.sh, detect-lint.sh). Skill 본문의 script-lookup.md Read·lookup 블록·ls 확인을 전부 생략하고 이 절대 경로를 바로 쓴다.`
    : `- 플러그인 스크립트는 Skill 본문의 script-lookup 규약으로 1회만 해석한다.`,
  `- 이 worktree의 .jira-context.json은 "${worktreeCtx}"다 — 경로를 찾기 위한 ls/find 금지.`,
  `- Jira 호출은 전부 \`python3 "${scriptPath('jira-cli.py')}" ...\`로 한다 (규약: skills/_shared/jira-cli.md). mcp__atlassian__* 도구와 그것을 위한 ToolSearch는 사용하지 마라.`,
  `- 사용자에게 직접 물을 수 없다. Skill이 사용자 확인을 요구하는 지점(멈추고 묻는다)에 오면 추정으로 진행하지 말고 질문을 기록한 뒤 result=awaiting_answers로 반환하라 — launcher가 묻고, 재실행하면 이 단계부터 다시 돈다. 하던 작업은 되돌리지 않는다.`,
  `  python3 "${scriptPath('jira-context-update.py')}" ${taskId} - - "${worktreeCtx}" --questions '[{"artifact":"<이 단계 이름>","class":"<blocking|defaultable>","classReason":"<한 줄>","text":"<질문>","options":[{"label":"<선택지>","effect":"<고르면 달라지는 것>"}]}]'`,
  `  선택지 2~4개, 권하는 것을 맨 앞에. 분류 기준은 skills/_shared/question-class.md. 실행 환경 문제(도구 실패·권한·네트워크)는 질문이 아니라 result=failed다.`,
  `  고르면 plan에 적힌 선택이 바뀌는 선택지는 effect 맨 앞에 "plan 변경:"을 붙인다. 답한 사람이 그 사실을 알고 고르게 하기 위해서다.`,
  `- approach Step 2.5의 질문은 Skill이 정한 경로를 따른다 — 질문을 줄이거나 건너뛰지 말고 기록한 뒤 "답변 대기"로 끝낸다.`,
  `- plan이나 약속 장부에 적힌 선택을 바꿔야 하면(skills/_shared/ledger.md "바꾸기") 바꾸지 말고 장부에 status=changed로 기록한 뒤, result=failed, decisionNeeded에 "<D-NN> 무엇을 → 무엇으로, 이유"를 한 줄로 적어 반환하라. 적히지 않은 부분을 정하는 채우기는 진행한다. 질문을 기록하고 awaiting_answers로 끝낼 때는 decisionNeeded를 null로 둔다.`,
  `  질문의 답이 plan과 다른데 그 선택지에 "plan 변경:" 표시가 없었으면 같은 방법으로 decisionNeeded를 반환한다.`,
].join('\n')

const returnFooter = [
  codex
    ? `완료 후 최종 응답으로 출력 스키마에 맞는 JSON 객체 하나만 쓴다:`
    : `완료 후 StructuredOutput으로만 결과를 반환하라:`,
  `- completedStepsAfter에는 jira-context-update.py 실행 출력의 \`completedSteps=[...]\` 값을 그대로 옮겨 적는다 (파일 재-Read 금지, 기억에 의존 금지). 이번에 context를 갱신하지 않았으면 Skill 시작 시 읽은 값.`,
  `- 산출물 본문(spec·plan 내용, 코드 diff, 테스트 로그)을 반환하지 마라 — 부모 컨텍스트 오염 방지.`,
].join('\n')

const skillCall = (step) =>
  codex
    ? `\`$jira-task-${step}\` 스킬(jira-integration:jira-task-${step})의 SKILL.md를 읽고 인자 "${taskId}"로 수행한다`
    : `\`jira-integration:jira-task-${step}\` Skill을 호출한다 (인자: "${taskId}")`

function skillStagePrompt(step, extra = '') {
  return [
    guardHeader,
    ``,
    `Jira task ${taskId}의 ${step} 단계를 수행하라.`,
    ``,
    `1. ${skillCall(step)}.`,
    `2. Skill이 정의한 모든 단계를 그대로 수행한다.`,
    extra,
    ``,
    returnFooter,
  ].join('\n')
}

// ---------- 공통 실행기 ----------

async function runStage(step, model, prompt, phase, schema = STAGE_SCHEMA) {
  let r
  try {
    r = await agent(prompt, {
      label: `${step}:${taskId}`,
      phase,
      model,
      agentType: 'general-purpose',
      schema,
    })
  } catch (e) {
    return { ok: false, retryable: true, reason: `sub-agent 실행 오류: ${(e && e.message) || e}` }
  }
  if (!r) return { ok: false, retryable: true, reason: 'sub-agent가 결과 없이 종료됨 (skip 또는 터미널 에러)' }
  if (!r.cwdVerified) return { ok: false, reason: `sub-agent cwd가 worktree(${worktreePath})가 아님 — repoRoot 오염 가드` }
  if (r.level) level = r.level
  // 질문을 남기고 멈춘 단계가 decisionNeeded에 그 질문을 다시 적어도 질문을 하나 더 만들지 않는다
  if (r.result === 'awaiting_answers') return { ok: false, awaitingAnswers: true, reason: '사람 확인 필요', r }
  if (r.decisionNeeded) return { ok: false, decision: r.decisionNeeded, reason: r.failureReason || '사람 결정 필요', r }
  if (r.result !== 'success') return { ok: false, retryable: r.retryable === true, reason: r.failureReason || '사유 미보고', r }
  return { ok: true, r }
}

let prUrl = null
const base = () => ({ completedSteps: [...done], level, prUrl })

function abort(stage, reason, retryable = false) {
  return { status: 'aborted', failedStage: stage, reason, retryable: !!retryable, ...base() }
}

// 바꾸기가 생겨 사람 결정을 기다린다 — 실패가 아니라 사람 게이트 (tasks/commitment-ledger-design.md §5)
function awaitDecision(stage, decision) {
  return { status: 'awaiting_decision', stage, decision, ...base() }
}

// 단계가 사람 확인이 필요한 질문을 남겼다 — 답이 오면 이 단계부터 다시 돈다 (completedSteps에 없으므로)
function awaitAnswers(stage) {
  return { status: 'awaiting_answers', stage, awaitingKind: 'answers', ...base() }
}

function requireStep(g, step) {
  return g.r.completedStepsAfter.includes(step) ? null : `completedSteps에 ${step} 미기록 — context-update 실패 의심`
}

// ---------- 1. start ----------

if (!done.has('start')) {
  const g = await runStage(
    'start',
    'haiku',
    skillStagePrompt('start', [
      `   ⛔ context 갱신은 반드시 jira-context-update.py 호출로 한다 — .jira-context.json을 Edit으로 직접 패치하지 마라.`,
      `   ⛔ 등급은 launcher가 이미 확정했다(이슈 라벨 sdlc-L*). 라벨이 없으면 판정·질문하지 말고 result=failed, failureReason="등급 미확정"으로 반환하라.`,
      `3. 확정 등급을 level 필드에 "L1"|"L2"|"L3"로 반환하라.`,
    ].join('\n')),
    'Start'
  )
  if (g.awaitingAnswers) return awaitAnswers('start')
  if (!g.ok) return abort('start', g.reason, g.retryable)
  const miss = requireStep(g, 'start')
  if (miss) return abort('start', miss)
  done.add('start')
  log(`start 완료 — ${level}`)
}

if (!level) return { status: 'level_unconfirmed', stage: 'start', ...base() }

// ---------- 2. approach (L2·L3) — 승인이나 답을 기다려야 하면 멈춘다. 본인 승인이면 이어간다 (L3는 intent → spec → plan) ----------

for (let i = 0; level !== 'L1' && !done.has('approach'); i++) {
  if (i >= 3) return abort('approach', 'approach를 3회 실행했지만 plan까지 가지 못함')
  const g = await runStage(
    'approach',
    'opus',
    skillStagePrompt('approach', [
      `3. 이번 실행이 승인을 요청한 산출물을 awaitingArtifact로 반환하라 (L2 "spec·plan", L3 "intent"|"spec"|"plan"). L3에서 직전 산출물이 아직 승인되지 않아 아무것도 쓰지 않았으면 그 산출물 이름.`,
      `   승인을 요청했으면 awaitingKind="approval", 본인 승인이라 기다릴 것이 없으면(Skill Step 5의 sdlc-gate check가 mode=self) "none", Skill Step 2.5에서 답을 받지 못해 "답변 대기"로 끝냈으면 "answers" (질문은 묻지 말고 --questions로 기록만 한다 — 실패가 아니다).`,
      `4. draft PR URL을 prUrl로 반환하라.`,
    ].join('\n')),
    'Approach',
    APPROACH_SCHEMA
  )
  if (g.r) prUrl = g.r.prUrl || prUrl
  if (g.decision) return awaitDecision('approach', g.decision)
  if (g.awaitingAnswers || (g.ok && g.r.awaitingKind === 'answers')) return { ...awaitAnswers('approach'), artifact: g.r.awaitingArtifact }
  if (!g.ok) return abort('approach', g.reason, g.retryable)
  if (g.r.completedStepsAfter.includes('approach')) done.add('approach')
  if (g.r.awaitingKind !== 'none') {
    log(`approach — ${g.r.awaitingArtifact} 승인 대기`)
    return { status: 'awaiting_approval', stage: 'approach', artifact: g.r.awaitingArtifact, awaitingKind: g.r.awaitingKind, ...base() }
  }
  log(`approach — ${g.r.awaitingArtifact} 본인 승인, 이어서 진행`)
}

if (stopAfter === 'approach') return { status: 'plan_ready', stage: 'approach', ...base() }

// ---------- 3. test-write — L2·L3는 여기서 sdlc-gate로 plan 승인을 확인한다 ----------

// 테스트가 틀리면 구현 세션이 고칠 수 없어 이견·질문으로 번진다 — L2·L3는 verify처럼 opus로 쓴다
const testModel = () => (level === 'L1' ? 'sonnet' : 'opus')

if (!done.has('test-write')) {
  const g = await runStage(
    'test-write',
    testModel(),
    skillStagePrompt('test-write', [
      `3. Skill Step 0의 sdlc-gate.py 결과를 gateStatus로 반환하라: exit 0 → "approved", exit 1 → "not_approved", exit 2 → "error", L1 → "not_required", context에 planApproval이 이미 있어 확인을 건너뛰었으면 "approved".`,
      `   not_approved·error면 운영 코드도 테스트도 쓰지 말고 result=failed로 반환하고, 스크립트 출력의 사유·승인자·howto를 gateDetail에 2줄 이내로 적어라.`,
      ...(testDisputes.length ? [
        `4. 이번 실행은 테스트 이견으로 다시 온 것이다. 아래에 적힌 테스트를 spec·plan에 맞게 고치거나 지워 커밋하라. 커밋이 없으면 test-write가 기록되지 않는다.`,
        ...testDisputes.map((d) => `   - ${d}`),
      ] : []),
    ].join('\n')),
    'Test-write',
    TEST_WRITE_SCHEMA
  )
  if (g.decision) return awaitDecision('test-write', g.decision)
  if (g.awaitingAnswers) return awaitAnswers('test-write')
  if (g.r && g.r.gateStatus === 'not_approved') {
    return { status: 'awaiting_approval', stage: 'test-write', artifact: level === 'L2' ? 'spec·plan' : 'plan', awaitingKind: 'approval', gateDetail: g.r.gateDetail || null, ...base() }
  }
  if (g.r && g.r.gateStatus === 'error') return abort('test-write', `승인 확인 오류: ${g.r.gateDetail || g.reason || '사유 미보고'}`, g.retryable)
  if (!g.ok) return abort('test-write', g.reason, g.retryable)
  if (level !== 'L1' && g.r.gateStatus !== 'approved') return abort('test-write', `${level}인데 승인 확인 결과가 approved가 아님 (${g.r.gateStatus})`)
  const miss = requireStep(g, 'test-write')
  if (miss) return abort('test-write', miss)
  done.add('test-write')
  log('test-write 완료')
}

// ---------- 4. impl — test-write와 다른 컨텍스트 ----------

// 테스트 이견은 먼저 테스트 작성 세션이 명세로 판정한다. 테스트를 고친 뒤 올라온 이견은 다시 판정하고,
// 테스트가 맞다는 판정 뒤에도 올라오거나 판정이 MAX_RULINGS회를 채우면 사람에게 묻는다.
const MAX_RULINGS = 3
// 구현·수정 세션은 테스트 파일을 못 쓴다 — 테스트 이견과 빠진 테스트는 테스트 작성 세션에 넘긴다
async function testSession(lines) {
  const role = `   테스트 파일을 쓰기 전에 역할을 표시한다(Skill Step 0의 3): \`python3 "${scriptPath('jira-context-update.py')}" ${taskId} - - "${worktreeCtx}" --patch '{"activeRole":"test-writer"}'\`. 끝낼 때 activeRole을 null로 지운다.`
  const t = await runStage('test-write', testModel(), skillStagePrompt('test-write', [...lines, role].join('\n')), 'Test-write', DISPUTE_SCHEMA)
  if (t.decision) return { stop: awaitDecision('test-write', t.decision) }
  if (t.awaitingAnswers) return { stop: awaitAnswers('test-write') }
  if (!t.ok) return { stop: abort('test-write', t.reason, t.retryable) }
  if (t.r.disputeRuling === 'fixed' && !t.r.disputeCommit) return { stop: abort('test-write', '테스트를 고쳤다고 보고했지만 커밋이 없다') }
  return { fixed: t.r.disputeRuling === 'fixed', r: t.r }
}
const disputeLines = (dispute) => [
  `3. 이번 실행은 구현 세션이 올린 테스트 이견을 판정하러 온 것이다. 새 테스트를 더 쓰지 말고 아래 이견만 다룬다. gateStatus는 승인을 이미 확인했으므로 "approved"(L1은 "not_required")로 반환하라.`,
  `   이견: ${dispute}`,
  `4. spec·plan을 기준으로 판정하라. 테스트가 명세와 어긋나거나 plan이 없애거나 바꾸는 것에 기대면 그 테스트를 고치거나 지워 커밋·push하고 disputeRuling="fixed", disputeCommit에 그 커밋 SHA를 반환하라.`,
  `   고칠 때는 같은 원인으로 깨질 다른 테스트(plan이 없애거나 바꾸는 표·열·필드·API를 쓰는 테스트와 픽스처)를 저장소 전체에서 찾아 함께 고친다.`,
  `   spec·plan이 요구하는 테스트가 빠졌다는 이견이면 그 테스트를 더해 커밋·push하고 "fixed"로 반환하라(구현이 이미 있어 통과하면 Skill Step 3에서 --guards-only).`,
  `   테스트가 명세대로면 고치지 말고 disputeRuling="upheld", disputeReason에 근거(spec의 AC 번호)를 한 줄로 적어라. 구현 코드는 건드리지 않는다.`,
]
const rulingText = (t) => (t.fixed
  ? `테스트 작성 세션이 테스트를 고쳤다 (${t.r.disputeCommit})`
  : `테스트 작성 세션은 테스트가 맞다고 봤다 — ${t.r.disputeReason || '근거 미보고'}`)
let rulings = 0
let upheld = false
let ruling = testDisputes.length ? '작업 담당자가 테스트를 고치기로 정했고 test-write가 다시 돌았다' : null
while (!done.has('impl')) {
  const g = await runStage(
    'impl',
    'sonnet',
    skillStagePrompt('impl', [
      `3. draft PR URL을 prUrl로 반환하라.`,
      `4. 테스트가 틀렸다고 판단하면 질문으로 기록하지 말고 어느 테스트가 왜 틀렸는지 testDispute에 적고, activeRole을 null로 지운 뒤 result=failed로 반환하라. 하던 구현은 되돌리지 않는다.`,
      ...(ruling ? [`5. 앞서 올라온 테스트 이견의 판정: ${ruling}. 같은 이견을 다시 올리지 말고 이어서 구현하라. 그래도 구현할 수 없을 때만 판정과 어긋나는 이유를 testDispute에 적는다.`] : []),
    ].join('\n')),
    'Impl',
    IMPL_SCHEMA
  )
  if (g.decision) return awaitDecision('impl', g.decision)
  if (g.awaitingAnswers) return awaitAnswers('impl')
  if (g.r && g.r.testDispute) {
    if (upheld || rulings >= MAX_RULINGS) return { status: 'test_dispute', stage: 'impl', testDispute: `${g.r.testDispute}\n앞선 판정: ${ruling}`, ...base() }
    const t = await testSession(disputeLines(g.r.testDispute))
    if (t.stop) return t.stop
    rulings += 1
    upheld = !t.fixed
    ruling = rulingText(t)
    log(`테스트 이견 — ${ruling}`)
    continue
  }
  if (!g.ok) return abort('impl', g.reason, g.retryable)
  const miss = requireStep(g, 'impl')
  if (miss) return abort('impl', miss)
  prUrl = g.r.prUrl || prUrl
  done.add('impl')
  log('impl 완료')
}

// ---------- 5. verify + triage + fix loop ----------

// 통과 여부는 검증 sub-agent의 "기록했다"가 아니라 수치로 정한다 (기준: agents/jira-reviewer.md 결과 어휘).
// checksPassed null은 검사 명령이 없는 프로젝트. 집계에서 빠진 수용 조건(합이 acTotal보다 작음)은 통과로 보지 않는다.
function metricsPass(m) {
  return m.acUnmet === 0 && m.acMet + m.acUnverified >= m.acTotal && m.checksPassed !== false
    && m.criticalCount === 0 && m.issueResolved !== 'unresolved'
}

function verifyPrompt(delta, recheck = false, testRuling = null) {
  return [
    guardHeader,
    ``,
    `[verify-self-mode]${delta ? ' [verify-delta-mode]' : ''}`,
    ``,
    delta
      ? `이번 검증은 fix loop 재검증이다. Skill Step 1.5대로 빠른 검사를 돌리고 전체 검사를 띄운 뒤, [verify-delta-mode] 규칙(verifier-mode.md)에 따라 직전 미충족·미확인 AC, Critical, fixSelfCheck.files의 diff를 먼저 재검증한다. 남은 것이 있으면 전체 검사를 그만두고(--cancel) 끝내고, 없을 때만 전체 검사 결과를 받는다(--wait).`
      : ``,
    recheck
      ? `직전 검증은 판정 수치와 context의 verify 기록이 어긋났다. 먼저 \`python3 "${scriptPath('jira-context-update.py')}" ${taskId} - - ${ctxFiles.map((f) => `"${f}"`).join(' ') || `"${worktreeCtx}"`} --remove-step verify\`로 기록을 지우고 처음부터 검증한다. verify 기록이 거부되면 그 이유를 unmet에 한 줄씩 넣고 통과로 보고하지 않는다.`
      : ``,
    `Jira task ${taskId}의 verify 단계를 수행하라. ${skillCall('verify')}.`,
    `본 wrapper는 구현과 분리된 새 컨텍스트이고 추가 Agent 권한이 없다 — [verify-self-mode]에 따라 Skill Step 2를 직접 수행한다. 코드를 고치지 않는다.`,
    `Skill Step 1.5의 빠른 검사가 실패하면 Step 2를 건너뛰고 그 결과로 Step 3부터 진행한다. 전체 검사는 띄워 두고 Step 2를 한 뒤 결과를 받는다 — 코드 문제로 실패하면 Step 2의 판정에 검사 실패를 더해 Step 3부터 진행한다. 실행 환경 문제나 검사 시간 초과(exit 3)면 result=failed로 반환한다. 검증을 끝냈는데 미통과면 result=success로 두고 metrics와 unmet에 담는다 — result=failed는 검증을 끝내지 못했을 때만 쓴다.`,
    ``,
    `verify-metrics 블록 값을 metrics로 반환하라.`,
    `unmet에는 미충족 AC, Critical finding, 실패한 검사를 한 줄씩 넣어라 (예: "AC-02 PAID 주문 취소가 관리자 외에도 허용됨 — src/order/cancel.ts:42"). 통과면 빈 배열.`,
    `missingTests에는 unmet 가운데 plan·spec이 적어 둔 테스트가 없어서 미충족인 항목(category: missing-test)만 같은 글로 넣어라. 없으면 빈 배열.`,
    `"${worktreeCtx}"의 questions에 artifact가 "verify-warnings"이고 answer가 있는 항목은 작업 담당자가 경고를 어떻게 할지 정한 것이다. 그대로 두기로 한 경고는 다시 Warning으로 올리지 말고 Info에 "그대로 두기로 함"으로 적는다. 고치기로 한 경고가 남아 있으면 Warning으로 올린다.`,
    testRuling ? `앞선 판정: ${testRuling}. 그 테스트가 실제로 있고 통과하는지 확인해 판정한다.` : ``,
    `prUrl에 PR URL을 넣어라.`,
    `Skill Step 4(review-log 기록)를 빠뜨리지 마라 — 실패해도 계속하지만 생략하지는 않는다.`,
    `Skill Step 5의 PR 본문 "검증" 절 갱신도 빠뜨리지 마라 — 재검증이면 직전 결과를 이번 결과로 바꾼다.`,
    ``,
    returnFooter,
  ].join('\n')
}

// 설계: tasks/sensor-loop-design.md — 루프 안쪽엔 초 단위 computational sensor, 바깥엔 분 단위 판정(verify).
function fixPrompt(unmet, checksFailed, attempt, testRuling) {
  return [
    guardHeader,
    ``,
    `Jira task ${taskId}의 검증 미통과 항목을 고쳐라. 이 세션의 역할은 implementer다 — 테스트 파일은 고칠 수 없다(hook이 막는다).`,
    ``,
    `## A. 시작`,
    `  python3 "${scriptPath('jira-context-update.py')}" ${taskId} - - "${worktreeCtx}" --patch '{"activeRole":"implementer","fixAttempts":${attempt}}'`,
    `  python3 "${scriptPath('jira-context-update.py')}" ${taskId} - - ${ctxFiles.map((f) => `"${f}"`).join(' ') || `"${worktreeCtx}"`} --remove-step verify   # 직전 검증 기록이 있으면 지운다 (남아 있으면 커밋 hook이 막는다)`,
    `수정 대상 (검증 세션이 보고했거나 작업 담당자가 고치라고 한 것 — 이것만 고친다):`,
    ...unmet.map((u) => `- ${u}`),
    `"${worktreeCtx}"의 questions에 artifact가 "verify-fix"·"test-dispute"·"decision"이고 answer가 있는 항목은 사람이 정한 답이다 — 그대로 따른다.`,
    `항목이 spec의 수용 조건이나 "범위 밖"과 어긋나는 요청이면 고치지 말고 decisionNeeded에 "무엇을 → 무엇으로, 이유"를 적어 result=failed로 반환하라.`,
    `항목이 "커밋하지 않은 파일"이면 이 작업에 필요한 파일은 C에서 커밋하고, 실행 중 생긴 산출물이면 지운다. 어느 쪽인지 모르면 지우지 말고 질문으로 남긴다.`,
    `테스트 자체가 틀렸거나 테스트를 더해야 고칠 수 있으면 고치지 말고 testDispute에 어느 테스트가 왜 그런지 적고 result=failed로 반환하라.`,
    testRuling ? `앞선 판정: ${testRuling}. 테스트가 없다는 항목은 그 테스트가 통과하면 끝난 것이다 — 실패하면 구현을 고쳐 통과시킨다. 같은 이견을 다시 올리지 말고, 그래도 고칠 수 없을 때만 판정과 어긋나는 이유를 testDispute에 적는다.` : ``,
    `프로젝트 표준을 따른다 — 루트와 수정 파일 폴더의 AGENTS.md(또는 CLAUDE.md)가 정한 설계·코딩 규칙. 기존 코드가 표준과 다르면 그 방식을 옮기지 않는다.`,
    `억제 주석·분석 제외 설정 추가 금지(프로젝트 AGENTS.md가 허용한 형식이면 그대로 쓰고 PR 본문에 적는다). 특정 테스트 값만 통과시키는 분기 금지.`,
    ``,
    `## B. Inner sensor loop (최대 5회)`,
    `회차마다: 수정(Edit) → 아래 센서 실행 → 실패 출력을 다음 수정의 입력으로 → 전부 green이면 종료.`,
    `- lint: 수정 파일과 가장 가까운 AGENTS.md가 정한 lint 명령. 없으면 패키지 루트(가장 가까운 package.json 등이 있는 폴더)에서 \`bash ${scriptPath('detect-lint.sh')} <패키지 루트>\` 출력의 도구만 그 폴더에서 (NONE이면 skipped), 변경 파일 전체를 배치 1회.`,
    `- typecheck: 프로젝트가 선언한 것만. 없으면 skipped.`,
    `- 빠른 검사: \`python3 "${scriptPath('verify-checks.py')}" "${worktreePath}" --quick\` — exit 1이면 outputTail의 포맷·lint 지적을 고친다(재검증이 같은 명령으로 먼저 본다). exit 2면 skipped.`,
    `- 이 작업의 테스트(context testWrite.tests)와 관련 테스트만 — 전체 스위트는 재검증이 돈다.`,
    checksFailed
      ? `- 검사 명령: 직전 검증이 검사 명령 실패로 끝났다. 위 센서가 green이면 마지막에 \`python3 "${scriptPath('verify-checks.py')}" "${worktreePath}"\`를 실행한다(Bash timeout 600000). exit 0이어야 green이다 — exit 1이면 출력의 outputTail로 회차를 이어간다. 재검증은 같은 명령으로 판정하고, 같은 작업 트리로 통과한 결과는 다시 돌리지 않는다. exit 3(시간 초과)이면 회차를 잇지 말고 converged=false, sensorSummary에 "검사 시간 초과"를 넣어 반환한다. 마지막 exit code를 checksExit에 넣는다.`
      : `- checksExit는 null로 반환한다(검사 명령은 재검증이 돈다).`,
    `5회 안에 green이 안 되면 멈추고 converged=false, 마지막 센서 출력을 sensorSummary(3줄 이내)로 반환하라.`,
    ``,
    `## C. 커밋과 기록 (수렴했을 때)`,
    `바꾼 파일만 add → \`git commit -m "fix(${taskId}): 검증 지적 수정"\` → \`git push\`. 계획과 달라졌으면 plan.md 결정 기록도 같은 커밋에. 바꾼 파일이 없으면 커밋하지 않는다.`,
    `  python3 "${scriptPath('jira-context-update.py')}" ${taskId} "-" "-" "${worktreeCtx}" --patch '{"activeRole":null,"pendingFix":null,"fixSelfCheck":{"iterations":<N>,"files":[<수정 파일>],"lint":{"tool":..,"files":..,"errors":..,"warnings":..},"typecheck":"pass|fail|skipped","relatedTests":"pass|fail|skipped"}}'`,
    `미수렴·testDispute로 끝나도 activeRole은 null로 지운다.`,
    ``,
    returnFooter,
    `- filesEdited에는 수정한 파일 상대경로 목록, innerLoopIterations에는 B의 회차 수를 넣어라.`,
  ].join('\n')
}

let fixAttempts = priorFixAttempts
let fixedNow = false                 // 이번 실행에서 고쳤는가 — 직전 검증과 이어지는 재검증만 범위를 줄인다
let innerLoopIterations = 0
let lastMetrics = null
let fixList = fixItems
let fixFirst = fixItems.length > 0   // 검증 뒤 수정 요청이면 fix부터 하고 재검증한다
let recheck = false                  // 수치와 기록이 어긋나 한 번 더 검증하는 중인가
let testSessions = 0                 // 검증 구간에서 테스트 작성 세션을 부른 횟수
let testRuling = null                // 그 세션의 판정 — 수정과 재검증에 넘긴다
let testUpheld = false

while (!done.has('verify')) {
  let m = lastMetrics
  if (!fixFirst) {
    const verifyModel = level === 'L1' ? 'sonnet' : 'opus'
    const g = await runStage('verify', verifyModel, verifyPrompt(fixedNow && !recheck, recheck, testRuling), 'Verify', VERIFY_SCHEMA)
    if (g.decision) return awaitDecision('verify', g.decision)
    if (g.awaitingAnswers) return awaitAnswers('verify')
    // 검증을 끝내고 미통과를 failed로 보고해도 판정이다 — 중단하지 않고 수정으로 넘긴다
    const verdict = g.r && g.r.result === 'failed' && g.r.retryable !== true && g.r.metrics && !metricsPass(g.r.metrics) && (g.r.unmet || []).length > 0
    if (!g.ok && !verdict) return abort('verify', g.reason, g.retryable)
    prUrl = g.r.prUrl || prUrl

    m = g.r.metrics
    lastMetrics = m
    fixList = g.r.unmet || []
    const passed = metricsPass(m)
    const recorded = g.r.completedStepsAfter.includes('verify')
    if (passed !== recorded) {
      const detail = `판정 모순: 수치는 ${passed ? '통과' : '미통과'}인데 verify 기록은 ${recorded ? '있음' : '없음'}`
      if (recheck) return abort('verify', [detail, ...fixList.slice(0, 3)].join(' / '))
      recheck = true
      log(`${detail} — 다시 검증`)
      continue
    }
    recheck = false
    if (passed) {
      done.add('verify')
      log('verify 통과 — 리뷰 요청 준비됨')
      break
    }

    // 미충족이 많아도 수정을 건너뛰지 않는다 — 고칠 수 있는 데까지 고치고, 남으면 auto-run.py가 사람에게 묻는다.
    // issueResolved=unresolved만 예외다: 설계가 이슈 기대 동작과 어긋난 것이라 구현 수정으로 못 메운다.
    if (m.issueResolved === 'unresolved') {
      return { status: 'scope_shortfall', metrics: m, unmet: g.r.unmet, fixAttempts, innerLoopIterations, ...base() }
    }

    if (fixAttempts >= 2) {
      return { status: 'fix_exhausted', metrics: m, unmet: g.r.unmet, fixAttempts, innerLoopIterations, ...base() }
    }

    // 빠진 테스트는 수정 세션이 쓸 수 없다 — 테스트 작성 세션이 먼저 더한다
    const missing = g.r.missingTests || []
    if (missing.length && testSessions < MAX_RULINGS) {
      const t = await testSession([
        `3. 이번 실행은 검증 세션이 plan·spec이 적어 둔 테스트가 없다고 보고해서 온 것이다. 아래 테스트만 더해 커밋·push하라. gateStatus는 승인을 이미 확인했으므로 "approved"(L1은 "not_required")로 반환하라.`,
        ...missing.map((x) => `   - ${x}`),
        `4. 구현이 이미 있어 더한 테스트가 통과하면 Skill Step 3에서 --guards-only를 붙인다. 실패하면 그대로 커밋한다 — 구현은 수정 세션이 고친다. 구현 코드는 건드리지 않는다.`,
        `   더했으면 disputeRuling="fixed", disputeCommit에 그 커밋 SHA를 반환하라. 그 경우를 보는 테스트가 이미 있으면 더하지 말고 disputeRuling="upheld", disputeReason에 테스트 위치를 적어라.`,
      ])
      if (t.stop) return t.stop
      testSessions += 1
      testRuling = t.fixed
        ? `테스트 작성 세션이 빠진 테스트를 더했다 (${t.r.disputeCommit})`
        : `테스트 작성 세션은 그 테스트가 이미 있다고 봤다 — ${t.r.disputeReason || '근거 미보고'}`
      log(`빠진 테스트 ${missing.length}건 — ${testRuling}`)
    }
  }

  fixAttempts++
  log(fixFirst ? `검증 뒤 수정 요청 ${fixList.length}건 — fix sub-agent 위임` : `verify 미통과 (시도 ${fixAttempts}/2) — fix sub-agent 위임`)
  fixFirst = false

  // 직전 검증이 검사 명령 실패로 끝났으면 수정이 그 명령을 통과시켜야 재검증으로 넘긴다 — 같은 실패로 재검증을 반복하지 않는다
  const checksFailed = !!(m && m.checksPassed === false)
  const f = await runStage('verify-fix', 'sonnet', fixPrompt(fixList, checksFailed, fixAttempts, testRuling), 'Fix', FIX_SCHEMA)
  if (f.decision) return awaitDecision('verify-fix', f.decision)
  if (f.awaitingAnswers) return awaitAnswers('verify-fix')
  if (f.r && f.r.testDispute) {
    // 구현 단계와 같다: 테스트 작성 세션이 먼저 판정하고, 테스트가 맞다는 판정 뒤에도 올라오거나 횟수를 채우면 사람에게 묻는다
    if (testUpheld || testSessions >= MAX_RULINGS) {
      return { status: 'test_dispute', stage: 'verify-fix', testDispute: testRuling ? `${f.r.testDispute}\n앞선 판정: ${testRuling}` : f.r.testDispute, metrics: m, fixAttempts, innerLoopIterations, ...base() }
    }
    const t = await testSession(disputeLines(f.r.testDispute))
    if (t.stop) return t.stop
    testSessions += 1
    testUpheld = !t.fixed
    testRuling = rulingText(t)
    log(`테스트 이견 — ${testRuling}`)
    fixAttempts--      // 끝내지 못한 수정은 횟수에 넣지 않는다
    fixFirst = true    // 재검증 없이 같은 항목을 다시 고친다
    continue
  }
  if (!f.ok) return abort('verify-fix', f.reason, f.retryable)
  fixedNow = true
  innerLoopIterations += f.r.innerLoopIterations || 0
  // 수렴했다고 보고했으면 검사 명령을 다시 돌리지 않았어도 재검증이 판정한다 — 재검증은 fixAttempts 상한 안에서만 돈다
  if (!f.r.converged) {
    return {
      status: 'fix_unconverged', metrics: m, unmet: fixList, fixAttempts, innerLoopIterations,
      sensorSummary: f.r.sensorSummary || null,
      ...base(),
    }
  }
}

// ---------- 6. 리뷰 요청 준비됨 ----------

return {
  status: 'completed',
  fixAttempts,
  innerLoopIterations,
  metrics: lastMetrics,
  ...base(),
}
