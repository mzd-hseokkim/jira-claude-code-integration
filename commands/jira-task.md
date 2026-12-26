---
name: jira-task
description: Old name of /greenlight, kept for compatibility. Use only when the user types /jira-task.
user-invocable: true
argument-hint: "[action] [TASK-ID 또는 힌트/주제]"
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
  - Skill
---

`/jira-task`는 `/greenlight`의 옛 이름이고 계속 쓸 수 있다. `${CLAUDE_PLUGIN_ROOT}/commands/greenlight.md`를 Read하고 받은 인자 그대로 수행한다.

인자: $ARGUMENTS
