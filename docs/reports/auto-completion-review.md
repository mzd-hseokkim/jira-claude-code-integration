> 무효. [검토 v2](auto-completion-review-v2.md)로 대체한다.

# ~~auto 완주 개선 작업 검토~~

- ~~작성일: 2026-12-18~~
- ~~대상: `feature/auto-completion` 브랜치의 미커밋 변경 (plugin.json 0.89.0 → 0.94.0)~~
- ~~기준 문서: `docs/reports/auto-completion-improvement.md`~~
- ~~테스트 상태: pytest 169 통과, `test:unit` 68 통과, `test:scenarios` 11 통과~~

## ~~1. 요약~~

~~P0~P4는 문서 항목대로 모두 들어갔다. P5·P6은 계획대로 미뤘다. 그러나 무인 실행이라는 본래 목표에서 핵심 경로가 닫히지 않았고, 승인 무결성이 약해진 곳이 있다. 테스트는 각 조각을 따로 확인할 뿐, 조각 사이의 시나리오(무인 실행 + PR 질문, refine 뒤 approach, 후반 단계 답이 plan과 충돌)는 확인하지 않는다.~~

| ~~구분~~ | ~~건수~~ | ~~내용~~ |
|---|---|---|
| ~~A. 설계 결함~~ | ~~5~~ | ~~재개 신호 교착, Ready 확인의 비용 누수, refine 뒤 approach 질문 봉쇄, 승인된 plan 수정 경로, 위임의 소급 적용~~ |
| ~~B. 승인·검증 약화~~ | ~~3~~ | ~~Jira 결정 기록 미검증, 답한 사람의 역할 미확인, Jira Cloud 이메일 미노출~~ |
| ~~C. 계측 결함~~ | ~~3~~ | ~~완주율 계산 불가, 권장안 채택률 순환, 비용 필드 공란~~ |
| ~~D. 작은 결함~~ | ~~9~~ | ~~아래 표~~ |
| ~~E. 작업 단위~~ | ~~2~~ | ~~CHANGELOG 섹션, 무관한 변경 혼입~~ |

~~잘된 부분: run-log 필드 추가, `askedAt`·`answeredAt` 자동 기록, `awaiting_answers` 분기(스키마 spread로 모든 단계 스키마에 적용됨)와 멈춘 단계부터 재개, `ANSWER`·`DELEGATE` 줄을 `jira-cli comment`가 거부하는 것, 질문 전에 단 코멘트를 무시하는 것.~~

## ~~2. 설계 결함~~

### ~~A1. 외부 실행기 재개 신호의 교착~~

- ~~위치: `scripts/jira-cli.py:500` (`cmd_answers`의 `open_ids`)~~
- ~~현상: `all_answered`가 `via`와 관계없이 답 없는 질문을 전부 센다. `via: pr` 질문의 답은 approach가 재실행될 때 PR 코멘트에서 찾는다. `answers pull`은 PR을 보지 않는다.~~
- ~~시나리오: agent 전용 계정으로 도는 무인 실행에서 approach 질문은 거의 항상 `via: pr`이다. 실행기는 계약(`docs/run-log/README.md` "외부 실행기 계약")대로 `all_answered: true`를 기다린다. 승인자가 PR에 답해도 `all_answered`는 `false`로 남는다. 실행기는 auto를 다시 부르지 않고, approach가 돌지 않으니 답도 반영되지 않는다.~~
- ~~고칠 방향: A2와 같이 답 받는 곳을 하나로 정한다. PR 답을 유지한다면 `answers pull`이 `via: pr` 질문에 대해 `gh pr view --json comments`로 답을 읽어 반영하거나, 적어도 출력에서 `pr` 질문을 따로 보고(`openPr`)하고 계약에 그 처리를 적는다.~~

### ~~A2. Ready 확인이 무인 실행의 비용을 막지 못한다~~

- ~~위치: `skills/jira-task-auto/SKILL.md` Step 3.5, `scripts/auto-codex.js`의 `openQuestions`~~
- ~~현상: 둘 다 `via: pr` 질문을 Ready 판단에서 뺀다. PR 질문이 남은 이슈는 매번 opus approach sub-agent를 띄워 "아직 답 없음"을 확인하고 끝난다.~~
- ~~영향: 기준 문서 P4 "실행당 고정비" 목표가 가장 흔한 무인 실행 경우에서 깨진다. 답 받는 곳이 approach는 PR, refine과 무인 실행의 후반 단계는 Jira로 갈라진 것이 근본 원인이다.~~
- ~~고칠 방향: 답 받는 곳을 하나로 합친다(무인 실행이면 approach도 `via: jira`로 묻는 안, 또는 `answers pull`이 PR 답까지 읽는 안). 그 뒤 Ready 확인에서 `pr` 예외를 없앤다.~~

### ~~A3. refine 뒤에는 approach가 새 질문을 낼 수 없다~~

- ~~위치: `skills/jira-task-approach/SKILL.md:78` — "context `questions`가 이미 있으면(refine이 실행 전에 받은 질문 포함) 새로 뽑지 않고 3번부터 한다"~~
- ~~현상: 이 규칙의 원래 목적은 재실행 때 같은 질문을 두 번 뽑지 않는 것이다. refine은 이슈와 문서만 읽고, approach는 코드와 설계를 보며 새 모호함을 찾는다. refine을 거친 이슈에서는 설계 중에 찾은 질문이 승인 요청 "위험"의 가정으로 빠지거나 사라진다.~~
- ~~영향: 기준 문서 §2 "하지 않을 것"과 CLAR-706 규칙(사람이 정할 질문에 에이전트가 답을 정하지 않는다)에 어긋난다.~~
- ~~고칠 방향: approach가 자기 회차에 뽑은 질문이 있는지로 판단한다. 예: `origin: refine`이 아닌 질문이 있으면 새로 뽑지 않고, refine 질문만 있으면 추가 질문을 고르되 refine이 이미 다룬 내용은 다시 묻지 않는다. 실행 중 상한 3건은 refine 질문과 따로 센다(이미 `jira-context-update.py`가 따로 센다).~~

### ~~A4. 단계 질문의 답이 승인된 plan을 고치는 경로~~

- ~~위치: `skills/_shared/conventions.md:35` — "plan과 다른 선택이면 plan '결정 기록'에 옮긴다"~~
- ~~현상: impl·verify-fix 단계 질문의 답이 plan과 다르면 승인 뒤의 `plan.md`를 고친다. 승인 SHA 검사는 test-write에서만 하므로 이 수정은 어디서도 걸리지 않는다.~~
- ~~영향: 기준 문서 P3 "질문(새로 정할 것)과 결정(정한 것을 바꿀 것)을 구분한다"를 스스로 허문다. 이미 있는 ledger "바꾸기" → `awaiting_decision` 경로를 건너뛴다.~~
- ~~고칠 방향: 그 문장을 지운다. 단계 에이전트는 질문을 고를 때 plan·장부에 이미 적힌 선택을 바꾸는 것이면 질문이 아니라 `decisionNeeded`로 반환한다고 `guardHeader`에 적는다. 단계 질문의 답은 plan이 정하지 않은 부분(채우기)에만 쓰고, 장부에 `filled`로 남긴다.~~

### ~~A5. 사전 위임이 소급 적용되어 사실상 에이전트가 정한다~~

- ~~위치: `scripts/jira-cli.py:464` (`collect_answers`의 위임 적용), `skills/_shared/question-class.md`~~
- ~~현상: 분류(`class`)는 에이전트가 붙인다. `DELEGATE defaultable` 코멘트는 시점과 관계없이 그 뒤에 생기는 질문(test-write·impl 단계 질문 포함)에도 적용된다. 사람은 분류를 한 번도 보지 못한 채로, 에이전트가 `defaultable`로 붙인 질문이 1번 선택지로 확정된다.~~
- ~~영향: `question-class.md`의 "답할 사람이 질문을 보며 바로잡을 수 있게"라는 전제가 무인 경로에서 성립하지 않는다. 위임 기록이 결정의 출처라는 CLAR-706 정당화가 약해진다.~~
- ~~고칠 방향:~~
  - ~~위임은 위임 코멘트 시각보다 먼저 물은(`askedAt`이 앞선) 질문에만 적용한다. 사람이 질문 목록과 분류를 본 뒤 남긴 위임만 인정하는 셈이다.~~
  - ~~추가로, `blocking` 기준 중 판정할 수 있는 것(위험 신호가 있는 이슈, `artifact`가 intent인 질문 등)은 스크립트가 `defaultable`을 거부한다.~~

## ~~3. 승인·검증 약화~~

### ~~B1. Jira로 받은 결정은 작성자 검증 없이 통과한다~~

- ~~위치: `scripts/sdlc-gate.py:271` (`decision_errors`)~~
- ~~현상: PR 밖 URL은 경고만 남긴다. 예전에는 PR 밖 URL이 예외였지만 이제 Jira 코멘트 URL이 공식 결정 출처가 됐다. `check`는 그 코멘트가 있는지, 누가 썼는지 보지 않는다.~~
- ~~시나리오: 에이전트가 spec "결정 사항"에 `결정: @po-kim(https://…/browse/KEY?focusedCommentId=999, 2026-12-18)`처럼 지어낸 기록을 적어도 승인 게이트를 통과한다.~~
- ~~고칠 방향: Jira 코멘트 URL이면 worktree context `questions[].answer`의 `url`·`by`와 대조한다. 맞는 항목이 없으면 오류로 처리한다. 기준 문서 P2의 "`sdlc-gate.py lint`가 `delegated` 출처를 허용하도록" 항목은 현재 정규식이 ` — 위임` 접미사를 이미 통과시키므로 별도 수정이 필요 없다. 대조 규칙만 더한다.~~

### ~~B2. 답한 사람의 역할을 보지 않는다~~

- ~~위치: `scripts/jira-cli.py:429` (`by_jira`)~~
- ~~현상: 승인자 표의 모든 행을 구분 없이 인정한다. 기술 책임자가 제품 책임자의 intent·spec 질문에 답해도 반영된다. 위임 줄도 같다.~~
- ~~기준 문서 P1: "답한 사람이 그 산출물의 승인자 목록에 있는지 `sdlc-gate.py`의 승인자 판정을 재사용해 확인한다."~~
- ~~고칠 방향: 질문의 `artifact`(intent·spec·plan, 단계 질문이면 plan)로 `sdlc-gate.py`의 `approvers_for`를 불러 허용 계정을 구하고, 답한 사람의 gh login이 그 안에 있을 때만 인정한다.~~

### ~~B3. 이메일로 적은 승인자의 답은 Jira Cloud에서 대개 무시된다~~

- ~~위치: `README.md` 예시 `@po-kim (jira: po.kim@corp.com)`, `jira-cli.py`의 `answers pull` 도움말~~
- ~~현상: Jira Cloud는 사용자 개인정보 설정 때문에 코멘트 `author.emailAddress`를 대개 돌려주지 않는다. 이메일로 적으면 작성자 대조가 실패해 답이 모두 `ignored`로 빠진다.~~
- ~~고칠 방향: 예시와 안내를 accountId로 바꾸고, accountId 확인 방법(`jira-cli.py whoami` 출력 등)을 적는다. 이메일은 Server·Data Center나 이메일이 공개된 경우에만 된다고 밝힌다.~~

## ~~4. 계측 결함~~

### ~~C1. 완주율을 계산할 수 없다~~

- ~~위치: `docs/run-log/README.md` "지표"~~
- ~~현상: 정의는 "`awaitingKind=approval`이면서 승인자가 다른 사람인 대기는 분모에서 뺀다"인데, run-log에는 승인자가 본인인지 가를 필드가 없다. 또 줄 단위 비율이라 실행기가 같은 이슈를 여러 번 부르면 `awaiting_*` 줄이 쌓여 분모가 부푼다. Ready 확인으로 일찍 끝난 실행도 매번 한 줄을 남긴다.~~
- ~~고칠 방향: 이슈 단위로 정의한다(이슈별 마지막 상태가 `completed`인 비율, 또는 이슈별 사람 대기 횟수). 다른 사람의 승인 대기를 빼려면 run-log에 `approverIsSelf` 같은 필드를 남기거나 `gateDetail`에서 가를 수 있게 한다.~~

### ~~C2. 권장안 채택률이 순환 논리다~~

- ~~위치: `docs/run-log/README.md` "지표"~~
- ~~현상: 위임으로 정한 답은 항상 1번 선택지이고 그대로 채택률에 들어간다. 이 채택률은 P2 위임 범위를 넓히는 근거로 쓰인다.~~
- ~~고칠 방향: `answer.source`가 `delegated`인 답을 빼고 센다고 정의에 적는다.~~

### ~~C3. `costUsd`·`durationSec`는 아무도 채우지 않는다~~

- ~~위치: `scripts/append-run-log.py` `build_entry`, `docs/run-log/README.md` "외부 실행기 계약"의 최소 필드~~
- ~~현상: auto Workflow 반환값과 `auto-codex.js` 어디에도 이 값이 없어 항상 `null`이다. 계약 문서는 최소 필드로 약속한다.~~
- ~~고칠 방향: 채울 방법(Workflow 결과의 비용·시간, 실행기 측 측정값 주입 인자)을 정하거나, 최소 필드에서 빼고 "실행기가 넣을 수 있는 필드"로 옮긴다.~~

## ~~5. 작은 결함~~

| ~~번호~~ | ~~위치~~ | ~~내용~~ | ~~고칠 방향~~ |
|---|---|---|---|
| ~~D1~~ | ~~`jira-cli.py` `_ANSWER_RE`, refine 코멘트 양식~~ | ~~안내가 `` `ANSWER Q-01 1` `` 코드 서식이다. 사람이 서식째 복사하면 v2 본문이 `{{ANSWER Q-01 1}}`이 되어 인식하지 못한다~~ | ~~정규식 앞부분에 `{{`를 허용하거나 본문에서 `{{`·`}}`를 벗긴 뒤 찾는다. 테스트 추가~~ |
| ~~D2~~ | ~~`jira-cli.py` `collect_answers`~~ | ~~이미 반영된 답을 사람이 고쳐 다시 써도 무시된다~~ | ~~같은 질문의 더 늦은 답 코멘트가 있으면 덮어쓸지 정한다. 덮어쓰지 않는다면 `ignored`에 사유를 남긴다~~ |
| ~~D3~~ | ~~`jira-cli.py:491`~~ | ~~`maxResults: 100`, 오래된 순이라 코멘트가 100건을 넘으면 최신 답이 잘린다~~ | ~~페이지를 넘기거나 최신 순으로 가져온다~~ |
| ~~D4~~ | ~~`skills/jira-task-loop/SKILL.md` Step 3.5, refine 대상 조건~~ | ~~대상이 "`questions` 없음"이라 질문 0건인 이슈는 approach가 기록될 때까지 loop마다 refine을 다시 돈다. L3는 approach 기록이 늦어 오래 반복된다~~ | ~~context에 refine 수행 표시(예: `refinedAt`)를 남기고 대상 조건에 쓴다~~ |
| ~~D5~~ | ~~`skills/jira-task-auto/SKILL.md` "묻지 않는 실행"~~ | ~~스킬이 `echo $JIRA_TASK_HEADLESS`로 직접 확인한다. CLAUDE.md "문장보다 검사"와 어긋나고, 기준 문서의 `-p` 실행 감지는 빠졌다~~ | ~~환경 변수가 켜져 있으면 `AskUserQuestion`을 거부하는 PreToolUse hook을 둔다~~ |
| ~~D6~~ | ~~`skills/jira-task-refine/SKILL.md:30`~~ | ~~"auto Step 1.5 Ready 확인"을 가리키지만 실제는 Step 3.5다~~ | ~~번호 수정~~ |
| ~~D7~~ | ~~`skills/jira-task-refine/SKILL.md` Overview~~ | ~~"읽기 전용"이라고 적었지만 cachedIssue 기록, 첨부 다운로드, Jira 코멘트 작성을 한다~~ | ~~병렬로 돌려도 되는 이유를 "이슈마다 다른 worktree context에만 쓴다"로 고친다~~ |
| ~~D8~~ | ~~`scripts/auto-codex.js` `render`의 `awaiting_approval`(answers)~~ | ~~Jira로 물은 질문에도 "Codex 세션이나 PR에서 답하라"고 안내한다~~ | ~~질문의 `via`에 맞춰 답할 곳을 보여 준다~~ |
| ~~D9~~ | ~~`hooks/scripts/phase-gate.scenarios.test.js`~~ | ~~기준 문서 §6이 요구한 시나리오(refine → 답 → auto 완주, 답 없음 → 즉시 반환)가 없다~~ | ~~시나리오 추가. A1·A3·A4 회귀도 함께 넣는다~~ |

## ~~6. 작업 단위~~

- ~~**CHANGELOG**: 버전은 0.89.0 → 0.94.0으로 한 번 올렸는데 CHANGELOG에는 0.90.0~0.94.0 다섯 섹션이 있다. 0.90.0~0.93.0은 배포된 적이 없다. 한 섹션으로 합친다.~~
- ~~**무관한 변경**: `docs/brochure/ai-native-sdlc-harness.html`(353줄)의 변경은 이번 작업과 관련이 없어 보인다. `memory/`, `docs/PRFAQ.md`, `docs/PRFAQ.pdf`, `docs/hands-on/`도 섞여 있다. 커밋할 때 분리한다.~~

## ~~7. 진행 순서~~

| ~~단계~~ | ~~작업~~ | ~~바뀌는 파일~~ | ~~완료 기준~~ |
|---|---|---|---|
| ~~1~~ | ~~A1·A2 답 받는 곳 통일~~ | ~~`scripts/jira-cli.py`(`answers pull`), `skills/jira-task-approach/SKILL.md` Step 2.5, `skills/jira-task-auto/SKILL.md` Step 3.5, `scripts/auto-codex.js`, `docs/run-log/README.md`~~ | ~~무인 실행에서 PR 또는 Jira에 답이 달리면 `all_answered`가 `true`가 되고, 답이 없으면 sub-agent 없이 끝난다~~ |
| ~~2~~ | ~~A3 refine 뒤 approach 질문~~ | ~~`skills/jira-task-approach/SKILL.md` Step 2.5~~ | ~~refine 질문만 있는 이슈에서 approach가 설계 중 찾은 질문을 추가로 기록한다~~ |
| ~~3~~ | ~~A4 plan 수정 경로 제거~~ | ~~`skills/_shared/conventions.md`, `scripts/auto.workflow.js` `guardHeader`~~ | ~~plan과 다른 답이 필요하면 `awaiting_decision`으로 멈추고 `plan.md`는 바뀌지 않는다~~ |
| ~~4~~ | ~~A5 위임 시점 제한~~ | ~~`scripts/jira-cli.py` `collect_answers`, `skills/_shared/question-class.md`, `tests/test_jira_cli.py`~~ | ~~위임 코멘트보다 늦게 물은 질문은 위임으로 답해지지 않는다~~ |
| ~~5~~ | ~~B1·B2 결정 기록 대조와 역할 확인~~ | ~~`scripts/sdlc-gate.py`, `scripts/jira-cli.py`, `tests/test_sdlc_gate.py`, `tests/test_jira_cli.py`~~ | ~~context에 없는 Jira 결정 기록은 `check`가 오류로 막는다. 해당 산출물 승인자가 아닌 사람의 답은 `ignored`로 빠진다~~ |
| ~~6~~ | ~~B3·C1~C3 문서·지표~~ | ~~`README.md`, `docs/run-log/README.md`, `scripts/append-run-log.py`~~ | ~~지표가 이슈 단위로 정의되고 위임 답이 채택률에서 빠진다. 채우지 못하는 필드가 계약에 없다~~ |
| ~~7~~ | ~~D1~D9~~ | ~~표의 위치~~ | ~~각 항목의 고칠 방향대로 반영하고 테스트 추가~~ |
| ~~8~~ | ~~E 정리~~ | ~~`CHANGELOG.md`, 커밋 구성~~ | ~~CHANGELOG 한 섹션, 무관한 변경은 별도 커밋~~ |

~~1~5단계는 동작이 바뀌므로 각 단계마다 `npm test`를 돌린다.~~
