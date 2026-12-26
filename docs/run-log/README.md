# Run Log Schema & Directory Convention

`docs/run-log/` 디렉터리는 `/greenlight auto`, `/greenlight loop` 실행 결과를 `scripts/append-run-log.py`가 append하는 로그를 저장한다.

---

## 디렉터리 구조

```
docs/run-log/
├── README.md      # 이 파일 — 스키마 명세
└── _index.jsonl    # 집계 인덱스 (실행 1건 당 1줄 append)
```

- `_index.jsonl`: append-only. 각 줄이 `auto` 또는 `loop-run` 실행 1건의 요약 레코드.
- 정본 소스: `scripts/append-run-log.py`의 `build_entry()`. 필드를 변경할 때는 그 함수를 먼저 고치고, 아래 표를 대조해 갱신한다.

---

## `_index.jsonl` 라인 스키마

각 줄은 아래 필드를 포함하는 JSON 객체다. 외부 실행기가 읽는 계약이므로 필드를 바꾸면 `schemaVersion`을 올린다. 필드가 없는 옛 줄은 v1로 읽는다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `schemaVersion` | integer | 줄 스키마 버전. 현재 `2`(v0.94.0) |
| `taskId` | string | Jira 이슈 키 (예: `MAE-453`). `loop-run`이면 `"-"` 허용 |
| `timestamp` | string | ISO8601 UTC, suffix `Z` (기록 시각) |
| `kind` | string | `auto` \| `loop-run` |
| `status` | string \| null | Workflow 반환 `status` (예: `completed`, `aborted`) |
| `failedStage` | string \| null | 실패한 단계명 (성공 시 `null`) |
| `reason` | string \| null | `aborted` 사유 — loop 격리 분류·인프라 시그니처 판정 입력. 테스트 이견·결정 요청으로 `awaiting_answers`가 됐으면 그 내용 |
| `retryable` | boolean \| null | `aborted`일 때, 고칠 것 없이 나중에 다시 실행하면 될 실패로 보이는지(사용량 한도, 네트워크, sub-agent 비정상 종료, 시간 초과) |
| `stoppedAt` | string \| null | 멈춘 단계(`start`·`approach`·`test-write`·`impl`·`verify`·`verify-fix`). `completed`면 `null` |
| `awaitingKind` | string \| null | `awaiting_approval`·`awaiting_answers`의 대기 종류: `approval`(승인) \| `answers`(질문의 답) |
| `artifact` | string \| null | 승인·답을 기다리는 산출물(`intent`·`spec`·`plan`·`spec·plan`) |
| `gateDetail` | string \| null | test-write의 승인 확인이 미통과·오류일 때 스크립트 출력 요약 |
| `questions` | object \| null | context `questions` 개수 `{ open, answered, byArtifact: {<artifact>: n} }`. 본문은 넣지 않는다. 질문이 없으면 `null` |
| `prUrl` | string \| null | draft PR URL |
| `completedSteps` | string[] | 반환 시점의 완료 단계(`init` 포함) |
| `costUsd` | number \| object \| null | 실행 비용. 실행기가 알 때만. 단계별이면 `{<stage>: n}` |
| `durationSec` | number \| object \| null | 실행 시간. auto는 `auto-run.py`가 시작부터 끝까지 잰다. sub-agent를 띄우지 않고 멈췄으면 `null` |
| `stagesRun` | string[] | 실제 수행한 PDCA 단계 목록 (`init` 제외) |
| `skipped` | object | `{ user: string[], pdca: string[] }` — 사용자 지정/오케스트레이터 스킵 단계 |
| `fixAttempts` | integer | inner loop에서 시도한 수정 횟수 |
| `innerLoopIterations` | integer \| null | inner sensor loop 반복 횟수 |
| `level` | string \| null | L1/L2/L3 (context `level` 우선, 없으면 result 폴백). v0.70.0 이전 줄은 `breakdownLevel` |
| `metrics` | object \| null | 예: `{ matchRate, criticalCount, warningCount, infoCount }` (review 결과) |
| `stageDurationsSec` | object | 단계별 소요 초. 키는 `queueWaitSec`(init→start 간격 = 큐 대기, 단계 소요 아님)\|`approach`\|`impl`\|`test`\|`review`, 값은 정수 또는 `null`(측정 불가). v0.57.0 이전 줄은 `queueWaitSec` 대신 `start` 키를 썼다 |
| `harnessVersion` | string | 기록 시점 `.claude-plugin/plugin.json`의 `version` |
| `quarantined` | array \| null | `loop-run` 전용 — 격리된 태스크 목록, 요소는 `{taskId, deferredKind}`. `auto`에서는 항상 `null` |
| `passed` | array \| null | `loop-run` 전용 — 로컬 병합 성공한 `taskId` 문자열 목록. `auto`에서는 항상 `null` |
| `passes`·`awaiting`·`decision`·`decisionStage` | — | `loop-run`의 패스 결과·승인 대기 목록, 결정 요청의 바꾸기 한 줄과 단계 |

### 지표

| 지표 | 계산 |
|---|---|
| 완주율 | 이슈 단위로 센다. 이슈(`taskId`)마다 `kind=auto`의 마지막 줄을 보고, `completed`인 이슈 수를 끝난 이슈 수로 나눈다. 끝난 이슈는 마지막 줄이 `completed`·`handed_over`이거나 `retryable`이 아닌 `aborted`인 이슈다. 마지막 줄이 대기(`awaiting_*`·`level_unconfirmed`·`plan_ready`·`already_running`)이거나 다시 실행하면 되는 중단이면 진행 중으로 보고 분모에서 뺀다 |
| 이슈당 실행 횟수 | 이슈마다 `kind=auto` 줄 수(`already_running` 제외). 사람을 몇 번 기다렸는지 보인다 |
| 멈춤 사유 분포 | `status`·`awaitingKind`·`stoppedAt`, `aborted`는 `reason` 분류 |
| 이슈당 질문 수 | `questions.open + questions.answered`의 이슈별 최댓값 |
| 질문 응답 시간 | worktree context `questions[].answeredAt − askedAt` (run-log에는 없다) |
| 권장안 채택률 | context `questions[]` 가운데 사람이 답한 것(`answer.source`가 `delegated`가 아님)에서 `answer.choice`가 `options[0].label`과 같은 비율. 위임한 답은 항상 첫 선택지라 뺀다 |

### 외부 실행기 계약

외부 실행기(예: flightdeck 실행기, 플러그인의 `scripts/auto-claude.js`)가 `claude -p "/greenlight auto <KEY>"`로 돌릴 때 플러그인이 지키는 약속이다.

| 항목 | 약속 |
|---|---|
| 묻지 않기 | 환경 변수 `GREENLIGHT_HEADLESS=1`이면 auto는 `AskUserQuestion`을 부르지 않는다. 등급이 없으면 `level_unconfirmed`로 반환한다. 사람이 답할 질문은 Jira 코멘트 `## Questions Pending`으로 남긴다 |
| 결과 | 실행마다 이 파일의 한 줄. 최소 필드: `schemaVersion`, `status`, `awaitingKind`, `stoppedAt`, `questions`, `prUrl`, `completedSteps`. 비용은 실행기가 `claude -p --output-format json` 결과의 `total_cost_usd`로 얻는다 |
| 고정비 | 답 없는 질문이 있으면 sub-agent를 띄우기 전에 `awaiting_answers`로 끝난다(`auto-run.py begin`) |
| 중복 실행 | 같은 worktree에서 이미 돌고 있으면 `already_running`으로 끝난다. 죽은 실행의 잠금은 다음 실행이 회수한다. 실행한 프로세스를 알 수 없는 환경이면 2시간 동안 변화가 없을 때 회수한다 |
| 재개 신호 — 답 | `python3 scripts/pms-cli.py answers pull <KEY> --ctx <worktree>/.greenlight-context.json` 출력의 `all_answered`가 `true` |
| 재개 신호 — 승인 | worktree에서 `python3 scripts/sdlc-gate.py check <KEY> <intent\|spec\|plan>`의 exit code 0. L2의 `spec·plan`은 `plan`만 확인한다 |
| 재개 신호 — 수정 요청 | worktree에서 `python3 scripts/sdlc-gate.py pr-state <KEY>` 출력의 `fixRequests`가 1 이상 (Jira 이슈 코멘트와 PR의 `FIX`를 합친 수) |
| 재개 | 같은 명령을 다시 실행한다. 멈춘 단계부터 이어 간다 |

| `status` | 다음 행동 |
|---|---|
| `completed` | 검증을 통과했고 답을 기다리는 경고가 없다. 사람이 draft를 풀어 리뷰를 요청하거나 Jira 코멘트나 PR에 `FIX <고칠 것>`을 남긴다 |
| `awaiting_answers` | 답 재개 신호를 기다린다. 계획을 바꾸자는 요청, 테스트 작성 세션의 판정 뒤에도 남은 테스트 이견, 검증을 통과하지 못하고 끝난 결과(수정 2회 뒤에도 미통과, 수정 미수렴, 이슈 미해결), 통과했지만 남은 경고도 질문으로 올라온다 |
| `awaiting_approval` | 승인 재개 신호를 기다린다 |
| `level_unconfirmed` | 사람이 세션에서 등급을 확정한다 |
| `already_running` | 먼저 시작한 실행이 끝나기를 기다린다 |
| `plan_ready` | `--stop-after approach`로 계획까지만 실행했다. 이어서 구현을 실행한다 |
| `aborted`이고 `retryable`이 `true` | 간격을 두고 다시 실행한다. 새 단계나 커밋 없이 3회 연속이면 사람이 확인한다 |
| 줄이 없음 | `claude` 출력의 `terminal_reason`이 `api_error`이고 사용량 한도·네트워크·서버 오류면 `retryable`인 `aborted`와 같다. 한도는 `result`에 적힌 시각(`resets …`) 뒤에 다시 실행한다. 비용이 0인 실패는 횟수에 넣지 않는다 |
| `handed_over` | 검증 미통과 질문에 작업 담당자가 직접 보겠다고 답했다. 자동 재시도하지 않는다. 사람이 고쳐 커밋하거나 `FIX`를 남긴 뒤 다시 실행하면 이어 간다 |
| 그 밖의 `aborted` | 사람 확인. 자동 재시도하지 않는다 |

### greenlight-auto --json

`auto-claude.js <KEY> --json`은 stdout에 JSON 이벤트를 한 줄에 하나씩 쓴다. 사람이 읽는 출력은 stderr로 나간다. 필드를 빼거나 뜻을 바꾸면 이벤트의 `schemaVersion`을 올린다(run-log의 `schemaVersion`과 별개, 현재 `1`). 필드와 이벤트 종류는 버전을 올리지 않고 더할 수 있으므로 모르는 것은 무시한다.

모든 이벤트에 `schemaVersion`, `type`, `taskId`(인자 오류면 `null`), `timestamp`가 있다.

| `type` | 언제 | 필드 |
|---|---|---|
| `started` | 시작 | `pluginVersion`, `level`, `nextStage`, `completedSteps`, `branch`, `worktree`, `permissionMode`, `budgetUsd`, `outputDir` |
| `run_started` | `claude`를 띄울 때마다 | `run`(1부터) |
| `progress` | 실행 중 변화가 있을 때(15초 간격 확인) | `run`, `elapsedSec`, `kind`, `message`. `kind`별로 `stage_started`(`stage`), `stage_finished`(`stage`·`ok`·`reason`), `step_completed`(`step`), `role_changed`(`role`), `commit`(`sha`·`subject`), `files_added`(`files`), `quiet`(`quietSec`·`files`) |
| `run_finished` | `claude`가 끝날 때마다 | `run`, 결과 필드, `durationSec`, `costUsd`, `totalCostUsd`, `deniedTools`, `claudeExitCode`, `outputFile` |
| `waiting` | 답·승인·재시도를 기다리기 시작할 때 | `status`, 대기 필드, `intervalSec`, `until` |
| `answer_ignored` | Jira의 답을 반영하지 않았을 때 | `reason`, `url`, `openQuestions` |
| `resumed` | 기다리던 신호가 왔을 때 | `signal` |
| `finished` | 끝날 때 한 번, 항상 마지막 줄 | `outcome`, `exitCode`, 그리고 아래 표의 필드 |

- 결과 필드: `status`(위 표의 값. run-log 줄이 없으면 `null`, 사용량 한도·네트워크·서버 오류로 끊긴 실행은 `aborted`), `stoppedAt`, `failedStage`, `reason`, `retryable`, `prUrl`, `completedSteps`, `metrics`.
- 대기 필드: `signal`(`answers`·`approval`·`retry`), `artifacts`(승인을 기다리는 산출물), `retryAt`(일시적 오류 뒤 다시 실행할 시각, 없으면 `null`), `questions`(답 없는 질문의 `id`, `text`, `class`, `options`, `commentUrl`). 답은 `ANSWER <id> <선택지 번호>`로 Jira에 적고, 번호는 `options`의 순서대로 1부터다.

| `finished.outcome` | 뜻 | 함께 오는 필드 |
|---|---|---|
| `done` | `completed`나 `plan_ready`로 끝났다 | 결과 필드, `totalCostUsd`, `manualChecks`(리뷰를 요청하기 전에 직접 확인할 것) |
| `waiting` | 답·승인·재시도가 필요한 채로 끝났다(`--once`, 대기 시간 초과). 신호가 오면 같은 명령을 다시 실행한다 | 결과 필드, 대기 필드, `totalCostUsd` |
| `needs_human` | 다시 실행해도 풀리지 않는다. `status`와 `reason`을 사람이 확인한다 | 결과 필드, `totalCostUsd` |
| `error` | 실행기가 결과를 얻지 못했다 | `error`(`invalid_arguments`·`worktree_not_found`·`no_result`·`internal_error`), `message` |
| `interrupted` | SIGINT·SIGTERM으로 중지됐다 | `killedBy` |

판정에는 `outcome`을 쓴다. exit code는 `done`과 `waiting`이 둘 다 0이다. `finished` 없이 stdout이 끝나면 실행기가 강제로 종료된 것이다.

### greenlight-auto-loop --json

`auto-loop.py <부모 KEY> --json`(experimental)도 stdout에 이벤트를 한 줄에 하나씩 쓴다. 모든 이벤트에 `parentId`가 있다. 하위작업을 실행하는 동안 나온 `greenlight-auto` 이벤트는 `taskId`가 하위작업인 채로 그대로 나오고, 그 `finished`만 `task_finished`로 바뀐다. `finished`는 마지막에 한 번만 나온다.

| `type` | 언제 | 필드 |
|---|---|---|
| `started` | 시작(`taskId`가 부모) | `branch`, `baseBranch`, `worktree`, `tasks`(`taskId`·`level`·`blockedBy`·`state`) |
| `task_restacked` | 먼저 합쳐진 작업 위로 옮겨 다시 검증할 때 | `onto` |
| `task_integrated` | 통합 브랜치에 합쳤을 때 | `sha`, `branch`, `prUrl` |
| `task_failed` | 하위작업이 이번 실행에서 빠질 때 | `stage`, `reason` |
| `task_done` | 최종 PR이 머지돼 Jira 완료로 옮겼을 때 | `status` |
| `waiting` | 전체가 기다릴 때(`taskId`가 부모) | `signal`이 `tasks`면 `tasks`·`intervalSec`, `retry`면 `retryAt`·`reason` |
| `finished` | 끝날 때 | `outcome`·`exitCode`·`totalCostUsd`, `tasks`(`state`는 `integrated`·`waiting`·`failed`·`todo`, `signal`·`reason`·`questions`), `prUrl`(최종 PR), 중단이면 `error`·`message` |

### `stageDurationsSec` 계산 규칙

`ctx`(worktree-local `.greenlight-context.json`)의 `<step>At` 타임스탬프를 단계 순서(`init → start → approach → impl → test → review`)로 인접 차분한다.

- 누락된 단계는 건너뛰고, 그 다음 단계는 마지막으로 확보한 타임스탬프를 기준으로 차분한다.
- 구버전/인라인 패치 폴백 필드 `startedAt`(로컬 시각일 수 있어 신뢰도 낮음)이 쓰인 경우 `queueWaitSec`는 `null`로 기록하고 기준 시각으로도 사용하지 않는다.
- 차분 결과가 음수(시계 불일치)면 `null`로 기록한다.
- `init` 단계 자체는 소요시간을 기록하지 않는다(기준점 역할만).

### 예시

```json
{"taskId": "MAE-453", "timestamp": "2026-08-22T16:32:35Z", "kind": "auto", "status": "completed", "failedStage": null, "reason": null, "stagesRun": ["start", "approach", "impl", "review"], "skipped": {"user": [], "pdca": ["test"]}, "fixAttempts": 0, "innerLoopIterations": null, "breakdownLevel": null, "metrics": {"matchRate": 100, "criticalCount": 0, "warningCount": 0, "infoCount": 2}, "stageDurationsSec": {"start": null, "approach": 563, "impl": 269, "test": 66, "review": 331}, "harnessVersion": "0.52.0", "quarantined": null, "passed": null}
{"taskId": "-", "timestamp": "2026-08-22T20:05:49Z", "kind": "loop-run", "status": "loop-run", "failedStage": null, "reason": null, "stagesRun": [], "skipped": {"user": [], "pdca": []}, "fixAttempts": 0, "innerLoopIterations": null, "breakdownLevel": null, "metrics": null, "stageDurationsSec": {}, "harnessVersion": "0.56.0", "quarantined": [{"taskId": "MAE-456", "deferredKind": "stage-failed"}], "passed": ["MAE-455", "MAE-457"]}
```

---

## 변경 이력

| 날짜 | 변경 내용 |
|---|---|
| 2026-08-23 | 초기 스키마 문서 작성 (MAE-455) |
| 2026-12-17 | v2 — `schemaVersion`·멈춤 필드·질문 개수·비용 필드·`retryable` 추가, 질문 대기 상태를 `awaiting_answers`로 통합, 지표 정의 (v0.94.0) |
