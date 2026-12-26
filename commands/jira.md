---
name: jira
description: Old name of /greenlight setup, /greenlight dashboard and the /greenlight help, kept for compatibility. Use only when the user types /jira.
user-invocable: true
argument-hint: "[setup|dashboard]"
allowed-tools:
  - Read
  - Bash
  - Skill
---

`/jira`는 `/greenlight`의 옛 이름이고 계속 쓸 수 있다. `${CLAUDE_PLUGIN_ROOT}/commands/greenlight.md`를 Read하고 받은 인자(`setup`, `dashboard …`, 없으면 도움말) 그대로 수행한다.

인자: $ARGUMENTS
