---
name: greenlight-loop
description: "Drain the initialized Jira task queue in passes around human gates — prep (confirm levels), refine (harvest questions before execution), plan (L2/L3 artifacts → approval wait), build (test-write → impl → verify), sync (PR state → Jira, restack). Triggers: greenlight loop; 루프 실행, 큐 소진."
user-invocable: false
argument-hint: "[prep|refine|plan|build|sync]"
allowed-tools:
  - Read
  - Edit
  - Bash
  - Skill
  - AskUserQuestion
  - EnterWorktree
  - ExitWorktree
---

# greenlight-loop: 사람 게이트 기준 패스

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

**Claude Code 전용**: Workflow·sub-agent·EnterWorktree가 필요하다. 이 도구가 없는 harness(Codex 등)에서 호출되면 아무것도 바꾸지 말고 "loop는 Claude Code 전용입니다. 태스크마다 `$greenlight-auto <TASK-ID>`를 쓰거나 단계 스킬을 단계마다 새 세션에서 실행하세요(start → approach → test-write → impl → verify → pr)."라고 안내하고 멈춘다.

## Overview

init된 태스크 큐를 **사람 게이트 단위의 패스**로 돈다. `auto`가 한 태스크 안에서 다음 게이트까지 가는 것이라면, `loop`는 큐 전체를 같은 게이트까지 밀어 두고 사람이 할 일을 한 번에 모아 보여 준다.

| 패스 | 대상 | 하는 일 |
|---|---|---|
| `prep` | 등급 없는 태스크 | 등급을 표로 제안하고 한 번에 확정 |
| `refine` | L2·L3 중 approach 전이고 질문을 아직 모으지 않은 태스크 | 질문을 한 번에 모아 받는다(`greenlight-refine`). 답이 남은 태스크는 plan 패스에서 auto가 sub-agent 없이 건너뛴다 |
| `plan` | L2·L3 중 plan 승인 전 | 태스크마다 auto(approach까지) → 승인 대기. 승인자가 본인이면 구현 준비됨이 되고 build 패스가 이어 간다 (L1은 건너뜀) |
| `build` | L1 + plan 승인된 L2·L3, Jira나 PR에 수정 요청(`FIX`)이 있거나 남은 경고를 묻는 중인 태스크 | 태스크마다 auto → 리뷰 요청 준비됨 |
| `sync` | PR이 있는 태스크 | PR 상태 → Jira 반영(검토 중·완료), stacked 브랜치 재정렬 |

인자 없이 부르면 `prep → sync → refine → plan → build` 순서로 모두 돈다. 패스 이름을 주면 그 패스만 돈다.

- 에이전트 코드는 PR로만 들어간다. 로컬 병합, draft 해제, 머지는 하지 않는다(SD-COM-AUT-005, ROL-005).
- **태스크-로컬 실패는 격리하고 계속, 시스템 실패만 전체 중단**(Step 6). 설계: `tasks/loop-quarantine-design.md`, `tasks/sdlc-alignment-design.md` §9.
- 재진입 가능: 큐와 각 태스크 위치는 매번 context·Jira·GitHub에서 다시 계산한다.
- **오케스트레이터는 가볍게.** context 읽기, Skill 호출, git·gh 명령, 판정만 한다. 산출물 본문을 컨텍스트로 가져오지 않는다.

## Step 1: 큐 로드

1. cwd의 `.greenlight-context.json`을 `context-update.py --show`로 읽는다. `tasks[]`가 없으면(worktree-local) `repoRoot`로 `<repoRoot>/.greenlight-context.json`을 다시 `--show`로 읽는다. `REPO_ROOT`와 aggregate **절대 경로**를 여기서 확정한다 — 이후 모든 aggregate Read/Edit은 이 경로로 한다.
2. aggregate가 없거나 `tasks[]`가 비면 중단: `❌ Loop 실행 불가: init된 태스크 큐가 없습니다. 먼저 /greenlight init [count|ISSUE-KEY]로 작업 환경을 세팅하세요.`
3. (6번을 먼저 한 뒤) `deferred`/`deferredKind`/`deferredReason`이 남아 있으면 셋 다 지운다(Edit) — 새 run은 보류 태스크를 재시도한다.
4. 큐 = `tasks[]` 중 Done이 아닌 태스크, 배열 순서(init이 priority 순으로 기록).
5. 스크립트 경로를 1회 해석한다: `Read skills/_shared/script-lookup.md`의 Batch Lookup으로 `pms-cli.py sdlc-gate.py context-update.py append-run-log.py auto-run.py`. 같은 Bash에서 `echo "HEADLESS=${GREENLIGHT_HEADLESS:-${JIRA_TASK_HEADLESS:-}}"`를 함께 실행한다.
6. aggregate를 고치기 전에 context 파일에 남은 API 키를 키 파일로 옮긴다(에이전트가 이 파일을 직접 읽고 고치므로): `python3 "<scripts>/pms-cli.py" config split-key`.

**무인 실행**(`GREENLIGHT_HEADLESS=1`): `AskUserQuestion`을 부르지 않는다. prep은 라벨이 있는 태스크만 기록하고 나머지는 "등급 확정 대기"로 넘기며, Step 8의 "질문 모아 묻기"도 하지 않는다. 질문은 refine과 auto가 Jira에 올린다.

```
🔁 Loop: <N>개 태스크 — 패스: <prep → sync → refine → plan → build | 지정 패스>
```

## Step 2: prep — 등급 일괄 확정

`level`이 없는 태스크만 대상이다. 이슈 라벨에 `sdlc-L*`가 이미 있으면 context에만 기록한다.

1. 태스크마다 `pms-cli.py get <KEY>`로 요약·설명·AC를 읽고 `skills/_shared/sdlc-level.md`의 판정 질문으로 제안한다.
2. 한 표로 보여 준다: `KEY | 요약 | 제안 등급 | 위험 신호 | 근거 한 줄`.
3. `AskUserQuestion`(없으면 텍스트)으로 "제안대로 확정 / 일부 수정 / 건너뜀"을 받는다. 수정은 `KEY=L2` 형식으로 받는다.
4. 확정된 태스크마다 `sdlc-level.md` "기록"(라벨·코멘트·`--patch` — worktree-local과 aggregate 둘 다)을 한다. 확정 안 된 태스크는 이번 run의 plan·build에서 빠지고 리포트 "등급 확정 대기"에 남는다.

## Step 3: sync — PR 상태 반영과 재정렬

PR이 있을 수 있는 태스크(`completedSteps`에 `approach` 또는 `impl`)마다 worktree에서:

```bash
cd "<worktreePath>" && python3 "<sdlc-gate.py>" pr-state <KEY>
```

| state | 할 일 |
|---|---|
| merged | `Skill({ skill: "greenlight:greenlight-done", args: "<KEY>" })` — 머지 커밋 코멘트, 완료 전이, aggregate에서 제거 |
| ready + `pr` 미기록 | `Skill({ skill: "greenlight:greenlight-pr", args: "<KEY>" })` — Jira 검토 중 전이 |
| draft·ready(기록됨) | 변화 없음 |
| draft·ready + `mergeable: "CONFLICTING"` (`stackedOn` 없음) | 격리 `base-conflict` — 앞서 머지된 PR과 충돌. 사람이 해결을 지시하면 `skills/_shared/base-conflict.md` (rebase → 역할별 해결 → 재검증). 위 행의 처리(pr 기록 등)는 그대로 한다 |
| merged_to_stack | 앞 태스크 브랜치로만 머지됨 — 완료하지 않고 리포트에 한 줄 남긴다 |
| closed | 격리 `pr-closed` |

출력의 `fixRequests`가 1 이상이면 Jira나 PR에 사람이 남긴 수정 요청이 있다. build 대상으로 기억한다(이번 run에 build가 없으면 리포트 "수정 요청 있음"). `fixIgnored`는 권한이 없는 사람의 요청이다. 리포트에 작성자와 URL을 한 줄로 남긴다.

`mergeable`이 `UNKNOWN`이면 GitHub가 아직 계산 중이다 — 이번 run에서는 판단하지 않는다.

이어서 **stacked 재정렬**: context `stackedOn`이 있는 태스크마다 앞 태스크 PR(`stackedOn.key`)의 `pr-state`가 `merged`면 (rebase merge는 앞 커밋 SHA를 바꾸므로 분기 시점에 기록해 둔 `stackedOn.sha`가 기준이다):

```bash
git -C "<worktreePath>" fetch origin <base>
git -C "<worktreePath>" rebase --onto origin/<base> <stackedOn.sha> feature/<KEY>
git -C "<worktreePath>" push --force-with-lease origin feature/<KEY>
gh pr edit feature/<KEY> --base <base>
python3 "<context-update.py>" <KEY> - - "<worktree ctx>" "<aggregate>" --patch '{"stackedOn":null}'
```

재정렬로 커밋 SHA가 바뀌므로 context `testWrite.commit`도 `git log --format=%h --grep='^test(<KEY>)' origin/<base>..feature/<KEY> | tail -1`로 다시 기록한다.

worktree에 커밋하지 않은 변경이 있으면 이번 run에서는 재정렬하지 않고 리포트에 한 줄 남긴다(질문을 기다리며 멈춘 태스크일 수 있다). rebase가 충돌하면 `git -C "<worktreePath>" rebase --abort 2>/dev/null || true` 후 격리 `restack-conflict`. 앞 PR이 아직 열려 있으면 그대로 둔다.

## Step 3.5: refine — 실행 전 질문

대상: `level`이 L2·L3이고 `completedSteps`에 `approach`가 없고 worktree context에 `refinedAt`도 `questions`도 없는 태스크. 대상 KEY를 모아 `Skill({ skill: "greenlight:greenlight-refine", args: "<KEY> <KEY> ..." })`를 한 번 부른다. 이미 질문이 있는 태스크 가운데 Jira로 물은 것이 있으면 이어서 `args: "--pull <KEY>..."`로 답을 반영한다. refine의 요약 표는 Step 8 리포트의 "질문 답변 대기"에 합친다.

## Step 4: plan — 산출물과 승인 요청

대상: `level`이 L2·L3이고 `completedSteps`에 `approach`가 없거나, L3로 intent·spec 단계에 있는 태스크(context로는 구분이 안 되므로 `approach` 미기록 L2·L3 전부).

태스크마다 Step 7의 **실행 절차**로 auto를 부르되 `--stop-after approach`를 붙인다. 구현은 build 패스가 base를 맞춘 뒤에 한다. 기대 결과는 `awaiting_approval`이나 `plan_ready`다(그 외 status는 Step 7 표로 처리). 이 패스는 독립·의존 구분 없이 산출물만 쓴다 — 산출물은 문서라 base와 충돌하지 않는다.

## Step 5: build — 구현과 검증

대상: L1(`verify` 미기록) + `approach`가 기록된 L2·L3 중 승인된 태스크. 승인은 auto 전에 main 세션에서 확인해 헛도는 sub-agent를 줄인다:

```bash
cd "<worktreePath>" && python3 "<sdlc-gate.py>" check <KEY> plan   # exit 0만 대상, 1은 리포트 "plan 승인 대기", 2는 격리 gate-error
```
context에 `planApproval`이 이미 있으면 확인을 건너뛴다.

`verify`가 기록된 태스크도 `fixRequests`가 1 이상이거나, worktree context `questions`에 `artifact`가 `verify-warnings`이고 `appliedAt`이 없는 항목(남은 경고를 고칠지 묻는 질문)이 있으면 대상이다. 승인 확인과 5-b 없이 5-c로 간다(sync를 돌지 않았으면 `impl`이 기록된 태스크마다 `pr-state`를 먼저 확인한다). 수정 요청은 auto가 PR에서 직접 읽으므로 내용을 옮기지 않는다.

### 5-a. 순서와 의존

큐 안에서 Jira `is blocked by`가 큐의 다른 태스크를 가리키면 의존 태스크다(`pms-cli.py get <KEY> --fields issuelinks`). 앞 태스크를 먼저 처리하도록 순서를 바꾼다. 앞 태스크가 이번 run에서 격리되면 의존 태스크도 격리 `predecessor-deferred`.

### 5-b. base 맞추기 (auto 전에)

태스크마다 실행한다. 큐의 앞 태스크에 의존하고 그 PR이 아직 열려 있을 때만 `--stack-on <앞 KEY>`를 붙인다.
```bash
python3 "<auto-run.py>" sync-base <KEY> --ctx "<worktree ctx>" --base <base> [--stack-on <앞 KEY>]
```

| `status` | 할 일 |
|---|---|
| `synced` | `--stack-on`이었고 PR이 이미 있으면 `gh pr edit feature/<KEY> --base feature/<앞 KEY>`. 그다음 5-c로 |
| `skipped` | 5-c로 (브랜치를 옮기지 않았으므로 PR base도 그대로 둔다) |
| `conflict`·`diverged` | 격리 `restack-conflict` (사유는 `reason`) |
| `already_running` | 리포트 "실행 중", 다음 태스크로 |
| `error` | 시스템 실패 판정(Step 6) → 아니면 격리 `stage-failed` |

### 5-c. auto

Step 7의 실행 절차로 auto를 부른다. 기대 결과는 `completed`(리뷰 요청 준비됨)다.

## Step 6: 격리와 시스템 실패

**격리**: EnterWorktree 상태면 먼저 `ExitWorktree({ action: "keep" })`. aggregate 해당 항목에 Edit:
```json
"deferred": true,
"deferredKind": "<scope-shortfall | gate-exhausted | stage-failed | gate-error | restack-conflict | base-conflict | predecessor-deferred | pr-closed>",
"deferredReason": "<한 줄 — auto/git/gh 출력 기반 실제 사유>"
```
worktree 작업 트리와 Jira는 건드리지 않는다. 같은 run 안에서 재시도하지 않는다. 출력: `⛔ <KEY> 격리 [<kind>]: <사유> — 다음 태스크로 계속합니다.`

**시스템 실패** — 아래면 전체 중단하고 보고한다(아니면 격리):
1. 서로 다른 태스크가 같은 `failedStage`로 연속 2건 실패.
2. 인프라 시그니처: HTTP 401/403·`Unauthorized`·`authentication`, `gh auth` 실패, base 브랜치 fetch·상태 복구 실패. 목록은 보수적으로 짧게 유지한다.

```
❌ Loop 중단 (시스템 실패 의심): <근거>
마지막 실패: <KEY> — <사유>
이번 run 결과: <패스별 처리 목록> / 격리: <목록> / 남은 큐: <목록>
원인을 해결한 뒤 /greenlight loop를 재실행하세요.
```

## Step 7: auto 실행 절차 (plan·build 공통)

1. **세션 cwd를 worktree로**: Bash `cd`가 아니라 `EnterWorktree({ path: "<worktreePath>" })`. auto launcher의 Read와 Workflow stage agent는 세션 cwd를 본다. EnterWorktree 안에서는 auto 호출과 단순 명령만 하고, git 재정렬·aggregate Edit은 `ExitWorktree({ action: "keep" })`로 main에 돌아와서 한다.
2. `Skill({ skill: "greenlight:greenlight-auto", args: "<KEY> --no-ask" })`(plan 패스는 ` --stop-after approach`를 덧붙인다) — 등급이 있고 `--no-ask`라 auto는 묻지 않는다. 질문은 Step 8에서 태스크를 모아 한 번에 묻는다.
3. `auto-run.py`가 출력한 `result`의 `status`/`failedStage`/`reason`으로 결과를 판정한다. EnterWorktree 격리 안에서는 메인 레포 경로에 쓰는 run-log 기록이 막힐 수 있으므로, 출력의 `runLog`가 `false`면 4에서 main에 돌아온 뒤 같은 `result`로 `append-run-log.py <KEY> - "<worktree ctx>" "<REPO_ROOT>/docs/run-log"`를 대신 실행한다.

| auto status | 처리 |
|---|---|
| `awaiting_approval` | 리포트 "plan 승인 대기" |
| `plan_ready` | build 패스로 넘긴다. 이번 run에 build가 없으면 리포트 "구현 준비됨" |
| `awaiting_answers` | 리포트 "질문 답변 대기" (격리하지 않는다 — 사람 게이트) |
| `already_running` | 리포트 "실행 중" — 다른 실행이 끝내게 두고 다음 태스크로 간다 (격리하지 않는다) |
| `completed` | 리포트 "draft 해제 대기". 이미 draft가 풀린 PR이면 "수정 반영됨" |
| `level_unconfirmed` | 리포트 "등급 확정 대기" |
| `handed_over` | 격리 `gate-exhausted` (검증 미통과 질문에 작업 담당자가 직접 보겠다고 답함) |
| `aborted` + `retryable: true` | 격리하지 않고 한 번만 다시 부른다. 또 `retryable`로 끝나면 사용량 한도나 서버 장애로 보고 전체 중단(Step 6) |
| `aborted` (그 밖) | 시스템 실패 판정 → 아니면 격리 `stage-failed` |

4. `ExitWorktree({ action: "keep" })`로 main에 돌아온다.

## Step 8: 사람 할 일 리포트

모든 패스가 같은 형식으로 끝낸다(EnterWorktree 상태면 먼저 복귀). 빈 칸은 생략한다.

```
─────────────────────────────────────────
🔁 Loop 완료 — <돈 패스>
─────────────────────────────────────────
1. 등급 확정 대기
   <KEY>  <요약> — /greenlight start <KEY> 또는 loop prep
2. plan 승인 대기
   <KEY>  <PR URL> — 승인자 @<login>: PR에 `APPROVE <name> <SHA>` (실제 값: auto의 승인 대기와 같은 방법으로 채운다)
3. draft 해제 대기 (리뷰 요청 준비됨)
   <KEY>  <PR URL> — AC <n>/<n> 충족. 확인 후 `gh pr ready <번호>`, 고칠 것은 Jira 코멘트나 PR에 `FIX <고칠 것>`
   <KEY>  <PR URL> — stacked on <앞 KEY>
4. 질문 답변 대기
   <KEY>  <Q-NN> <질문 요지> (<stage 또는 산출물>) — <이 세션에서 답하기 | Jira 코멘트 URL>
5. 구현 준비됨 (plan 패스만 돌았을 때)
   <KEY>  — /greenlight loop build
6. 실행 중 (다른 실행이 돌리고 있음)
   <KEY>
7. 수정 반영됨 / 수정 요청 있음 (리뷰 중인 PR)
   <KEY>  <PR URL> — <다시 리뷰해 주세요 | /greenlight loop build>
8. 격리
   <KEY>  [<kind>] <사유> — 권장: <아래 표>

sync 결과: 완료 <KEY...> / 검토 중 <KEY...> / 재정렬 <KEY...>
─────────────────────────────────────────
```

**질문 모아 묻기** (무인 실행이면 건너뛴다): "질문 답변 대기"에 `via`가 `session`이고 답 없는 질문이 있으면 리포트 뒤에 태스크를 가리지 않고 모아 `AskUserQuestion`으로 묻는다(호출당 4문항, 질문 앞에 `[<KEY>]`). 답마다 그 태스크 worktree context에 `--questions '{"id":"<Q-NN>","answer":{"choice":"…","note":"…","source":"session"}}'`로 기록하고, 다 받으면 "`/greenlight loop`를 다시 실행하면 답한 태스크가 멈춘 단계부터 이어 갑니다"로 끝낸다.

| kind | 권장 |
|---|---|
| scope-shortfall | 계획 수정 후 재승인, 직접 보완 후 `/greenlight verify`, 또는 미충족 범위를 새 이슈로 |
| gate-exhausted | `work/<KEY>/evidence/verification.md` 확인 → Jira 코멘트나 PR에 `FIX <고칠 것>`을 남기고 loop 재실행, 또는 worktree에서 직접 수정 → `/greenlight verify` |
| stage-failed | 실패 단계부터 직접: `/greenlight <단계> <KEY>` |
| gate-error | `sdlc-gate.py check` 오류 확인(AGENTS.md 승인자 표, gh 로그인) |
| restack-conflict | worktree에서 rebase 충돌 해결(원격에만 있는 커밋이 사유면 내용을 확인해 합치기) 후 loop 재실행 |
| base-conflict | 앞서 머지된 PR과 충돌 — "충돌 해결해줘"로 `skills/_shared/base-conflict.md` 절차(rebase → 역할별 해결 → 재검증) |
| predecessor-deferred | 앞 태스크 격리 사유부터 해결 |
| pr-closed | PR이 머지 없이 닫힘 — 이슈를 정리하거나 새 PR |

### run-log 기록 (non-blocking)

REPO_ROOT에서 Bash 1회:
```bash
printf '%s' '{"status":"loop-run","passes":[<돈 패스>],"passed":[<completed KEY>],"awaiting":[<승인 대기 KEY>],"quarantined":[{"taskId":"<KEY>","deferredKind":"<kind>"}]}' \
  | python3 "<append-run-log.py>" - - - "<REPO_ROOT>/docs/run-log" --kind=loop-run
```
