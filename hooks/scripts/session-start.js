#!/usr/bin/env node

/**
 * SessionStart Hook: Load Jira task context at session start.
 *
 * Reads .greenlight-context.json to provide Claude with awareness of the
 * current development context. Also detects worktree-based tasks.
 *
 * Note: MCP server env vars (JIRA_HOST, etc.) are not available in
 * hook scripts. Connection status should be checked via /greenlight command.
 *
 * Output: JSON with additionalContext for Claude.
 */

const fs = require('fs');
const path = require('path');
const { contextPath, OLD_CONTEXT } = require('../../scripts/names');

function main() {
  const lines = [];

  lines.push('Greenlight plugin active (formerly jira-integration; use /greenlight instead of /jira and /jira-task). Use /greenlight to check connection status.');
  lines.push('Available commands: /greenlight [setup] (status/wizard), /greenlight [discover|create|init|start|approach|test-write|impl|verify|pr|done|report|status|auto|loop|clean] <TASK-ID>');

  // Check for active task context
  const contextFile = contextPath(process.cwd());
  if (fs.existsSync(contextFile)) {
    if (path.basename(contextFile) === OLD_CONTEXT) {
      lines.push(`Context file here is ${OLD_CONTEXT} (old name, still in use). Wherever a skill says .greenlight-context.json, read this file; do not create a new one.`);
    }
    try {
      const context = JSON.parse(fs.readFileSync(contextFile, 'utf8'));
      if (context.taskId && context.status !== 'Done') {
        lines.push('');
        lines.push(`Active task: ${context.taskId} - ${context.summary || 'No summary'}`);
        lines.push(`Branch: ${context.branch || 'unknown'}`);
        lines.push(`Started: ${context.startedAt || 'unknown'}`);
        lines.push(`Status: ${context.status || 'In Progress'}`);

        // Show workflow progress
        const steps = ['discover', 'create', 'init', 'start', 'approach', 'test-write', 'impl', 'verify', 'pr', 'done'];
        const completed = context.completedSteps || [];
        const progress = steps.map(s => completed.includes(s) ? `${s} ✓` : s).join(' → ');
        lines.push(`Progress: ${progress}`);
        if (context.level) lines.push(`Level: ${context.level}`);
        if (context.activeRole) lines.push(`Active role: ${context.activeRole}`);

        // Detect existing work/<KEY>/ artifacts for session continuity
        const taskId = context.taskId;
        const docsFound = [];
        const docPaths = [
          { label: 'Intent', path: `work/${taskId}/intent.md` },
          { label: 'Spec', path: `work/${taskId}/spec.md` },
          { label: 'Plan', path: `work/${taskId}/plan.md` },
          { label: 'Verification', path: `work/${taskId}/evidence/verification.md` },
        ];
        for (const doc of docPaths) {
          const fullPath = path.join(process.cwd(), doc.path);
          if (fs.existsSync(fullPath)) {
            docsFound.push(`  - ${doc.label}: ${doc.path}`);
          }
        }
        if (docsFound.length > 0) {
          lines.push('');
          lines.push('Existing documents (READ these to resume context):');
          lines.push(...docsFound);
        }

        // Suggest next step based on completedSteps
        const nextStepMap = {
          discover: 'create', create: 'init',
          init: 'start', start: context.level === 'L1' ? 'test-write' : 'approach', approach: 'test-write',
          'test-write': 'impl', impl: 'verify', verify: 'pr', pr: 'done'
        };
        const lastCompleted = [...completed].reverse().find(s => steps.includes(s));
        if (lastCompleted && nextStepMap[lastCompleted]) {
          lines.push('');
          lines.push(`Next step: /greenlight ${nextStepMap[lastCompleted]} ${taskId}`);
        }
      }
    } catch {
      // Ignore parse errors
    }
  } else {
    // Fallback: detect task from directory name and TASK-README.md
    const dirName = path.basename(process.cwd());
    const taskIdMatch = dirName.match(/^[A-Z]+-\d+$/);
    const readmePath = path.join(process.cwd(), 'TASK-README.md');

    if (taskIdMatch && fs.existsSync(readmePath)) {
      lines.push('');
      lines.push(`Detected task from worktree: ${dirName}`);
      lines.push(`Task README: TASK-README.md (read for details)`);
      lines.push(`Run \`/greenlight start ${dirName}\` to begin work`);
    }
  }

  // Output as JSON for Claude Code to consume
  const output = {
    additionalContext: lines.join('\n')
  };

  process.stdout.write(JSON.stringify(output));
}

main();
