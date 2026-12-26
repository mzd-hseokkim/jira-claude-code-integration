#!/usr/bin/env node

/**
 * Guard 판정 기록: hook이 막거나(deny) 경고만 하거나(warn) 우회된(bypass) 규칙을 한 줄씩 남긴다.
 *
 * Why: 스킬 문장 중 어느 것이 자주 깨지는지 데이터가 있어야 문장을 코드로 옮기거나 지울 후보를
 * 고를 수 있다. 명령 본문은 남기지 않는다 (토큰·비밀이 섞일 수 있다) — 규칙 ID와 대상 파일만.
 *
 * 위치: ~/.claude/greenlight/guard-log.jsonl (GREENLIGHT_GUARD_LOG로 바꾼다, 'off'면 기록 안 함).
 * 기록 실패는 무시한다 — 판정에 영향을 주지 않는다.
 *
 * 직접 실행하면 규칙별 건수를 출력한다: node deny-log.js [--since YYYY-MM-DD]
 */

const fs = require('fs');
const os = require('os');
const path = require('path');
const { contextPath, homeDir, env } = require('../../scripts/names');

const MAX_UPWARD_LEVELS = 6;

function logPath() {
  return env('GREENLIGHT_GUARD_LOG', 'JIRA_GUARD_LOG') || path.join(homeDir(), 'guard-log.jsonl');
}

function taskOf(cwd) {
  let dir = cwd;
  for (let i = 0; i <= MAX_UPWARD_LEVELS; i++) {
    try {
      const c = JSON.parse(fs.readFileSync(contextPath(dir), 'utf8'));
      const steps = Array.isArray(c.completedSteps) ? c.completedSteps : [];
      return {
        taskId: typeof c.taskId === 'string' ? c.taskId : null,
        role: c.activeRole || process.env.AGENT_ROLE || null,
        lastStep: steps.length ? steps[steps.length - 1] : null,
        level: c.level || null,
      };
    } catch {
      // 이 디렉터리에는 context가 없다
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return { taskId: null, role: process.env.AGENT_ROLE || null, lastStep: null, level: null };
}

// input: hook stdin JSON. entry: { guard, rule, decision?, files?, taskId? }
function record(input, entry) {
  const file = logPath();
  if (file === 'off') return;
  try {
    const cwd = (input && input.cwd) || process.cwd();
    const line = {
      ts: new Date().toISOString(),
      guard: entry.guard,
      rule: entry.rule,
      decision: entry.decision || 'deny',
      tool: (input && input.tool_name) || null,
      session: (input && input.session_id) || null,
      ...taskOf(cwd),
      ...(entry.taskId ? { taskId: entry.taskId } : {}),
      cwd,
    };
    if (entry.files && entry.files.length) line.files = entry.files.slice(0, 10);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.appendFileSync(file, JSON.stringify(line) + '\n');
  } catch {
    // 기록 실패는 판정에 영향을 주지 않는다
  }
}

function summary(since) {
  let lines = [];
  try {
    lines = fs.readFileSync(logPath(), 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
  } catch {
    // 기록이 없다
  }
  if (since) lines = lines.filter((l) => l.ts >= since);
  const counts = new Map();
  for (const l of lines) {
    const k = `${l.decision}\t${l.guard}\t${l.rule}`;
    counts.set(k, (counts.get(k) || 0) + 1);
  }
  const rows = [...counts].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n}\t${k}`);
  return [`${lines.length}건 (${logPath()})`, 'count\tdecision\tguard\trule', ...rows].join('\n');
}

if (require.main === module) {
  const i = process.argv.indexOf('--since');
  console.log(summary(i > 0 ? process.argv[i + 1] : null));
}

module.exports = { record, summary };
