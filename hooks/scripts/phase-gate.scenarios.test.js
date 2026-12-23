#!/usr/bin/env node

/**
 * Test scenarios for hooks/scripts/phase-gate.js (MAE-125).
 *
 * Runs phase-gate.js as a child process against isolated tmpdir fixtures
 * and asserts exit code / stdout / stderr.
 *
 * Uses only Node standard library. Run with `npm test` or directly:
 *   node hooks/scripts/phase-gate.test.js
 */

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const SCRIPT_DIR = __dirname;
const PHASE_GATE = path.join(SCRIPT_DIR, 'phase-gate.js');
process.env.GREENLIGHT_GUARD_LOG = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'guard-log-')), 'guard-log.jsonl');

function runGate(payload, { cwd, env } = {}) {
  const r = spawnSync('node', [PHASE_GATE], {
    cwd,
    env: { ...process.env, ...(env || {}) },
    input: JSON.stringify(payload),
    encoding: 'utf8',
  });
  return { status: r.status, stdout: r.stdout || '', stderr: r.stderr || '' };
}

function makeFixture({ taskId, completedSteps, artifacts = [], extraContext = {} } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'phase-gate-test-'));
  if (taskId !== undefined || completedSteps !== undefined || Object.keys(extraContext).length > 0) {
    const ctx = { ...extraContext };
    if (taskId !== undefined) ctx.taskId = taskId;
    if (completedSteps !== undefined) ctx.completedSteps = completedSteps;
    fs.writeFileSync(path.join(dir, '.greenlight-context.json'), JSON.stringify(ctx));
  }
  for (const rel of artifacts) {
    const abs = path.join(dir, rel);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, '');
  }
  return { dir };
}

function cleanupFixture(dir) {
  try {
    fs.rmSync(dir, { recursive: true, force: true });
  } catch {
    // ignore
  }
}

function isolatedTmpDir() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'phase-gate-isolated-'));
  let cur = dir;
  for (let i = 0; i <= 32; i++) {
    if (fs.existsSync(path.join(cur, '.greenlight-context.json'))) {
      cleanupFixture(dir);
      const err = new Error(`unexpected .greenlight-context.json in parent chain at ${cur}`);
      err.isolation = true;
      throw err;
    }
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  return dir;
}

function isBypassImplemented() {
  try {
    const src = fs.readFileSync(PHASE_GATE, 'utf8');
    return /GREENLIGHT_GATE_BYPASS|bypassGate/.test(src);
  } catch {
    return false;
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

function preview(s) {
  if (!s) return '<empty>';
  return s.length > 200 ? s.slice(0, 200) + '…' : s;
}

const results = [];

function runScenario(name, fn, { skipIf } = {}) {
  if (skipIf) {
    const reason = skipIf();
    if (reason) {
      results.push({ name, outcome: 'skip', reason });
      console.log(`⊘ ${name}  (skip: ${reason})`);
      return;
    }
  }
  try {
    fn();
    results.push({ name, outcome: 'pass' });
    console.log(`✓ ${name}`);
  } catch (e) {
    results.push({ name, outcome: 'fail', reason: e && e.message });
    console.log(`✗ ${name}\n    ${e && e.message}`);
  }
}

const IMPL_PAYLOAD = (taskId) => ({
  tool_name: 'Skill',
  tool_input: { skill: 'greenlight:greenlight-impl', args: taskId },
});

const INIT_PAYLOAD = () => ({
  tool_name: 'Skill',
  tool_input: { skill: 'greenlight:greenlight-init', args: '' },
});

// Scenario 1 — test-write 없이 impl 호출 → 차단
runScenario('1. block: impl without test-write', () => {
  const fx = makeFixture({
    taskId: 'TEST-1',
    completedSteps: ['init', 'start'],
  });
  try {
    const r = runGate(IMPL_PAYLOAD('TEST-1'), { cwd: fx.dir });
    assert(r.status === 2, `expected exit 2, got ${r.status}; stderr=${preview(r.stderr)}`);
    assert(r.stderr.includes('test-write'), `stderr should mention 'test-write'; got=${preview(r.stderr)}`);
    let parsed;
    try {
      parsed = JSON.parse(r.stdout);
    } catch {
      throw new Error(`stdout not JSON: ${preview(r.stdout)}`);
    }
    const decision = parsed && parsed.hookSpecificOutput && parsed.hookSpecificOutput.permissionDecision;
    assert(decision === 'deny', `expected permissionDecision=deny, got ${decision}`);
  } finally {
    cleanupFixture(fx.dir);
  }
});

// Scenario 2 — 정상 순서 호출 → 통과
runScenario('2. pass: impl with test-write satisfied', () => {
  const fx = makeFixture({
    taskId: 'TEST-2',
    completedSteps: ['init', 'start', 'approach', 'test-write'],
    artifacts: ['work/TEST-2/plan.md'],
  });
  try {
    const r = runGate(IMPL_PAYLOAD('TEST-2'), { cwd: fx.dir });
    assert(r.status === 0, `expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
    assert(r.stderr === '', `expected empty stderr, got=${preview(r.stderr)}`);
    assert(r.stdout === '', `expected empty stdout, got=${preview(r.stdout)}`);
  } finally {
    cleanupFixture(fx.dir);
  }
});

const bypassSkip = () => (isBypassImplemented() ? null : 'bypass not implemented (MAE-124)');

// Scenario 3a — env bypass
runScenario(
  '3a. bypass via GREENLIGHT_GATE_BYPASS=1',
  () => {
    const fx = makeFixture({
      taskId: 'TEST-3',
      completedSteps: ['init', 'start'],
    });
    try {
      const r = runGate(IMPL_PAYLOAD('TEST-3'), { cwd: fx.dir, env: { GREENLIGHT_GATE_BYPASS: '1' } });
      assert(r.status === 0, `expected exit 0 (bypass), got ${r.status}; stderr=${preview(r.stderr)}`);
    } finally {
      cleanupFixture(fx.dir);
    }
  },
  { skipIf: bypassSkip }
);

// Scenario 3b — context flag bypass
runScenario(
  '3b. bypass via context flag bypassGate',
  () => {
    const fx = makeFixture({
      taskId: 'TEST-3b',
      completedSteps: ['init', 'start'],
      extraContext: { bypassGate: true },
    });
    try {
      const r = runGate(IMPL_PAYLOAD('TEST-3b'), { cwd: fx.dir });
      assert(r.status === 0, `expected exit 0 (bypass), got ${r.status}; stderr=${preview(r.stderr)}`);
    } finally {
      cleanupFixture(fx.dir);
    }
  },
  { skipIf: bypassSkip }
);

// Scenario 4 — 컨텍스트 없음 → 통과 (graceful skip)
runScenario(
  '4. no context: graceful pass',
  () => {
    let dir;
    try {
      dir = isolatedTmpDir();
    } catch (e) {
      if (e && e.isolation) {
        const err = new Error(e.message);
        err.skip = true;
        throw err;
      }
      throw e;
    }
    try {
      const r = runGate(INIT_PAYLOAD(), { cwd: dir });
      assert(r.status === 0, `expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
      assert(r.stderr === '', `expected empty stderr, got=${preview(r.stderr)}`);
      assert(r.stdout === '', `expected empty stdout, got=${preview(r.stdout)}`);
    } finally {
      cleanupFixture(dir);
    }
  }
);

const SKILL_PAYLOAD = (phase, args) => ({
  tool_name: 'Skill',
  tool_input: { skill: `greenlight:greenlight-${phase}`, args },
});

// 메인 레포(aggregate) + 그 안의 태스크 worktree 하나
function makeAggregate(taskId, completedSteps) {
  const wt = makeFixture({ taskId, completedSteps });
  const main = makeFixture({
    extraContext: { repoRoot: 'x', jira: { url: 'u' }, tasks: [{ taskId, worktreePath: wt.dir }] },
  });
  return { main: main.dir, wt: wt.dir };
}

// Scenario 5 — 메인 레포에서 실행: aggregate 최상위가 아니라 태스크 worktree의 단계 기록으로 판정
runScenario('5. aggregate: start after init passes from main repo', () => {
  const fx = makeAggregate('TEST-5', ['init']);
  try {
    const r = runGate(SKILL_PAYLOAD('start', 'TEST-5'), { cwd: fx.main });
    assert(r.status === 0, `expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
  } finally {
    cleanupFixture(fx.main);
    cleanupFixture(fx.wt);
  }
});

runScenario('6. aggregate: impl without test-write blocks from main repo', () => {
  const fx = makeAggregate('TEST-6', ['init', 'start']);
  try {
    const r = runGate(SKILL_PAYLOAD('impl', 'TEST-6'), { cwd: fx.main });
    assert(r.status === 2, `expected exit 2, got ${r.status}; stderr=${preview(r.stderr)}`);
    assert(r.stderr.includes('TEST-6'), `stderr should name the task; got=${preview(r.stderr)}`);
  } finally {
    cleanupFixture(fx.main);
    cleanupFixture(fx.wt);
  }
});

runScenario('7. aggregate: task not in queue or no TASK-ID → pass', () => {
  const fx = makeAggregate('TEST-7', ['init']);
  try {
    for (const args of ['OTHER-1', '']) {
      const r = runGate(SKILL_PAYLOAD('impl', args), { cwd: fx.main });
      assert(r.status === 0, `args=${JSON.stringify(args)}: expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
    }
  } finally {
    cleanupFixture(fx.main);
    cleanupFixture(fx.wt);
  }
});

// Scenario 8 — 자격증명만 있는 메인 레포 context는 태스크 context가 아니다
runScenario('8. credentials-only context: pass', () => {
  const fx = makeFixture({ extraContext: { jira: { url: 'u', project: 'TEST' } } });
  try {
    const r = runGate(SKILL_PAYLOAD('start', 'TEST-8'), { cwd: fx.dir });
    assert(r.status === 0, `expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
  } finally {
    cleanupFixture(fx.dir);
  }
});

// Scenario 9 — 다른 태스크의 worktree에서 호출하면 그 worktree의 기록으로 판정하지 않는다
runScenario('9. worktree of another task: pass', () => {
  const fx = makeFixture({ taskId: 'TEST-9', completedSteps: ['init', 'start'] });
  try {
    const r = runGate(SKILL_PAYLOAD('impl', 'OTHER-9'), { cwd: fx.dir });
    assert(r.status === 0, `expected exit 0, got ${r.status}; stderr=${preview(r.stderr)}`);
  } finally {
    cleanupFixture(fx.dir);
  }
});

// Scenario 10 — 훅 입력의 cwd가 프로세스 cwd보다 우선
runScenario('10. payload cwd is used to find the context', () => {
  const fx = makeFixture({ taskId: 'TEST-10', completedSteps: ['init', 'start'] });
  const elsewhere = isolatedTmpDir();
  try {
    const r = runGate({ ...SKILL_PAYLOAD('impl', 'TEST-10'), cwd: fx.dir }, { cwd: elsewhere });
    assert(r.status === 2, `expected exit 2, got ${r.status}; stderr=${preview(r.stderr)}`);
  } finally {
    cleanupFixture(fx.dir);
    cleanupFixture(elsewhere);
  }
});

const pass = results.filter((r) => r.outcome === 'pass').length;
const fail = results.filter((r) => r.outcome === 'fail').length;
const skip = results.filter((r) => r.outcome === 'skip').length;

console.log(`\n총 ${results.length}개 중 ${pass} 통과, ${fail} 실패, ${skip} 스킵`);

process.exit(fail > 0 ? 1 : 0);
