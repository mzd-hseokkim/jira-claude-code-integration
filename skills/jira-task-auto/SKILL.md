---
name: jira-task-auto
description: "Auto-run a Jira task up to the next human gate — L2/L3 stop at plan approval when the approver is someone else, then test-write → impl → verify stops at 'ready for review'. Triggers: jira-task auto, auto run; 자동 실행, 전체 워크플로 자동."
user-invocable: false
argument-hint: "<TASK-ID> [--no-ask] [--stop-after approach]"
allowed-tools:
  - Read
  - Bash
  - Workflow
  - AskUserQuestion
---

# jira-task-auto: 다음 사람 게이트까지 자동 진행

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

**Codex 등 Workflow 도구가 없는 harness**: Step 1~2(등급은 텍스트로 묻는다)까지만 하고 Step 3 이후는 하지 않는다. 대신 worktree 터미널에서 runner를 실행하라고 안내하고 멈춘다 — runner가 같은 `auto-run.py`와 `auto.workflow.js`로 단계마다 새 `codex exec` 세션을 돌리고 결과 렌더링·run-log까지 한다(설계: `tasks/harness-adapter-design.md` §6):
```
cd <worktreePath>
node "<scriptsDir>/auto-codex.js" <TASK-ID>
```
보호 hook을 `/hooks`에서 trust하지 않았으면 `--bypass-hook-trust`를 붙여야 테스트 보호가 동작한다고 함께 알린다.

## Overview

`scripts/auto.workflow.js`를 Workflow로 실행하는 thin launcher다. 단계 순서·게이트·triage·fix loop는 이 스크립트가, 실행 잠금·Jira 답 반영·질문 게시·run-log는 `scripts/auto-run.py`가 정한다. 이 스킬은 등급 확정, 세션에서 묻기, 호출, 결과 렌더링만 한다.

| 시작 상태 | 스크립트가 하는 일 | 멈추는 곳 |
|---|---|---|
| L1 | start → test-write → impl → verify(+fix) | 리뷰 요청 준비됨 |
| L2·L3, 산출물 전 또는 승인 전 | start → approach | 승인자가 다른 사람이면 승인 대기 (draft PR). 본인이면 질문에만 답하고 아래 행으로 이어간다 |
| L2·L3, plan 승인됨 | test-write(승인 확인) → impl → verify(+fix) | 리뷰 요청 준비됨 |

어느 단계든 사람 확인이 필요하면 질문을 남기고 답변 대기로 멈춘다. 답이 오면 그 단계부터 이어 간다. `--no-ask`(loop가 붙인다)면 launcher도 묻지 않고 반환한다 — loop가 여러 태스크의 질문을 모아 한 번에 묻는다.

- 단계마다 새 sub-agent라 test-write / impl / verify는 서로 다른 컨텍스트다. 모델: start haiku / approach opus / test-write·impl·fix sonnet / verify opus(L1 sonnet).
- draft 해제·머지·done은 포함하지 않는다(사람 몫, 외부 공개 행위).
- 설계: `tasks/sdlc-alignment-design.md` §8, triage 근거: `skills/jira-task-auto/refs/review-wrapper.md`.

> Workflow 도구 호출은 이 스킬의 지시에 의한 것으로, 사용자가 `/jira-task auto`(또는 loop)를 실행한 것이 곧 옵트인이다.

## Step 1: 스크립트와 실행 방식

`skills/_shared/script-lookup.md`를 Read하고 Batch Lookup으로 `auto.workflow.js auto-run.py`를 찾는다. 같은 Bash에서 `echo "HEADLESS=${JIRA_TASK_HEADLESS:-}"`를 함께 실행한다. `NOT_FOUND`면 중단: `❌ Auto 실행 불가: 플러그인 스크립트를 찾지 못했습니다. 플러그인 설치 상태를 확인하세요.`

**묻지 않는 실행**: 인자에 `--no-ask`가 있거나 `JIRA_TASK_HEADLESS`가 `1`이면 이 스킬은 사람에게 묻지 않는다.

## Step 2: 등급 확정 (main 세션)

sub-agent는 사용자에게 물을 수 없으므로 등급은 여기서 정한다. cwd(worktree)의 `.jira-context.json`을 Read해 `level`이 있거나 `cachedIssue.labels`에 `sdlc-L*`가 있으면 건너뛴다. 묻지 않는 실행이어도 건너뛴다(Step 3이 `level_unconfirmed`로 끝낸다). 없으면 `skills/_shared/sdlc-level.md`대로 판정·확정·기록(라벨·코멘트·`--patch level/riskSignals`)한다. 사용자가 확정하지 않으면 멈춘다.

## Step 3: 실행 준비

```bash
python3 "<scriptsDir>/auto-run.py" begin <TASK-ID> [--no-ask] [--stop-after approach] [--fix "<고칠 것 한 줄>"]...
```
`--no-ask`와 `--stop-after`는 이 스킬이 인자로 받았을 때 그대로 넘긴다. `--fix`는 검증 뒤 수정 요청일 때만 붙인다(Step 5 `completed`). 출력의 `notes`는 사용자에게 그대로 보여 준다. exit 2면 오류 메시지를 보여 주고 멈춘다.

| 출력 | 할 일 |
|---|---|
| `ready: true` | `args`와 `token`을 들고 Step 4로 |
| `ask`가 있음 | 그 질문을 `AskUserQuestion`으로 한 번에 묻는다(`text`·`options` 그대로, 첫 선택지가 제안, `class`는 질문 끝에 괄호로). 답마다 아래 명령으로 기록하고 `begin`을 다시 실행한다 |
| `result`가 있음 | 실행하지 않는다. 기록까지 끝났으므로 Step 5의 렌더링만 한다 |

```bash
python3 "<scriptsDir>/jira-context-update.py" <TASK-ID> - - ".jira-context.json" --questions '{"id":"<Q-NN>","answer":{"choice":"<고른 선택지>","note":"<덧붙인 말>","source":"session"}}'
```

## Step 4: 실행

```
🚀 Auto 모드: <TASK-ID> (<level>)
완료된 단계: <completedSteps 또는 "없음">
다음 사람 게이트까지 진행합니다.
```

`Workflow({ scriptPath: "<auto.workflow.js 절대 경로>", args: <begin 출력의 args 그대로> })`를 호출하고 완료 notification을 기다린다. 결과를 예단하지 않는다.

끝나면 반환 객체를 그대로 넘겨 마무리한다. 실패·중단이어도 빠뜨리지 않는다 — 잠금이 여기서 풀린다. 반환 객체가 없으면 빈 입력으로 실행한다.
```bash
python3 "<scriptsDir>/auto-run.py" end <TASK-ID> --token <token> <<'JSON'
<Workflow 반환 객체 JSON 그대로>
JSON
```
출력 `result`(결정 요청과, 테스트 작성 세션의 판정 뒤에도 남은 테스트 이견은 질문으로 바뀌어 `awaiting_answers`가 된다), `open`(답 없는 질문), `approveLine`, `notes`로 Step 5를 한다. `runLog`가 `false`면 경고 한 줄만 남긴다(loop가 부른 경우 loop가 대신 기록한다).

`scriptPath must be a script path this tool returned, or a file you can already read …`로 거부되면 플러그인 경로가 워킹 디렉터리에 없는 것이다. 등록하고 `{"status":"aborted","reason":"Workflow 경로 거부"}`로 `end`를 실행한 뒤 중단한다(재시도하지 않는다 — settings는 세션 시작 시 읽힌다):

```bash
python3 "<scriptsDir>/ensure-workflow-dir.py"
```
```
❌ Auto 실행 불가: 플러그인 경로가 워킹 디렉터리에 없어 Workflow 도구가 거부했습니다.
settings.json에 등록했습니다 — 새 세션부터 자동 적용됩니다.
지금 세션에서 이어서 하려면: /add-dir <출력의 dir> 실행 후 `/jira-task auto <TASK-ID>` 재실행.
```

## Step 5: 결과 렌더링

공통: 값은 `result`에서 가져온다.

**`completed`** — 리뷰 요청 준비됨:
```
✅ 리뷰 요청 준비됨 — <TASK-ID>
- ⚠ 이슈 재현은 사람이 확인해야 합니다 — verification.md "직접 확인할 것" 첫 줄   ← metrics.issueResolved가 unverified일 때만
- 수용 조건: <metrics.acMet>/<metrics.acTotal> 충족 (미확인 <acUnverified>)
- fix loop: <fixAttempts>회
- PR: <prUrl> (draft)

고칠 것이 있으면 Jira 이슈 코멘트나 PR의 해당 코드 줄에 `FIX <고칠 것>`을 남기고 다시 실행하세요. 여기서 말해도 됩니다.
diff와 검증 결과를 직접 확인한 뒤 `gh pr ready <번호>`로 리뷰를 요청하세요. 머지는 코드 오너가 합니다.
머지 뒤: `/jira-task done <TASK-ID>` (loop라면 `loop sync`)
```
**검증 뒤 수정 요청**: 사람이 Jira 이슈 코멘트나 PR에 `FIX <고칠 것>`을 남기면 `begin`이 읽어 온다. 이 세션에서 말해도 된다. 사용자가 결과를 보고 무언가를 고치라고 하면(Warning 처리 포함) 이 세션이 코드를 고치지 않는다 — 검증한 코드와 PR의 코드가 달라지고 역할 분리가 깨진다. 고칠 것을 `파일:라인 — 무엇을` 한 줄씩 `--fix`로 넘겨 Step 3부터 다시 실행한다. 중간에 멈춰도 요청은 context에 남아 다음 실행이 이어 간다. 스크립트가 직전 검증 기록을 지우고 수정 sub-agent → 재검증 sub-agent 순서로 돌린다. 테스트를 더하거나 고쳐야 하는 요청이면 `/jira-task test-write <TASK-ID>`부터라고 알린다.

**`awaiting_approval`**:
```
⏸ 승인 대기 — <TASK-ID> (<artifact>)
- PR: <prUrl> (draft)
- <gateDetail가 있으면: 승인 확인 결과 — <gateDetail>>

승인자가 PR에 아래 한 줄을 코멘트로 남기면 `/jira-task auto <TASK-ID>`로 이어서 진행합니다.

    <approveLine>
```

**`awaiting_answers`** — `<stage>` 단계가 사람의 답을 기다린다. 답할 사람이 다른 사람이거나 무인 실행이면 질문은 이미 Jira에 올라가 있다.
- 대화 세션이고 묻지 않는 실행이 아니며 `open`에 `via`가 `jira`가 아닌 질문이 있으면 Step 3의 `ask`처럼 묻고 기록한 뒤 Step 3부터 다시 실행한다. 멈춘 단계부터 이어 간다.
- 아니면 출력한다:
```
⏸ 답변 대기 — <TASK-ID> (<stage> 단계)
- <Q-NN>. <질문> (<class>) — 1. <선택지>(제안) / 2. <선택지> …
- 답할 곳: <이 세션 | Jira 코멘트 URL>
- PR: <prUrl 또는 "아직 없음">

답이 기록되면 `/jira-task auto <TASK-ID>`가 <stage> 단계부터 이어 갑니다.
```

**`plan_ready`** (`--stop-after approach`일 때): `✅ 구현 준비됨 — <TASK-ID>. 계획까지 끝났습니다. /jira-task auto <TASK-ID>(또는 loop build)로 구현을 시작합니다.`

**`already_running`**:
```
⏸ 이미 실행 중 — <TASK-ID>
<reason>
```
`sameSession`이 `true`인데 이 세션에 돌고 있는 Workflow가 없으면(직전 실행이 중단됨) `begin`에 `--force`를 붙여 다시 실행한다. `false`면 넘겨받지 않는다. 그 실행이 끝났는지 사용자가 확인한 뒤 요청하면 `--force`를 쓴다.

**`level_unconfirmed`**: `⏸ 등급이 확정되지 않아 멈췄습니다. /jira-task start <TASK-ID>로 등급을 확정하세요.`

**`aborted`**:
```
❌ Auto 모드 중단: <failedStage> 단계 실패
원인: <reason>
현재 진행: <completedSteps>
<retryable이 true면: 일시적인 오류로 보입니다. 잠시 뒤 그대로 다시 실행해도 됩니다.>
해결 후 재실행하거나 해당 단계를 직접 실행하세요: /jira-task <단계> <TASK-ID>
```

**`scope_shortfall`**:
```
❌ Auto 모드 중단 (scope shortfall): 미충족 수용 조건 <acUnmet>/<acTotal>, Critical <criticalCount>건<issueResolved가 unresolved면 ", 이슈 미해결"> (기준: 미충족 2건 이상이면서 30% 초과, Critical 3건 이상, 또는 이슈 미해결)
<unmet 목록>
단일 수정으로 메우기 어려운 누락으로 보여 자동 수정을 건너뜁니다. 선택지:
1. 계획을 고친다 — plan.md·spec.md 수정 후 재승인 (수용 조건을 바꾸면 spec도 다시 승인받습니다)
2. 직접 구현을 보완한다 → `/jira-task verify <TASK-ID>`
3. 작업을 나눈다 — 미충족 범위를 새 이슈로
```

**`fix_unconverged`**:
```
❌ Auto 모드 중단: 수정이 lint/typecheck/이 작업의 테스트(직전 검증이 검사 실패면 검사 명령까지)로 수렴하지 않았습니다 (inner loop <innerLoopIterations>회)
마지막 센서 출력: <sensorSummary>
worktree에서 직접 고친 뒤: /jira-task verify <TASK-ID>
```

**`fix_exhausted`**:
```
❌ Auto 모드 중단: 검증을 2회 수정 후에도 통과하지 못했습니다.
미해결: <unmet 목록>
검증 결과: work/<TASK-ID>/evidence/verification.md (L1은 PR 본문)
직접 고친 뒤 다시 실행하거나, 고칠 것을 Jira 이슈 코멘트나 PR에 `FIX <고칠 것>`으로 남기거나 여기서 알려 주시면 수정부터 이어 갑니다. 그냥 다시 실행하면 검증만 한 번 더 합니다.
```

## 재개

`/jira-task auto <TASK-ID>` 재실행이 정본 경로다 — 최신 `completedSteps`로 남은 단계만 진행하고, 승인 대기였다면 test-write가 승인부터 다시 확인한다.
