# auto 완주 개선 작업 검토 v2와 작업 계획

- 작성일: 2026-12-18
- 대상: `feature/auto-completion` 브랜치의 미커밋 변경을 포함한 전체 auto 경로
- 앞선 문서: `auto-completion-improvement.md`(방향), `auto-completion-review.md`(검토 v1, 무효)
- 구성: 2~3절은 검토 결과, 4절은 작업 계획, 5절은 정한 것
- 테스트 상태: pytest 169, `test:unit` 68, `test:scenarios` 11 통과. `test:dashboard`는 실행하지 않았다. 아래 결함은 이 테스트가 확인하지 않는다

## 1. 결론

지금 상태로는 무인 실행에 쓸 수 없다. 멈추는 횟수보다 먼저 풀어야 할 문제가 세 가지 있다.

1. 실패한 작업이 성공으로 끝날 수 있다. 검증 결과가 전부 실패여도 auto가 `completed`를 반환한다.
2. 사람의 결정이 사람에게서 왔는지 확인하지 못한다. 에이전트 계정이 자기 계획을 승인할 수 있고, 답을 직접 써 넣어도 승인 검사를 통과한다.
3. 중단된 뒤 안전하게 이어 가지 못한다. 동시에 쓰면 기록이 사라지고, 답을 받아도 같은 자리에서 다시 멈추는 경로가 있다.

앞선 두 문서는 질문 대기를 주로 다룬다. 1번은 두 문서에 없고, 2번과 3번은 일부만 다룬다. 그래서 순서를 "거짓 완료 차단 → 결정의 출처 → 질문과 재개 → 실행 안정성 → hook → 계약 → 실증"으로 바꾼다.

사람이 정할 것은 모두 정했다(5절).

## 2. 확인한 결함

확인 방법은 세 가지로 구분한다. "재현"은 실제 스크립트나 hook을 실행해 확인했고, "코드"는 코드와 스킬 지침을 읽어 확인했고, "문서"는 Claude Code 공식 문서로 확인했다. GitHub·Jira 응답은 가짜 값을 썼다. 실제 `claude -p` 전체 실행은 아직 하지 않았다.

### 2.1 거짓 완료

| 번호 | 결함 | 위치 | 확인 |
|---|---|---|---|
| F1 | 검증 통과를 sub-agent가 적은 `completedStepsAfter`로만 정한다. 미충족 3건, Critical 4건, 검사 실패를 넣어도 `completed`가 나온다 | `auto.workflow.js` verify 루프 | 재현 |
| F2 | 반대로 모두 통과했는데 기록만 빠지면 고칠 것 없이 수정을 2회 돌리고 `fix_exhausted`로 끝난다 | 같은 곳 | 재현 |
| F3 | `verifyResult`가 "검증 미통과"이고 `impl` 기록이 없어도 `verify` 단계가 기록된다 | `jira-context-update.py` | 재현 |
| F4 | 검사는 작업 트리에서 돌고 검증자는 커밋만 본다. 커밋하지 않은 파일 덕분에 검사를 통과하고 PR에는 그 파일이 없을 수 있다 | `verify-checks.py`, verify 스킬 | 재현 |
| F5 | 승인 확인이 `error`여도 단계가 `success`라고 보고하면 impl로 넘어간다 | `auto.workflow.js` test-write | 재현 |
| F6 | 실패가 0건인 보고서도 "올바른 이유로 실패함"으로 판정한다 | `test-failure-check.py` | 재현 |

### 2.2 사람의 결정

| 번호 | 결함 | 위치 | 확인 |
|---|---|---|---|
| H1 | 에이전트 전용 계정이 PR을 만들면 작업 담당자로 인정된다. 위험 신호가 없는 plan은 사람 없이 승인된다 | `sdlc-gate.py` `approvers_for`·`check` | 재현 |
| H2 | 답을 `--questions`로 직접 써 넣으면 승인 검사가 통과로 바뀐다. 없는 선택지와 가짜 Jira URL도 받는다 | `jira-context-update.py` | 재현 |
| H3 | 승인자 표를 worktree에서 읽는다. 커밋하지 않은 `AGENTS.md` 수정만으로 승인자가 된다 | `sdlc-gate.py`, `answers pull` | 재현 |
| H4 | `riskSignals`를 지우면 기술 책임자 승인이 필요 없어진다 | `jira-context-update.py` `--patch` | 재현 |
| H5 | `jira-cli.py comment`가 `- ANSWER Q-01 1`을 거부하지 않는다. Jira 형식으로 바뀐 뒤에는 유효한 답으로 읽힌다. `DELEGATE`도 같다 | `cmd_comment` | 재현 |
| H6 | `gh pr comment`로 쓰는 `ANSWER`와 `APPROVE plan $SHA`를 hook이 막지 않는다 | `guard-approval.js` | 재현 |
| H7 | 지어낸 Jira 결정 URL이 경고만 남기고 통과한다 | `decision_errors` | 재현 |
| H8 | 질문보다 먼저 쓴 위임이 적용된다. `DELEGATE defaultable 하지 마세요`도 위임으로 읽는다 | `collect_answers` | 재현 |
| H9 | PR 질문의 답은 에이전트가 코멘트를 읽고 해석해 기록한다 | approach Step 2.5 | 코드 |
| H10 | 답한 사람이 그 산출물의 승인자인지 보지 않는다. 기술 책임자가 제품 질문에 답해도 반영한다 | `collect_answers` | 코드 |
| H11 | 단계 질문의 답이 plan과 다르면 승인된 `plan.md`를 고친다. 승인 뒤의 이 변경은 다시 확인하지 않는다 | `conventions.md` "질문" | 코드 |

### 2.3 질문과 재개

| 번호 | 결함 | 확인 |
|---|---|---|
| Q1 | 줄바꿈이 `\r\n`이면 마지막 줄이 아닌 답이 사라진다. `ANSWER Q-01 2 좋습니다`, `Q-01: 1`도 읽지 못한다. 못 읽었다는 기록도 남지 않는다 | 재현 |
| Q2 | PR 질문에 답해도 `all_answered`가 바뀌지 않아 실행기가 다시 부르지 않는다 | 코드 |
| Q3 | refine 뒤에는 approach가 새 질문을 낼 수 없다 | 코드 |
| Q4 | impl이 "테스트가 틀렸다"고 묻고 "고친다"는 답을 받아도 test-write로 돌아가지 않아 같은 자리에서 멈춘다 | 코드 |
| Q5 | start의 질문과 approach·verify의 결정 요청이 `aborted`로 바뀌고 내용이 사라진다 | 재현 |
| Q6 | 검증 뒤 수정 요청(`fixItems`)이 저장되지 않는다. 중간에 멈추면 수정 없이 `completed`가 될 수 있다 | 재현 |
| Q7 | 무인 실행에서 Jira에 질문을 남기는 일을 스킬 문장에 맡긴다. Codex runner에는 이 동작이 없다 | 코드 |
| Q8 | loop와 refine에는 무인 실행 분기가 없어 사람에게 묻는다 | 코드 |
| Q9 | Ready 확인이 PR 질문을 빼고 본다. 답이 없어도 매번 approach sub-agent를 띄운다 | 코드 |
| Q10 | 안내문의 코드 서식을 그대로 복사한 `{{ANSWER Q-01 1}}`을 읽지 못한다 | 재현 |
| Q11 | 이미 반영된 답을 사람이 고쳐 써도 무시하고, 무시했다는 기록도 남기지 않는다 | 코드 |
| Q12 | 코멘트를 오래된 순으로 100건만 읽는다. 그보다 많으면 최신 답을 놓친다 | 코드 |
| Q13 | 질문이 0건인 이슈는 approach가 기록될 때까지 loop마다 refine을 다시 돈다 | 코드 |

### 2.4 실행 안정성

| 번호 | 결함 | 확인 |
|---|---|---|
| S1 | context 파일에 동시에 쓰면 기록이 사라진다. 8개 동시 쓰기를 15회 했을 때 120건 중 73건이 사라졌다. 별도 실험에서는 JSON이 깨졌다 | 재현 |
| S2 | 같은 worktree에서 auto 두 개가 도는 것을 막지 않는다 | 코드 |
| S3 | loop가 이미 push한 브랜치를 rebase하고 push하지 않는다. 다음 `git push`가 거절된다 | 재현 |
| S4 | 질문으로 멈춘 태스크에 커밋하지 않은 변경이 있으면 rebase가 거부되어 격리된다. 답해도 이어 가지 못한다 | 재현 |
| S5 | 본인 승인이면 loop의 plan 패스가 base를 맞추지 않은 채 구현까지 간다 | 코드 |
| S6 | Jira·GitHub 호출에 재시도가 없다. 사용량 한도 같은 일시적 실패도 `aborted`가 된다 | 코드 |
| S7 | Codex 단계에 시간 제한이 없다. 수정 횟수도 실행마다 0부터 다시 센다 | 코드 |
| S8 | README의 무인 실행 예시에 권한 설정이 없다. `-p`는 승인이 필요한 호출을 거부하므로 Workflow부터 막힐 수 있다 | 문서 |

### 2.5 hook

| 번호 | 결함 | 확인 |
|---|---|---|
| G1 | 검증 단계에서 `git log --format='%h -> %s'`, `awk '$1 > 5'`가 파일 쓰기로 판정되어 막힌다 | 재현 |
| G2 | `git checkout HEAD~1 -- tests/…`, `/c/…` 경로, 하위 폴더에서의 테스트 수정이 통과한다 | 재현 |
| G3 | `gh -R o/r pr merge 7`, 줄바꿈 뒤의 `--no-verify`가 통과한다 | 재현 |
| G4 | `hooks.json`의 경로에 따옴표가 없다. 설치 경로에 공백이 있으면 hook이 실행되지 않는다 | 일부 재현 |
| G5 | context가 깨지면 hook이 판정 없이 통과시킨다 | 재현 |

### 2.6 계측과 문서

| 번호 | 결함 | 확인 |
|---|---|---|
| M1 | 완주율을 계산할 수 없다. 승인자가 본인인지 알 필드가 없고, 같은 이슈를 여러 번 부르면 분모가 커진다 | 코드 |
| M2 | 권장안 채택률에 위임한 답이 들어간다. 위임한 답은 항상 첫 선택지라 비율이 부풀려진다 | 코드 |
| M3 | `costUsd`·`durationSec`를 채우는 코드가 없는데 `costUsd`를 최소 필드로 약속한다 | 코드 |
| M4 | 승인자 예시가 이메일이다. Jira Cloud는 개인정보 설정에 따라 이메일을 주지 않을 수 있어 답이 무시된다 | 미확인 |
| M5 | refine 스킬이 auto의 Ready 확인을 Step 1.5로 잘못 가리킨다(실제는 Step 3.5). context와 Jira에 쓰는데도 "읽기 전용"이라고 적었다 | 코드 |
| M6 | Codex runner가 Jira로 물은 질문에도 Codex 세션이나 PR에서 답하라고 안내한다 | 코드 |
| M7 | 배포하지 않은 0.90.0~0.93.0이 CHANGELOG에 따로 있다. 작업과 무관한 파일도 섞여 있다 | 코드 |

## 3. 앞선 문서에서 고칠 내용

| 문서의 내용 | 판단 |
|---|---|
| 개선 §3.2: 에이전트 계정에는 본인 승인이 걸리지 않는다 | 틀렸다(H1). v1의 "approach 질문은 거의 항상 `via: pr`"도 같은 전제라 위험 신호가 없는 plan에는 맞지 않는다 |
| 개선 P3: 재개는 지금 구조 그대로 된다 | 틀렸다. Q4·Q5·Q6 경로에서는 이어 가지 못한다 |
| 개선 P4: 묻지 않는 실행이면 충분하다 | 부족하다. 권한, 실행 잠금, 시간 제한, 재시도가 빠졌다 |
| v1: PR 답, refine 뒤 질문, 위임 시점, 답한 사람의 역할, 지표 지적 | 맞다. 2절에 옮겼다(Q2·Q3·Q9, H8·H10, M1~M4) |
| v1: 답 때문에 `plan.md`가 바뀌면 안 된다 | 일부만 맞다(H11). 질문의 답으로는 바꾸지 않는다. 사람이 `awaiting_decision`에서 변경을 받아들이면 "결정 기록"에는 적어야 한다 |
| v1: Jira 결정을 context와 대조한다 | 부족하다. context는 에이전트가 쓸 수 있다(H2). Jira에서 코멘트를 다시 읽어 대조한다 |
| v1: `AskUserQuestion`을 막는 hook을 둔다 | 하지 않는다. 문서상 일반 `-p`에서는 이 도구가 제공되지 않는 것으로 보인다. 실행기 설정과 공용 스크립트로 처리한다 |
| v1: `phase-gate.scenarios.test.js`에 auto 시나리오를 넣는다 | 위치가 맞지 않다. 그 파일은 단계 순서 hook을 시험한다. 가짜 `agent()`로 `auto.workflow.js`를 돌리는 테스트를 새로 만든다 |

## 4. 작업 계획

진행 상태(2026-12-18). 2절은 고치기 전의 상태를 적은 것이다.

| 단계 | 상태 | 남은 것 |
|---|---|---|
| 0 변경 정리 | 완료 | 없음 |
| 1 거짓 완료 차단 | 완료 | 없음 |
| 2 결정의 출처 | 완료 | hook 쪽(H6)은 5단계. H1은 전용 계정을 쓸 때 처리 |
| 3 질문과 재개 | 완료 | 없음. 실제 Jira에서의 확인은 7단계 |
| 4 실행 안정성 | 완료 | 실제 프로세스를 강제로 끝내는 확인은 7단계 |
| 5 hook | 완료 | `phase-gate.js`는 context가 깨지면 전처럼 통과시킨다(단계 순서만 보는 hook이고 쓰기는 다른 hook이 막는다) |
| 6~7 | 시작 전 | 전부 |

각 단계는 실패하는 테스트를 먼저 쓰고 고친다. 단계가 끝날 때마다 `npm test`를 돌린다. 1~4단계가 끝나기 전에는 배포하지 않는다.

### 0단계. 변경 정리

- 브로슈어, `docs/PRFAQ.*`, `docs/hands-on/`, `memory/`를 이번 작업의 커밋에서 뺀다.
- CHANGELOG의 0.90.0~0.94.0을 한 섹션으로 합친다(M7).
- `tests/auto-workflow.test.js`를 만든다. 가짜 `agent()`로 `auto.workflow.js`를 돌린다. 이후 단계의 시나리오를 모두 여기에 넣는다.

완료 기준: 무관한 파일이 없는 커밋이 있고, 새 테스트가 F1·F2·F5·Q5를 실패로 보여 준다.

### 1단계. 거짓 완료 차단

| 작업 | 파일 | 해결 |
|---|---|---|
| `metrics`로 통과를 계산한다. 단계 기록과 다르면 "판정 모순"으로 멈춘다 | `auto.workflow.js` | F1, F2 |
| `verify`를 기록하기 전에 검사한다: `impl` 기록, `verifyResult` 수치, 같은 트리의 검사 통과 기록, 커밋하지 않은 파일 없음, HEAD와 원격 일치 | `jira-context-update.py`, `verify-checks.py` | F3, F4 |
| L2·L3는 `gateStatus=approved`만 통과시킨다 | `auto.workflow.js` | F5 |
| 실패 0건을 별도 종료 코드로 구분하고, 보고서에 대상 테스트가 있는지 본다 | `test-failure-check.py` | F6 |

완료 기준: 모순된 지표와 커밋하지 않은 파일이 있는 상태에서 `completed`가 나오지 않는다.

### 2단계. 결정의 출처

| 작업 | 파일 | 해결 |
|---|---|---|
| 승인자 표를 `origin/<base>`의 `AGENTS.md`에서 읽는다. 검사 명령은 작업에서 바꿀 수도 있으므로 그대로 쓰되, base와 다르면 검증 결과의 "직접 확인할 것"에 표시한다 | `sdlc-gate.py`, `jira-cli.py`, `verify-checks.py` | H3 |
| 작업 담당자 본인(Jira 토큰의 주인)의 답과 본인 승인은 승인자 표 없이 인정한다. 표는 다른 사람이 정해야 하는 작업에만 쓴다. 전용 계정을 쓰지 않는 동안 H1은 생기지 않는다 | `sdlc-gate.py`, `jira-cli.py` | H1 |
| `source`가 `jira`·`delegated`인 답은 `answers pull`만 쓴다. 무인 실행에서는 `session` 답을 거부한다. 질문한 뒤의 선택지 변경과 `defaultable`로의 분류 변경을 거부한다 | `jira-context-update.py` | H2 |
| `questions`를 `--patch`로 바꾸지 못하게 하고, `planApproval`은 test-write를 기록할 때만 받는다. 무인 실행에서는 등급을 내리거나 위험 신호를 뺄 수 없다 | `jira-context-update.py` | H4 |
| 승인 검사 때 Jira 코멘트를 ID로 다시 읽어 작성자와 내용을 대조한다 | `sdlc-gate.py` | H2, H7 |
| 답한 사람이 그 산출물의 승인자인지 `approvers_for`로 확인한다 | `jira-cli.py` | H10 |
| 코멘트 검사를 Jira 형식으로 바꾼 뒤의 본문에 한다 | `jira-cli.py` | H5 |
| 위임은 먼저 물은 질문에만 적용하고, 줄 전체가 정확히 맞을 때만 인정한다. 위험 신호가 있는 이슈에서는 `defaultable`을 거부한다 | `jira-cli.py` | H8 |

완료 기준: H2~H5, H7, H8, H10을 재현한 입력이 모두 거부된다.

에이전트와 사람이 같은 계정을 쓰므로, 에이전트가 API를 직접 불러 답이나 승인을 쓰면 구분할 수 없다. 이 단계는 정해진 명령과 hook 안에서만 막는다. 계정을 나누기 전까지 남는 위험이다.

### 3단계. 질문과 재개

| 작업 | 파일 | 해결 |
|---|---|---|
| 세션에서 바로 답할 수 없는 질문은 모두 Jira에 올리고 답도 Jira에서만 읽는다. `via: pr`을 없앤다. 받은 답은 에이전트가 PR 코멘트 `## 결정 기록`으로 남긴다(질문, 고른 답, 답한 사람, Jira 코멘트 링크) | `jira-cli.py`, `jira-context-update.py`, `auto-codex.js`, approach·auto·refine 스킬 | Q2, H9 |
| `\r\n`, 코드 서식, 목록, 뒤에 붙은 말을 받는다. 못 읽은 줄은 이유와 함께 `ignored`에 남긴다. 100건이 넘는 코멘트는 페이지를 넘긴다 | `jira-cli.py` | Q1, Q10~Q12 |
| 실행 전후 처리를 `scripts/auto-run.py begin\|end`로 옮긴다. `begin`은 잠금, 답 반영, Ready 판정을 한다. `end`는 질문 게시, run-log, 잠금 해제를 한다. Claude launcher와 Codex runner가 같이 쓴다 | 신규, auto 스킬, `auto-codex.js` | Q7, Q9, S2 |
| 모든 단계에서 질문과 결정 요청을 실패보다 먼저 처리한다. 질문 대기는 `awaiting_answers` 하나로 합친다 | `auto.workflow.js` | Q5 |
| impl에도 `testDispute`를 둔다. `end`가 테스트 이견과 결정 요청을 질문으로 바꾼다. 답이 "고친다"면 `test-write`부터 다시 돈다 | `auto.workflow.js`, `auto-run.py`, impl 스킬 | Q4 |
| 수정 요청을 context `pendingFix`에 남기고 수정 커밋 뒤 지운다 | `auto-run.py`, `auto.workflow.js` | Q6 |
| approach는 refine이 다루지 않은 질문을 추가로 낼 수 있다 | approach 스킬 | Q3 |
| plan을 바꾸는 선택지에는 "plan 변경:"을 표시한다. 표시 없이 고른 답이 plan과 다르면 `decisionNeeded`로 보낸다 | `conventions.md`, `guardHeader` | H11 |
| refine을 마친 시각을 남기고 대상 조건에 쓴다 | refine·loop 스킬 | Q13 |

완료 기준: 단계마다 "질문 → 멈춤 → 답 → 이어 가기 → 완료" 시나리오가 통과한다. 답이 없으면 sub-agent를 띄우지 않는다.

### 4단계. 실행 안정성

| 작업 | 파일 | 해결 |
|---|---|---|
| 파일 잠금 안에서 읽고, 임시 파일에 쓴 뒤 교체한다. 읽지 못한 파일은 덮어쓰지 않는다 | `jira-context-update.py`, `jira-cli.py` | S1 |
| rebase 뒤 원격 브랜치가 있으면 `--force-with-lease`로 push한다. test-write가 끝났거나 변경이 남아 있으면 rebase를 건너뛴다. 스킬 문장 대신 `auto-run.py sync-base`로 한다 | `auto-run.py`, loop 스킬 | S3, S4 |
| `stopAfter: 'approach'` 인자를 두고 plan 패스에서 쓴다 | `auto.workflow.js`, loop 스킬 | S5 |
| 읽기 요청만 간격을 늘려 3회 다시 시도한다. 코멘트 작성은 중복될 수 있어 다시 시도하지 않는다 | `jira-cli.py`, `sdlc-gate.py` | S6 |
| `agent()` 예외와 빈 결과를 `retryable: true`로 반환한다 | `auto.workflow.js` | S6 |
| Codex 단계에 시간 제한을 둔다. 수정 횟수는 context에 누적한다 | `auto-codex.js`, `auto.workflow.js` | S7 |
| test-write 커밋 뒤 기록 전에 멈추면 커밋에서 기록을 복원한다 | test-write 스킬, `auto-run.py` | 재개 |
| loop와 refine에 무인 실행 분기를 둔다 | loop·refine 스킬 | Q8 |
| 수정 요청을 PR의 `FIX <고칠 것>` 코멘트로 받는다. 실행 전에 읽고, 수정과 재검증 뒤 답글을 남긴다 | `sdlc-gate.py`, `auto-run.py`, `guard-approval.js` | 무인 실행에서 수정 요청 경로 없음 |

완료 기준: 동시 쓰기 실험에서 유실이 0건이다. 각 단계를 중간에 끝낸 뒤 다시 실행하면 정상으로 이어진다.

### 5단계. hook

- 따옴표와 heredoc 안의 글을 명령으로 판정하지 않는다(G1).
- `/c/…` 경로를 바꿔 비교하고, 하위 폴더에서도 context를 찾는다(G2).
- 테스트 보호는 명령 문자열 대신 커밋 때 test-write 커밋과의 차이로 판정한다(G2).
- `gh` 전역 옵션과 줄바꿈을 처리한다(G3).
- `ANSWER`·`DELEGATE`·`APPROVE … $변수`를 막는다. 본문 파일을 읽지 못하면 거부한다(H6). 같은 명령의 heredoc으로 만드는 파일은 명령 안의 글로 판정한다.
- `hooks.json` 경로에 따옴표를 붙이고, context가 깨졌으면 쓰기를 거부한다(G4, G5).

완료 기준: 2.5절과 H6의 재현 입력을 `guards.test.js`에 넣고 모두 통과한다. hook은 실수를 막는 장치다. 모든 우회를 막는 것을 목표로 하지 않는다.

### 6단계. 계약과 문서

- README에 무인 실행 설정을 적는다: 권한 모드와 허용 도구, 대기 상한 해제, `--max-budget-usd`, `--output-format json`, `--bare`를 쓰지 않는 이유(S8).
- 비용은 실행기가 `total_cost_usd`로 얻는다. run-log의 최소 필드에서는 뺀다(M3).
- `schemaVersion`은 2로 둔다. 2를 아직 배포하지 않았으므로 `retryable`과 상태 통합을 2에 포함한다.
- 완주율을 이슈 단위로 정의하고, 권장안 채택률에서 위임한 답을 뺀다(M1, M2).
- 승인자 예시를 Jira accountId로 바꾼다(M4).
- refine 스킬과 Codex 안내를 고치고(M5, M6), 버전·CHANGELOG·README 배지를 맞춘다.

### 7단계. 실증

시험용 Jira 프로젝트와 저장소에서 `claude -p`로 돌린다. Codex runner도 같은 시나리오를 한 번씩 돌린다.

| 시나리오 | 기대 결과 |
|---|---|
| L1 정상 | 사람 입력 없이 `completed` |
| L2, refine에서 답을 모두 받음, 위험 신호 없음 | 사람 입력 없이 `completed` |
| L3, 승인자가 다른 사람 | 산출물마다 승인 대기, 승인 뒤 자동 재개 |
| impl 중 질문 | Jira에 질문, 답 뒤 impl부터 재개 |
| 단계마다 프로세스 강제 종료 | 재실행 뒤 유실과 중복 커밋 없음 |
| 같은 이슈를 두 번 동시에 실행 | 하나만 실행 |
| 검사 명령이 계속 실패 | 상한에서 멈추고 `completed`가 아님 |
| base가 앞서가거나 충돌 | 이어 가거나 충돌을 보고함 |

완료 기준: 거짓 `completed` 0건, 사람 기록이 없는 승인 0건, 수동 복구가 필요한 중단 0건. 하나라도 나오면 해당 단계로 돌아간다.

### 이번에 하지 않는 것

- L3 승인 횟수 축소: 전사 표준을 바꿔야 한다.
- 절차 축소: 실행 기록이 쌓인 뒤 판단한다.
- 승인, draft 해제, 머지 자동화: 사람이 한다.

## 5. 정한 것

2026-12-18에 사용자가 정했다.

| 번호 | 질문 | 결정 |
|---|---|---|
| 1 | 무인 실행에 별도 GitHub·Jira 계정을 쓸 것인가 | 지금은 쓰지 않는다. 회사 정책상 어렵다. 가능해지면 나눈다 |
| 2 | 위험 신호가 없는 L2를 승인 코멘트 없이 진행할 것인가 | 진행한다. 대부분 본인에게 할당된 작업을 본인 계정으로 돌리므로 승인자 표에 적혀 있지 않아도 된다 |
| 3 | 답을 어디서 받을 것인가 | 질문과 답은 Jira에서만 주고받는다. 에이전트가 받은 답을 PR 코멘트로 기록한다 |
| 4 | 사전 위임을 이번에 넣을 것인가 | 2단계의 제한을 걸어 넣는다 |

에이전트 전용 계정을 쓰게 되면 그 계정이 자기 계획을 승인할 수 있다(H1). 계정을 나누기 전에 본인 승인 규칙을 먼저 바꿔야 한다.

1번 때문에 남는 위험은 두 가지다. 에이전트가 쓴 답·승인과 사람이 쓴 것을 계정으로 구분할 수 없다. 머지와 draft 해제도 사람의 권한으로 실행될 수 있다. 저장소의 브랜치 보호에서 다른 사람의 리뷰를 필수로 두면 머지는 막을 수 있다.

## 6. 확인하지 못한 것

- 실제 Jira가 코멘트 줄바꿈을 `\r\n`으로 주는지 확인하지 않았다. 어느 쪽이든 읽도록 고친다.
- Workflow의 sub-agent에 플러그인 hook이 적용된다고 명시한 문서를 찾지 못했다. 7단계에서 확인한다.
- `agent()`가 사용량 한도에서 예외를 던지는지, 빈 값을 주는지 확인하지 않았다. 둘 다 처리한다.
