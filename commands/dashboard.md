---
name: dashboard
description: Manage the Jira dashboard server — setup, start, stop, or check status. Use when user types /greenlight dashboard, /jira dashboard or /dashboard.
user-invocable: true
argument-hint: "[start|stop|status|setup]"
allowed-tools:
  - Bash
  - Skill
---

# /greenlight dashboard — Dashboard 관리

이 커맨드는 `greenlight:greenlight-dashboard` Skill에 모든 처리를 위임한다.

```
Skill({ skill: "greenlight:greenlight-dashboard", args: "<ARGUMENTS>" })
```

ARGUMENTS를 그대로 Skill에 전달하라.
