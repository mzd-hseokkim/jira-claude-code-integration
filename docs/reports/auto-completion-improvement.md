# auto 완주 개선 방향

- 작성일: 2026-12-17
- 대상 버전: jira-integration 0.89.x
- 관련 설계: `tasks/sdlc-alignment-design.md` §8(auto), `skills/jira-task-auto/SKILL.md`, `skills/jira-task-approach/SKILL.md`, `scripts/auto.workflow.js`

## 1. 요약

사람이 "이 작업 진행해"라고 표시한 이슈를 auto가 draft PR 리뷰 요청 직전까지 사람 입력 없이 끝내는 것이 목표다. 지금은 L2·L3 대부분이 approach 단계에서 질문이나 승인을 기다리며 멈춘다.

멈춤의 원인은 질문의 질이 아니라 질문이 나오는 시점과 방식이다.

- 질문은 이슈를 실행할 때 approach에서 처음 나온다. 이슈마다 따로 나오고, L3는 intent·spec·plan마다 다시 나온다.
- approach 뒤 단계(test-write·impl·verify)는 사람에게 물을 길이 없다. 확인이 필요하면 질문이 아니라 중단(`aborted`)으로 끝난다.
- 무인 실행 환경(실행기, agent 전용 계정)에서는 본인 승인 모드가 걸리지 않는다. 그래서 L2는 최소 1번, L3는 최소 3번 사람을 기다린다.
- 어디서 몇 번 멈췄는지 기록이 남지 않는다. run-log는 `awaitingKind`를 저장하지 않는다.

개선 방향은 질문을 없애는 것이 아니다. **질문을 실행 전으로 앞당기고, 여러 이슈의 질문을 모아 한 번에 받고, 실행 중에 생긴 질문은 중단 대신 대기로 받아 답이 오면 이어 간다.** 우선순위는 다음과 같다.

| 순위 | 항목 | 효과 |
|---|---|---|
| P0 | 멈춤 계측 | 개선 효과를 숫자로 판단할 수 있다 |
| P1 | 질문 사전 수확(`refine`)과 Ready 조건 | approach 질문 대기를 실행 전으로 옮긴다 |
| P2 | 질문 분류와 사전 위임 | 막지 않아도 되는 질문을 가정으로 넘긴다 |
| P3 | 후반 단계 질문을 대기로 | 모호함을 만나도 `aborted`로 끝나지 않는다 |
| P4 | 무인 실행 계약 정리 | 외부 실행기가 멈춤 사유를 읽고 자동으로 재개한다 |
| P5 | L3 승인 왕복 축소 | L3의 사람 대기를 3번에서 1~2번으로 줄인다 (표준 변경 필요) |
| P6 | 절차 재검증 | 모델이 혼자 할 수 있게 된 부분의 절차를 걷어 낸다 |

## 2. 목표와 범위

**목표 상태**

1. 사람은 실행 전에 질문에 답하고 이슈를 "진행"으로 표시한다.
2. auto는 approach부터 verify까지 사람 입력 없이 진행한다. 승인자가 다른 사람인 승인 대기는 예외다.
3. 실행 중에 사람의 판단이 필요해지면 질문을 남기고 멈춘다. 답이 오면 멈춘 단계부터 이어 간다.
4. 끝 상태는 `completed`(리뷰 요청 준비됨)다. draft 해제·머지·done은 계속 사람 몫이다.

**하지 않을 것**

- 질문 0건을 목표로 삼지 않는다. 데이터 모델·외부 계약·정책처럼 사람이 정해야 하는 결정은 계속 묻는다.
- 사람의 위임 기록 없이 에이전트가 질문에 답을 정해 spec에 넣는 것을 허용하지 않는다. CLAR-706 개선(`docs/reports/clar-706-improvements.md`)의 규칙을 유지한다.
- 승인·draft 해제·머지를 자동화하지 않는다.

## 3. 현재 구조

### 3.1 흐름

`auto.workflow.js`는 단계 순서를 정해 두고, 단계마다 새 sub-agent에게 해당 스킬을 맡긴다.

| 단계 | 모델 | 멈추는 조건 | 반환 status |
|---|---|---|---|
| start | haiku | 등급 라벨 없음 | `aborted` / `level_unconfirmed` |
| approach (L2·L3) | opus | 질문에 답 없음, 승인자가 다른 사람 | `awaiting_approval` (`awaitingKind: answers \| approval`) |
| test-write | sonnet | plan 미승인, plan을 바꿔야 함, 사용자 확인 필요 | `awaiting_approval` / `awaiting_decision` / `aborted` |
| impl | sonnet | plan을 바꿔야 함, 사용자 확인 필요 | `awaiting_decision` / `aborted` |
| verify + fix | opus(L1 sonnet) + sonnet | 범위 부족, 수정이 수렴하지 않음, 테스트 이견 | `scope_shortfall` / `fix_unconverged` / `fix_exhausted` / `test_dispute` |

### 3.2 멈추는 지점 (코드 근거)

1. **질문은 approach에서만 할 수 있다.**
   - `auto.workflow.js:134`의 `guardHeader`가 모든 단계에 같은 규칙을 넣는다: "사용자에게 질문할 수 없다. 확인이 필요하면 `result=failed`". 예외는 approach Step 2.5뿐이다.
   - 그래서 test-write·impl에서 생긴 모호함은 `runStage`의 `!g.ok`를 거쳐 `abort()`로 끝난다. 다시 시작하려면 사람이 원인을 읽고 해당 단계를 직접 실행해야 한다.
   - 예외는 plan·장부의 "바꾸기"(`decisionNeeded`)뿐이다. 이것만 `awaiting_decision`으로 멈춘다.

2. **질문은 이슈를 실행할 때 처음 나온다.**
   - approach Step 2.5(`skills/jira-task-approach/SKILL.md:76`)가 그 자리에서 질문을 고른다.
   - 질문이 요구사항 문서에 이미 미결로 있었어도 이슈를 실행해야 처음 사람에게 간다.
   - 답 없는 질문은 3건까지만 둘 수 있다(`jira-context-update.py`, `MAX_OPEN_QUESTIONS`). 넘으면 다음 회차로 밀린다.

3. **L3는 산출물마다 approach를 다시 돈다.**
   - `auto.workflow.js:223`의 approach 반복문이 intent → spec → plan을 한 회차에 하나씩 쓴다.
   - 승인자가 다른 사람이면 회차마다 `awaiting_approval`로 끝난다. 그 사이에 질문 대기가 더 끼어든다.

4. **본인 승인 모드는 지금 gh 계정에 달려 있다.**
   - `sdlc-gate.py:312`의 `current_login()`이 승인자 목록에 있어야 `mode: self`가 된다. 질문 경로(`via: session | pr`)도 같은 기준으로 정한다(approach Step 2.5-2).
   - 터미널에서 본인이 돌리면 질문을 세션에서 받고 계속 진행한다.
   - agent 전용 계정으로 도는 무인 실행에서는 항상 `via: pr`이고, 본인 승인도 걸리지 않는다.

5. **멈춘 이유가 기록되지 않는다.**
   - auto는 `artifact`·`awaitingKind`·`gateDetail`을 반환한다.
   - 그런데 `append-run-log.py`의 `build_entry()`는 `awaiting`(loop용 필드)만 저장하고 위 세 필드를 버린다(`append-run-log.py:107`).
   - 외부 실행기는 질문 대기인지 승인 대기인지 run-log만으로 가를 수 없다. 지금은 worktree context의 `questions`를 따로 읽어서 가른다.

### 3.3 관측된 사실

flightdeck 저장소의 L2·L3 이슈 13건(2026-12-14~16)을 보면 다음과 같다.

- spec "결정 사항"에 기록된 결정이 이슈당 4~13건이다. 대부분 5~6건이다. 질문 없이 approach를 통과한 이슈는 거의 없다.
- 질문의 질은 좋았다. ANSP-17의 질문은 로그인 사용자와 Jira 담당자·GitHub 리뷰어를 잇는 방법, 담당 태스크의 범위처럼 에이전트가 정하면 안 되는 제품 결정이었다.
- ANSP-17 Q-01(사용자 ↔ Jira 담당자 대응)은 요구사항 문서에 이미 미결 질문(P2)으로 올라 있었다. 미리 알던 질문이 이슈를 실행할 때까지 미뤄졌다.
- 플러그인 저장소 `docs/run-log/_index.jsonl`에는 기록이 7줄뿐이다(2026-08, v0.52~0.56). flightdeck에는 run-log가 없다. 멈춤 분포를 숫자로 볼 수 없다.

## 4. 원인 정리

| 원인 | 결과 |
|---|---|
| 질문 수확이 산출물 작성과 한 단계에 묶여 있다 | 질문을 미리 받을 수 없어 이슈를 실행할 때마다 멈춘다 |
| 질문이 이슈별로 나뉘어 나온다 | 답할 사람이 이슈마다 따로 응답한다. 응답 시간이 이슈 수에 비례해 늘어난다 |
| 모든 질문이 같은 무게로 실행을 막는다 | 권장안대로 갈 질문도 사람을 기다린다 |
| 후반 단계에는 질문 경로가 없다 | 모호함이 `aborted`로 끝나고 재개가 수동이다 |
| 멈춤 사유가 run-log에 없다 | 무엇을 먼저 고칠지 판단할 근거가 없다 |

## 5. 개선 방향

### P0. 멈춤 계측

다른 개선의 효과를 재기 위해 가장 먼저 한다.

- `append-run-log.py` `build_entry()`에 다음 필드를 더한다.
  - `awaitingKind`, `artifact`, `gateDetail`: auto 반환값을 그대로 옮긴다.
  - `questions`: `{open, answered, byArtifact}` 개수. 질문 본문은 넣지 않는다.
  - `stoppedAt`: 멈춘 단계.
  - `costUsd`, `durationSec`: 단계별 값을 알 수 있으면 단계별로 넣는다.
- `docs/run-log/README.md`의 스키마 표를 같이 고친다. 외부 실행기가 이 스키마를 읽으므로 스키마 버전 필드(`schemaVersion`)를 둔다.
- 질문에 답이 달린 시각을 context `questions[].answeredAt`에 기록한다. 질문 응답 시간을 잴 수 있다.

**보는 지표**

- 완주율: "진행" 표시 이슈 가운데 사람 입력 없이 `completed`에 도달한 비율. 다른 사람의 승인 대기는 빼고 센다.
- 멈춤 사유 분포: `awaitingKind`, `aborted`의 `failedStage`·`reason` 분류.
- 이슈당 질문 수와 질문 응답 시간.
- 권장안 채택률: 사람이 첫 번째(권장) 선택지를 고른 비율. P2의 위임 범위를 정하는 근거가 된다.

### P1. 질문 사전 수확과 Ready 조건

approach에서 질문 고르기(Step 1~2.5)만 떼어 내 실행 전에 돌린다.

**새 동작: `/jira-task refine [KEY...]`, loop의 `refine` 패스**

1. 대상: 등급이 L2·L3로 확정됐고 `questions`가 없는 이슈.
2. 이슈·첨부·요구사항 문서·공통 문서를 읽고(approach Step 1~2와 같다) 질문을 고른다. 산출물을 쓰지 않고, 커밋·push·PR도 만들지 않는다. 읽기 전용이라 여러 이슈를 병렬로 돌려도 된다.
3. 질문은 context `questions`에 기록한다(`artifact: "pre"` 또는 대상 산출물). Jira에도 코멘트 `## Questions Pending`으로 남긴다. 아직 PR이 없으므로 답 받는 곳은 Jira 코멘트다.
4. 답 형식은 승인 줄처럼 기계가 읽을 수 있게 정한다.

   ```text
   ANSWER Q-01 1
   ANSWER Q-02 2 메모: 팀 리뷰 요청은 빼 주세요
   ```

   `jira-cli.py`에 답을 읽어 context에 반영하는 명령(`answers pull <KEY>`)을 더한다. 답한 사람이 그 산출물의 승인자 목록에 있는지 `sdlc-gate.py`의 승인자 판정을 재사용해 확인한다.
5. 세션에서 돌릴 때는 여러 이슈의 질문을 모아 `AskUserQuestion` 한 번(최대 4문항씩)으로 묻는다.

**Ready 조건**

- 답 없는 질문이 남은 L2·L3 이슈는 auto가 approach를 시작하지 않는다. `awaiting_approval`(`awaitingKind: answers`)을 바로 반환한다. sub-agent를 띄우지 않으므로 비용이 들지 않는다.
- refine을 거치지 않은 이슈는 지금처럼 approach에서 질문을 고른다(하위 호환).
- approach는 context에 답이 있는 질문을 다시 고르지 않는다. 답을 spec "결정 사항"에 옮긴다. 결정 기록의 출처는 Jira 답 코멘트 URL이다.

**질문 수 상한**

- refine 단계에는 상한을 두지 않거나 이슈당 6건 정도로 넉넉하게 둔다. 미리 받는 질문은 실행을 막지 않기 때문이다.
- 실행 중 상한(3건)은 유지한다.

### P2. 질문 분류와 사전 위임

질문마다 막는 질문인지 가정으로 넘길 질문인지 표시한다.

| 분류 | 기준 | 처리 |
|---|---|---|
| `blocking` | 위험 신호 ①~⑤에 걸림, 정책서에 없는 업무 규칙, 되돌리기 비싼 선택 | 답이 올 때까지 실행하지 않는다 |
| `defaultable` | 틀려도 리뷰에서 고치기 싸다. 권장안이 분명하다 | 사전 위임이 있으면 권장안으로 진행한다 |

- 질문 항목에 `class: blocking | defaultable`과 `classReason`을 더한다. 분류는 에이전트가 제안하고, 기준표는 `skills/_shared/`에 둔다.
- **사전 위임**은 사람이 남긴 기록으로만 성립한다. 이슈 Jira 코멘트나 "진행" 표시에 `DELEGATE defaultable`을 남긴다. 기록이 없으면 지금처럼 모든 질문을 기다린다.
- 위임으로 정한 답은 context에 `answer.source: "delegated"`로 남긴다. spec "결정 사항"에는 위임 코멘트 URL을 결정 출처로 적는다. 승인 요청과 PR 본문 "에이전트가 정한 것"에 한 줄씩 드러낸다. CLAR-706 규칙("사람이 정할 질문에 에이전트가 답을 정해 넣지 않는다")은 위임 기록이 그 결정의 출처가 되므로 유지된다.
- `sdlc-gate.py lint`의 결정 사항 검사가 `delegated` 출처를 허용하도록 고친다.
- P0의 권장안 채택률이 높은 질문 유형부터 `defaultable` 기준에 넣는다.

### P3. 후반 단계 질문을 대기로

test-write·impl·verify에서 사람 확인이 필요하면 `aborted` 대신 질문을 남기고 멈춘다.

- `guardHeader`의 규칙을 바꾼다: "사람 확인이 필요하면 `jira-context-update.py --questions`로 질문을 기록하고 `result=awaiting_answers`로 반환한다." 질문에는 `artifact`에 단계 이름을, `class`에 분류를 넣는다.
- `STAGE_SCHEMA`의 `result`에 `awaiting_answers`를 더한다. `runStage`는 이 값을 받으면 `{ status: 'awaiting_answers', stage, ...base() }`를 반환한다.
- 재실행 때는 멈춘 단계부터 다시 돈다. `completedSteps`에 그 단계가 없으므로 지금 구조 그대로 된다. 단계 스킬은 시작할 때 context에 답이 달린 해당 단계 질문을 읽어 반영한다.
- plan에 적힌 선택을 바꿔야 하는 경우는 지금처럼 `awaiting_decision`으로 간다. 질문(새로 정할 것)과 결정(정한 것을 바꿀 것)을 구분한다.
- launcher(`skills/jira-task-auto/SKILL.md` Step 5)에 `awaiting_answers` 렌더링을 더한다. 세션이면 `AskUserQuestion`으로 묻고 Step 4를 다시 실행한다. 무인 실행이면 Jira 코멘트로 묻는다.

### P4. 무인 실행 계약 정리

외부 실행기(예: flightdeck 실행기)가 `claude -p "/jira-task auto <KEY>"`로 돌릴 때 필요한 것을 플러그인 쪽에서 계약으로 고정한다.

- **비대화 모드 감지**
  - `AskUserQuestion`을 쓸 수 없는 실행이면 launcher가 묻지 않고 바로 반환한다. 판단은 환경 변수 `JIRA_TASK_HEADLESS=1`이나 `-p` 실행 여부로 한다.
  - 지금도 sub-agent는 묻지 않지만, launcher Step 2(등급 확정)와 Step 5(답 받기)는 묻는 것을 전제로 한다.
- **질문 경로**: 비대화 모드에서는 `via`를 항상 Jira(P1) 또는 PR로 정한다. 답할 사람 계정과 실행 계정이 다르기 때문이다.
- **결과 계약**
  - auto 반환값과 run-log 줄을 외부가 읽는 계약으로 문서화한다(`docs/run-log/README.md`, 스키마 버전 포함).
  - 최소 필드: `status`, `awaitingKind`, `stoppedAt`, `questions` 개수, `prUrl`, `completedSteps`, `costUsd`.
- **재개 신호**
  - 외부 시스템이 재개 시점을 판단할 수 있게 `jira-cli.py answers pull <KEY>`의 출력(`all_answered: true|false`)을 계약에 넣는다.
  - 승인 대기는 지금처럼 `sdlc-gate.py check`의 exit code로 판단한다.
- **실행당 고정비**: 시스템 프롬프트·스킬·플러그인 적재로 실행 한 번에 고정 비용이 든다. flightdeck 실측은 첫 턴 약 2만 4천 토큰, 약 US$0.19였다. Ready가 아닌 이슈에서는 auto가 sub-agent를 띄우기 전에 끝나도록 Ready 확인을 launcher Step 1 직후에 둔다.

### P5. L3 승인 왕복 축소

표준 저장소(`00-ai-native-sdlc-process`)의 변경이 필요하다. 플러그인 단독으로 바꾸지 않고 표준 책임자의 결정을 받는다.

- **안 A: intent·spec 묶음 승인.** 승인자가 둘 다 제품 책임자인 경우가 대부분이다. approach가 intent와 spec을 한 회차에 쓰고 `APPROVE intent·spec <SHA>` 한 줄로 승인받는다. L3 대기가 3번에서 2번으로 준다.
- **안 B: plan 승인 조건부.** 위험 신호가 없는 L3의 plan은 작업 담당자 승인이다. 작업 담당자가 "진행"을 표시했으면 그 표시를 plan 사전 승인으로 본다. 이 경우 L3 대기는 1번이다.
- 두 안 모두 산출물은 그대로 쓰고 승인 횟수만 줄인다. 검증 단계의 독립성(test-write·impl·verify 컨텍스트 분리)은 건드리지 않는다.

### P6. 절차 재검증

모델 능력이 올라가면 예전에 넣은 보완 절차가 비용만 늘린다. 업계 근거는 7절에 있다. 단계마다 "이 절차를 빼면 무엇이 깨지는가"를 P0 데이터로 확인하고 걷어 낸다.

**유지할 것**

- 등급제, 수용 조건, test-write·impl·verify 컨텍스트 분리, `sdlc-gate.py` 형식 검사, hook 강제(`guard-test-files.js` 등), 이슈 해결 판정. 업계가 수렴하는 방향과 같다.

**재검증 후보**

- start 단계를 별도 sub-agent로 둘지. 결정론적 작업이 대부분이라 스크립트로 대신할 수 있는지 본다.
- 스킬 본문 길이. approach 226줄, loop 215줄, start 217줄이다. 예외 처리와 과거 결함 대응 문단을 refs로 빼고 필요할 때만 읽게 한다. 저장소 지침 파일은 짧을수록 낫다는 연구 결과가 있다(7절).
- `guardHeader`의 "호출 비용 규칙" 같은 행동 교정 문구. 최신 모델에서도 필요한지 본다.
- verify의 fix loop 최대 횟수와 모델 배정(verify opus, fix sonnet). 비용 대비 효과를 본다.

## 6. 진행 순서

| 단계 | 작업 | 바뀌는 파일 | 완료 기준 |
|---|---|---|---|
| 1 | P0 계측 | `scripts/append-run-log.py`, `docs/run-log/README.md`, `scripts/jira-context-update.py`(`answeredAt`) | auto 반환값의 대기 종류와 질문 수가 run-log에 남는다 |
| 2 | P3 후반 단계 질문 | `scripts/auto.workflow.js`(`guardHeader`·스키마·`runStage`), `skills/jira-task-auto/SKILL.md` Step 5, 단계 스킬의 답 반영 | test-write·impl에서 확인이 필요할 때 `awaiting_answers`로 멈추고 재실행하면 그 단계부터 진행한다 |
| 3 | P1 refine과 Ready | `skills/jira-task-refine/SKILL.md`(신규), `skills/jira-task-loop/SKILL.md`(refine 패스), `scripts/jira-cli.py`(`answers pull`), approach Step 2.5, auto launcher Step 1 | 답 없는 질문이 있는 이슈에서 auto가 sub-agent 없이 끝난다. refine에서 받은 답이 spec 결정 사항에 옮겨진다 |
| 4 | P4 무인 실행 계약 | auto launcher, `docs/run-log/README.md`, `skills/_shared/conventions.md`(headless 행) | `claude -p`로 돌린 auto가 묻지 않고 계약 필드를 남긴다 |
| 5 | P2 분류와 위임 | `skills/_shared/question-class.md`(신규), approach·refine, `scripts/sdlc-gate.py`(lint) | 위임 기록이 있으면 `defaultable` 질문이 권장안으로 진행되고 PR에 드러난다 |
| 6 | P5 | 표준 저장소 결정 후 | — |
| 7 | P6 | P0 데이터 2~4주 분량 축적 후 | — |

단계 1~2는 기존 동작을 바꾸지 않고 더하는 변경이라 먼저 한다. 3단계부터는 approach의 동작이 바뀌므로 `hooks/scripts/phase-gate.scenarios.test.js`에 시나리오를 더한다: refine → 답 → auto 완주, 답 없음 → 즉시 반환.

## 7. 업계 근거

규격화된 절차(명세 → 계획 → 테스트 → 구현 → 검증, 단계별 승인, 저장소 지침 파일)에 대한 2025~2026년 흐름을 정리했다. 일부는 2차 출처라 원문을 확인하지 못했다.

**유지·강화되는 것**

- **완료 정의와 독립 검증.** Anthropic의 장기 실행 하네스 글은 모델이 좋아지며 구조를 걷어 내면서도 계획 agent와 평가 agent는 남겼다("Harness design for long-running apps", 2026-03-24). Kiro는 명세를 속성 기반 테스트로 바꿔 검증하는 쪽으로 진화했다(kiro.dev, 2026-08).
- **되돌릴 수 없는 일에 거는 사람 게이트.** GitHub Copilot coding agent는 agent가 PR을 승인·머지할 수 없게 제품 구조로 막는다.
- **조직 규율.** DORA 2025는 AI를 "증폭기"로 본다. 작은 배치, 규율 있는 리뷰, 일관된 표준이 효과의 전제다.
- **작업 크기에 따른 차등.** 작은 작업에 명세 절차는 과잉이라는 지적(Böckeler, martinfowler.com, 2025-10)에 등급제가 답한다.

**덜어 내는 것**

- **모든 단계의 문서 묶음과 승인.**
  - "markdown 리뷰보다 코드 리뷰가 낫다"는 지적이 있다(Böckeler).
  - Thoughtworks Radar는 Spec Kit을 쓴 팀이 지시가 부풀어 context rot을 겪었다고 보고했다(2026-04).
  - Radar Vol.35는 "human-in-the-loop theater"에 주의를 붙였다고 한다. 2차 출처다.
- **긴 지침 파일.**
  - 컨텍스트 파일은 성공률을 높이지 못하고 추론 비용을 20% 넘게 늘렸다(ETH, arXiv 2602.11988, ICLR 2026).
  - OpenAI는 AGENTS.md를 약 100줄의 목차로 둔다("Harness engineering", 2026-02-11).
  - Claude Code 문서는 예외 없는 규칙을 지침이 아니라 hook으로 강제하라고 권한다.
- **모델 약점을 메우던 절차.** "모델이 못 하는 것에 대한 가정은 능력이 오를 때마다 재검증해야 한다"(Claude Platform, "Harnessing Claude's intelligence", 2026-04-02).

**질문 처리**

- 연구들은 agent가 필요한 질문은 하지 않고 불필요한 질문은 한다는 점을 공통으로 지적한다(Ambig-SWE arXiv 2502.13069, ClarEval arXiv 2603.00187).
- 실무에서는 실행 전에 명세를 다듬는 방식이 주류다. Claude Code는 인터뷰로 SPEC.md를 만들고, Codex는 plan mode에서 명확화 질문을 한다. 이 문서의 P1이 같은 방향이다.
- "가정을 기록하고 진행"하는 방식은 실무 관행 수준이고 확립된 근거는 확인하지 못했다. P2를 사전 위임 기록과 채택률 측정에 묶은 이유다.
