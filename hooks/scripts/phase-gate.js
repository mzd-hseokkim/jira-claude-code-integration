#!/usr/bin/env node

/**
 * PreToolUse Hook: Phase gate for /greenlight workflow.
 *
 * Intercepts Skill tool calls to `greenlight:greenlight-<phase>` and
 * blocks them when prerequisite phases or required artifacts are missing,
 * based on `phase-gate.config.json` (MAE-122).
 *
 * Fail-open: any unexpected error (missing context, broken config, parse
 * failure, etc.) results in exit 0 so the gate cannot break the hook chain.
 *
 * See docs/design/MAE-123.design.md for the full specification.
 */

const fs = require('fs');
const path = require('path');
const { readContext } = require('./read-context');
const { record } = require('./deny-log');
const { contextPath: contextIn } = require('../../scripts/names');

const MAX_UPWARD_LEVELS = 6;
const SKILL_PATTERN = /^(?:(?:greenlight|jira-integration):)?(?:greenlight|jira-task)-([a-z-]+)$/;   // 옛 이름도 판정한다
const TASK_ID_PATTERN = /\b[A-Z][A-Z0-9]*-\d+\b/;
const BYPASS_ENV_VARS = ['GREENLIGHT_GATE_BYPASS', 'JIRA_PHASE_GATE_BYPASS'];

function isEnvTruthy(value) {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  if (trimmed === '') return false;
  const lower = trimmed.toLowerCase();
  if (lower === '0' || lower === 'false') return false;
  return true;
}

/**
 * SDLC level from context (start에서 확정, skills/_shared/sdlc-level.md).
 * Returns "L1" | "L2" | "L3". 미확정이면 L2 (fail-safe: hard-block).
 */
function detectLevel(context) {
  if (context && typeof context.level === 'string') {
    const lv = context.level.trim().toUpperCase();
    if (lv === 'L1' || lv === 'L2' || lv === 'L3') return lv;
  }
  return 'L2';
}

function isBypassed(env, context) {
  if (env && BYPASS_ENV_VARS.some((name) => isEnvTruthy(env[name]))) return 'env';
  if (context && context.bypassGate === true) return 'context';
  return null;
}

function readStdinSync() {
  try {
    const raw = fs.readFileSync(0, 'utf8');
    if (!raw || !raw.trim()) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function extractPhase(toolName, toolInput) {
  if (toolName !== 'Skill') return null;
  if (!toolInput || typeof toolInput !== 'object') return null;
  const skill = toolInput.skill;
  if (typeof skill !== 'string') return null;
  const m = skill.match(SKILL_PATTERN);
  return m ? m[1] : null;
}

function findContextFile(startDir) {
  let dir = startDir;
  for (let i = 0; i <= MAX_UPWARD_LEVELS; i++) {
    const candidate = contextIn(dir);
    if (fs.existsSync(candidate)) return candidate;
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return null;
}

function loadJsonSafe(filePath) {
  try {
    return readContext(filePath);
  } catch {
    return null;
  }
}

/**
 * 판정할 태스크의 worktree context를 찾는다. 찾지 못하면 null — 판정하지 않고 통과시킨다.
 *   - aggregate(tasks[]): 인자의 TASK-ID로 항목을 찾아 그 worktree의 context를 읽는다.
 *     단계 기록의 정본은 worktree context이고 aggregate 최상위에는 completedSteps가 없다.
 *   - worktree context: 인자의 TASK-ID가 다르면 다른 태스크를 겨냥한 호출이다.
 *   - taskId가 없는 파일(자격증명 `jira` 블록만 있는 메인 레포)은 태스크 context가 아니다.
 */
function resolveTaskContext(contextPath, context, args) {
  const m = typeof args === 'string' ? args.match(TASK_ID_PATTERN) : null;
  const argId = m ? m[0] : null;
  if (Array.isArray(context.tasks)) {
    const entry = argId ? context.tasks.find((t) => t && t.taskId === argId) : null;
    if (!entry || typeof entry.worktreePath !== 'string') return null;
    const worktree = loadJsonSafe(contextIn(entry.worktreePath));
    if (!worktree || worktree.taskId !== argId) return null;
    return { context: worktree, contextDir: entry.worktreePath };
  }
  if (typeof context.taskId !== 'string') return null;
  if (argId && context.taskId !== argId) return null;
  return { context, contextDir: path.dirname(contextPath) };
}

function loadConfig(scriptDir) {
  return loadJsonSafe(path.join(scriptDir, 'phase-gate.config.json'));
}

function validate(phase, config, context, contextDir) {
  const phases = config && config.phases;
  if (!phases || typeof phases !== 'object') {
    return { ok: true, reason: 'no-config' };
  }
  const rule = phases[phase];
  if (!rule) {
    return { ok: true, reason: 'phase-not-defined' };
  }
  if (rule.enforced === false) {
    return { ok: true, reason: 'phase-not-enforced' };
  }

  const completedSteps = Array.isArray(context.completedSteps)
    ? context.completedSteps
    : [];
  // MAE-357 migration: legacy plan+design completed counts as approach satisfied.
  const effectiveSteps = completedSteps.slice();
  if (
    completedSteps.includes('plan') &&
    completedSteps.includes('design') &&
    !effectiveSteps.includes('approach')
  ) {
    effectiveSteps.push('approach');
  }
  const requires = Array.isArray(rule.requires) ? rule.requires : [];
  const missingPhases = requires.filter((p) => !effectiveSteps.includes(p));
  if (missingPhases.length > 0) {
    return {
      ok: false,
      reason: 'missing-requires',
      requiredPhases: missingPhases,
      taskId: context.taskId,
    };
  }

  const taskId = typeof context.taskId === 'string' ? context.taskId : null;
  const artifacts = Array.isArray(rule.artifacts) ? rule.artifacts : [];
  if (artifacts.length > 0 && taskId) {
    const missingArtifacts = [];
    for (const a of artifacts) {
      if (!a || typeof a.fileGlob !== 'string') continue;
      const replaced = a.fileGlob.replace(/\{TASK_ID\}/g, taskId);
      const abs = path.resolve(contextDir, replaced);
      if (fs.existsSync(abs)) continue;
      // MAE-357 migration: accept legacy plan.md + design.md when approach.md missing.
      const isApproachDoc = /docs[\\/]approach[\\/].+\.approach\.md$/.test(replaced);
      if (isApproachDoc) {
        const planLegacy = path.resolve(contextDir, `docs/plan/${taskId}.plan.md`);
        const designLegacy = path.resolve(contextDir, `docs/design/${taskId}.design.md`);
        if (fs.existsSync(planLegacy) && fs.existsSync(designLegacy)) continue;
      }
      missingArtifacts.push(replaced);
    }
    if (missingArtifacts.length > 0) {
      return {
        ok: false,
        reason: 'missing-artifact',
        missingArtifacts,
        taskId,
      };
    }
  }

  return { ok: true };
}

function formatBlockMessage(phase, result) {
  const taskId = result.taskId || '<TASK-ID>';
  const lines = [];
  lines.push(`🚫 phase gate: '${phase}' 단계 진입 차단 (${taskId})`);
  if (result.reason === 'missing-requires') {
    const missing = result.requiredPhases.join(', ');
    lines.push(`필요한 선행 단계: ${missing}`);
    const first = result.requiredPhases[0];
    lines.push(`먼저 실행: /greenlight ${first} ${taskId}`);
  } else if (result.reason === 'missing-artifact') {
    lines.push(`필요한 산출물 누락:`);
    for (const p of result.missingArtifacts) lines.push(`  - ${p}`);
    lines.push(`해당 단계를 먼저 실행해 산출물을 생성하세요.`);
  }
  lines.push(`우회 (1회성): GREENLIGHT_GATE_BYPASS=1`);
  lines.push(`우회 (영속): .greenlight-context.json에 "bypassGate": true 추가`);
  return lines.join('\n');
}

function formatAdvisoryMessage(phase, result) {
  const taskId = result.taskId || '<TASK-ID>';
  const lines = [];
  lines.push(`⚠️ phase gate advisory (L1): '${phase}' 단계의 선행 요건이 충족되지 않았지만 L1 작업이므로 진행을 허용합니다 (${taskId})`);
  if (result.reason === 'missing-requires') {
    const missing = result.requiredPhases.join(', ');
    lines.push(`미완료 선행 단계: ${missing}`);
  } else if (result.reason === 'missing-artifact') {
    lines.push(`누락된 산출물:`);
    for (const p of result.missingArtifacts) lines.push(`  - ${p}`);
  }
  lines.push(`hard-block 적용: L2 이상 작업만 해당됩니다.`);
  return lines.join('\n');
}

function emitAdvisory(message) {
  try {
    process.stderr.write(message + '\n');
  } catch {
    // ignore
  }
}

function emitDeny(message) {
  const payload = {
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: 'deny',
      permissionDecisionReason: message,
    },
  };
  try {
    process.stdout.write(JSON.stringify(payload));
  } catch {
    // ignore — stderr + exit 2 still blocks
  }
  try {
    process.stderr.write(message + '\n');
  } catch {
    // ignore
  }
}

function main() {
  let payload;
  try {
    payload = readStdinSync();
  } catch {
    process.exit(0);
    return;
  }
  if (!payload) {
    process.exit(0);
    return;
  }

  const phase = extractPhase(payload.tool_name, payload.tool_input);
  if (!phase) {
    process.exit(0);
    return;
  }

  const contextPath = findContextFile(payload.cwd || process.cwd());
  if (!contextPath) {
    process.exit(0);
    return;
  }
  const found = loadJsonSafe(contextPath);
  if (!found) {
    process.exit(0);
    return;
  }
  const resolved = resolveTaskContext(contextPath, found, payload.tool_input && payload.tool_input.args);
  if (!resolved) {
    process.exit(0);
    return;
  }
  const { context, contextDir } = resolved;

  const config = loadConfig(__dirname);
  if (!config) {
    process.exit(0);
    return;
  }

  let result;
  try {
    result = validate(phase, config, context, contextDir);
  } catch {
    process.exit(0);
    return;
  }

  if (result.ok) {
    process.exit(0);
    return;
  }

  const bypassChannel = isBypassed(process.env, context);
  if (bypassChannel) {
    const taskId = context.taskId || '<TASK-ID>';
    const detail = bypassChannel === 'env'
      ? `(${BYPASS_ENV_VARS[0]} 환경변수)`
      : `(.greenlight-context.json: bypassGate=true)`;
    const msg = `⚠️ phase gate bypassed (${bypassChannel}): '${phase}' 단계가 선행 요건을 만족하지 않지만 우회되었습니다 ${detail} — ${taskId}`;
    try {
      process.stderr.write(msg + '\n');
    } catch {
      // ignore
    }
    record(payload, { guard: 'phase-gate', rule: `${phase}:${result.reason}`, decision: 'bypass', taskId: context.taskId });
    process.exit(0);
    return;
  }

  // L1 작업은 hard-block 대신 advisory warning으로 낮춤
  const level = detectLevel(context);
  if (level === 'L1') {
    emitAdvisory(formatAdvisoryMessage(phase, result));
    record(payload, { guard: 'phase-gate', rule: `${phase}:${result.reason}`, decision: 'warn', taskId: context.taskId });
    process.exit(0);
    return;
  }

  record(payload, { guard: 'phase-gate', rule: `${phase}:${result.reason}`, taskId: context.taskId });
  emitDeny(formatBlockMessage(phase, result));
  process.exit(2);
}

if (require.main === module) {
  try {
    main();
  } catch {
    process.exit(0);
  }
}

module.exports = {
  extractPhase,
  findContextFile,
  resolveTaskContext,
  loadConfig,
  validate,
  detectLevel,
  formatBlockMessage,
  formatAdvisoryMessage,
  isBypassed,
  isEnvTruthy,
};
