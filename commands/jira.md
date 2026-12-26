---
name: jira
description: Old name of /greenlight setup, /greenlight dashboard and the /greenlight help, kept for compatibility. Use only when the user asks for the old jira command by name.
user-invocable: false
argument-hint: "[setup|dashboard]"
allowed-tools:
  - Read
  - Bash
  - Skill
---

`/jira`는 `/greenlight`의 옛 이름이다(자동완성에 나오지 않는다). `${CLAUDE_PLUGIN_ROOT}/commands/greenlight.md`를 Read하고 받은 인자(`setup`, `dashboard …`, 없으면 도움말) 그대로 수행한다.

인자: $ARGUMENTS
