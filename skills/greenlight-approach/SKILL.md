---
name: greenlight-approach
description: "Write the standard L2/L3 artifacts (intent·spec·plan in work/<KEY>/), open a draft PR, ask the questions only a human can answer, and request approval when the approver is someone else. Triggers: greenlight approach, approach task; 명세, 계획, 승인 요청."
user-invocable: false
argument-hint: "<TASK-ID> [requirements 문서 경로]"
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
  - AskUserQuestion
---

# greenlight-approach: 산출물 작성과 승인 요청

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

## Overview

L2·L3 작업의 산출물을 `work/<TASK-ID>/`에 쓰고 커밋한 뒤 draft PR을 연다. 승인자가 다른 사람이면 승인을 요청하고 **멈춘다**. 승인자가 이 작업을 실행하는 본인이면 승인 코멘트 없이 계획을 확정한다 — 사람의 판단은 Step 2.5 질문의 답으로 받는다. 승인 전에는 운영 코드를 고치지 않는다(SD-COM-GAT-004).

| 등급 | 이번 실행이 만드는 것 | 승인자 |
|---|---|---|
| L1 | 없음 — 계획은 PR 본문 "변경 내용"으로 대신한다. 안내만 하고 종료 | — |
| L2 | `spec.md` + `plan.md` 한 번에 | 작업 담당자(위험 신호가 있으면 기술 책임자) |
| L3 | 승인 상태에 따라 `intent.md` → `spec.md` → `plan.md` 중 다음 하나 | intent·spec: 제품 책임자 / plan: L2와 같음 |

**비목표**: 코드·테스트 작성(test-write·impl), 승인 판단(사람과 `sdlc-gate.py`), draft 해제.

## Workflow

### Step 0: 등급과 대상 산출물 결정

1. context `level`을 읽는다. 없으면 멈추고 `/greenlight start <TASK-ID>`(등급 확정)를 안내한다. issuetype으로 추정하지 않는다.
2. **Epic**이면 산출물을 만들지 않는다. `subtasks` + `issuelinks`(`is blocked by` 포함)로 자식 작업 목록과 순서·병렬 가능 여부를 응답에 표로 보여 주고 "자식 작업마다 start → approach"를 안내한 뒤 종료한다. 자식이 0건이면 `/greenlight create`로 먼저 분해하라고 안내한다.
3. **L1**이면 종료: `L1은 산출물이 없습니다. /greenlight test-write <TASK-ID> (동작 불변이면 impl)`.
3-1. **재오픈**: context `reopen`이 있고 `git log --oneline origin/<base>..HEAD -- work/<TASK-ID>/`가 비었으면 `work/<TASK-ID>/`는 머지된 이전 판이다. 승인 확인 없이 처음 산출물(L3 intent, L2 spec·plan)부터 덮어쓴다. 이전 판은 머지된 PR과 git 이력으로 남는다. 새 판의 문제 절(intent, L2는 spec "버그"·요구사항)에 이전 수정이 왜 실패했는지 `reopen.cause`·`note`를 사실로 적는다.
4. **L3**이면 다음 대상을 고른다. 승인 확인은 스크립트 출력만 믿는다:
   ```bash
   python3 "<scripts>/sdlc-gate.py" check <TASK-ID> intent   # exit 0 승인 / 1 미승인 / 2 오류
   ```
   - `intent.md` 없음 → intent
   - intent 미승인 → 사용자가 수정을 요청했으면 intent를 고친다. 아니면 Step 7의 "승인 대기" 요약만 출력하고 종료
   - intent 승인, `spec.md` 없음 → spec (spec도 같은 방식으로 확인) → 그다음 plan
5. **답변 대기 중인 질문**: context `questions`에 `answer`가 없는 항목이 있으면 Step 2.5의 "답 받기"부터 한다. 구버전 `openQuestions`가 남아 있으면 그 코멘트(`commentUrl`) 뒤에 승인자가 남긴 답을 PR에서 찾아 반영하고 `--patch '{"openQuestions":null}'`로 지운다.
6. `docs/approach/<TASK-ID>.approach.md`(구버전 산출물)가 있으면 경고 1줄만 남긴다. 옮기거나 지우지 않는다.

사용자에게 1줄로 알린다 — 예: `📐 L3 — intent 승인 확인(@po-kim, 3f1b7d5) → spec 작성`.

### Step 1: Cache-First Fetch

context `cachedIssue.key === <TASK-ID>`이고 `fetchedAt`이 있으면 그대로 쓴다(`skills/_shared/conventions.md` "Cache-First Fetch"). 아니면:
```bash
python3 "<scripts>/pms-cli.py" get <TASK-ID> --fields subtasks,issuelinks > "<scratchpad>/<TASK-ID>.issue.json"
python3 "$CTX_UPDATE_PY" <TASK-ID> - - "<worktree>/.greenlight-context.json" --cache-issue "<scratchpad>/<TASK-ID>.issue.json"
```

### Step 1.5: 첨부와 참조 읽기

화면 이미지·기획서·명세서 첨부는 description보다 구체적인 요구사항인 경우가 많다. **있으면 읽고 반영한다.**

1. `cachedIssue.attachments`에서 플러그인 산출물(`<TASK-ID>.`로 시작)을 뺀다. 이미지(≤5MB)·PDF(≤10MB)·텍스트류(md/txt/csv/json/yaml/xml/html/sql, ≤1MB)를 최대 10개, description에 `!파일명!`으로 삽입된 것부터 고른다. 그 밖의 형식은 파일명만 기록한다.
2. `python3 "<scripts>/pms-cli.py" download "${TMPDIR:-/tmp}/jira-attachments/<TASK-ID>" <id>...` — 실패해도 경고 1줄 후 진행.
3. Read로 열어 화면 구성·필드·흐름·수치·예외 조건처럼 구현에 영향을 주는 사실만 쓴다. description 속 외부 링크는 fetch하지 않고 URL만 기록한다.
4. 반영 위치: spec의 "외부 원본"(첨부·링크와 검토한 버전), 요구사항·수용 조건. 첨부와 description이 충돌하면 미결 질문으로 남긴다(Step 3).

### Step 2: 요구사항 문서와 공통 문서

1. 요구사항 문서를 `Read skills/_shared/requirements-link.md`의 순서(사용자 지정 → 출처 줄 → 키 역참조 → Glob, 모호하면 채택 안 함)로 확정한다. 노드를 알면 그 노드와 상위 Story 범위만 쓴다. 문서 내용은 복사하지 않고 링크한다(SD-COM-ART-004) — intent의 배경, spec의 참조 절.
2. 프로젝트 공통 문서를 읽는다. 프로젝트 `AGENTS.md`가 문서 위치·권위 순서를 정했으면 그것을 따른다(`skills/_shared/conventions.md` "프로젝트 표준"). 정하지 않았으면 spec 전에는 `docs/policies/`·`docs/glossary.md`, plan 전에는 `docs/domain/`·`docs/architecture/`·`docs/decisions/`를 읽고 없는 폴더는 건너뛴다. plan은 바꿀 파일이 있는 폴더의 `AGENTS.md`가 정한 설계·코딩 표준에 맞게 쓰고, 표준과 다르게 해야 하면 Step 2.5 질문으로 묻는다.
3. 남은 Open Questions(P1/P2/[CONFLICT])와 이슈 본문의 결정 요청 절("결정이 필요한 것", "PM 결정", "Open Questions" 등)은 미결 질문으로 옮긴다(Step 3). 에이전트가 답을 정해 spec에 쓰지 않는다 — 제안은 Step 2.5 질문의 권하는 선택지로만 둔다.
4. **저장소 밖 가정**: 설계가 기대려는 저장소 밖의 성질(외부 사이트의 화면·응답, 실제 데이터 분포, 사용자 환경, 서드파티 API 동작)을 spec 전에 뽑는다. 이슈 재현 환경(이슈에 적힌 사이트·로컬 실행·개발 서버)에서 볼 수 있으면 보고, 무엇을 어디서 봤는지 spec 참조 절에 한 줄로 남긴다. 로그인·실제 데이터가 필요해 볼 수 없는데 설계가 그 가정에 달렸으면 Step 2.5 질문으로 관찰을 요청한다(예: "로그인 뒤 시작 화면에 계정 ID가 글자로 보이나요?"). 설계가 달리지 않으면 승인 요청 "위험"에 `미확인 가정: <가정> / 틀리면: <결과>`로 적는다.

### Step 2.5: 질문

수용 조건이나 계획이 답에 따라 달라지고 저장소·이슈·첨부를 봐서는 알 수 없는 것만 묻는다. 없으면 건너뛴다 — 질문을 만들어 내지 않는다. 답이 있는 질문은 다시 묻지 않는다. context `questions`에 이번 산출물로 approach가 물은 질문(`origin`이 `refine`이 아닌 것)이 있으면 새로 뽑지 않고 3번부터 한다. refine이 받은 질문만 있으면 1번을 하되 거기서 다루지 않은 것만 더 묻고, 없으면 바로 4번으로 간다.

1. **고르기**: 사람이 정해야 하는 것을 모은다 — Step 1.5·2의 미결 질문과 결정 요청, 설계가 달린 미확인 가정, 사용자가 겪는 동작의 선택(실패했을 때 어떻게 되는지, 상한을 넘으면 어떻게 되는지), 이슈 기대 동작 중 범위 밖으로 빼거나 수용 조건으로 확인하지 않는 것, 이슈가 말한 자료·환경이 없어 다른 것으로 확인하는 경우. 그 가운데 틀렸을 때 가장 비싼 것부터 최대 3건. 질문마다 `class`·`classReason`을 붙인다(`skills/_shared/question-class.md`). 측정해서 조정할 기본값과 내부 구현 선택은 묻지 않고 에이전트가 정한다. 나머지는 가정으로 두고 승인 요청 "위험"에 `미확인 가정: … / 틀리면: …`로 적는다. 질문마다 선택지 2~4개와 각 선택의 결과를 붙이고, 권하는 선택지를 맨 앞에 둔다.
2. **기록**: `via`는 답할 사람(Step 5-2의 승인자)이 지금 gh 계정(`gh api user -q .login`)이고 사람이 세션에 있으면 `session`, 아니면 `jira`(무인 실행이면 항상 `jira`). 스크립트가 `Q-NN`을 붙이고, 답 없는 질문이 3건을 넘으면 거부한다.
   ```bash
   python3 "$CTX_UPDATE_PY" <TASK-ID> - - "<worktree>/.greenlight-context.json" --questions '[{"artifact":"<spec|plan>","class":"<blocking|defaultable>","classReason":"<한 줄>","text":"<질문>","via":"<session|jira>","options":[{"label":"<선택지>","effect":"<고르면 달라지는 것>"}]}]'
   ```
3. **답 받기**
   - `session`: `skills/_shared/conventions.md`의 "사람에게 묻기"로 한 번에 묻는다. 사용자에게 물을 수 없는 세션(auto의 단계 에이전트)이면 묻지 않고 Step 7 "답변 대기"로 끝낸다 — launcher가 묻고 답을 기록한다.
   - `jira`: 먼저 답을 반영하고, 남은 질문을 이슈에 올린다. 질문과 답은 Jira에서만 주고받는다. PR에서 답을 찾지 않는다.
     ```bash
     python3 "<scripts>/pms-cli.py" answers pull <TASK-ID> --ctx "<worktree>/.greenlight-context.json"   # 답과 위임을 기록. 출력 all_answered가 true면 4번으로
     python3 "<scripts>/pms-cli.py" answers ask <TASK-ID> --ctx "<worktree>/.greenlight-context.json"    # 아직 안 올린 질문을 코멘트 하나로 올린다
     ```
     `all_answered`가 `false`면 산출물을 쓰지 않고 Step 7 "답변 대기"로 끝낸다. `ignored`의 이유는 요약에 옮긴다.
   - `session`으로 받은 답만 `--questions '{"id":"Q-01","answer":{"choice":"<고른 선택지>","note":"<덧붙인 말>","source":"session"}}'`로 기록한다. Jira 답은 `answers pull`만 기록할 수 있다.
4. **결정 기록**: 답을 Step 3에 반영하고 spec "결정 사항"에 옮긴다. 결정자와 URL은 Jira 답이면 `answer.by`와 `answer.url`(답 코멘트), `session` 답이면 아래 PR 코멘트 URL이다. `delegated`는 줄 끝에 ` — 위임`을 붙이고 승인 요청·계획 확정 요약의 "에이전트가 정한 것"에 한 줄씩 적는다.
   받은 답은 출처와 관계없이 PR 코멘트로도 남긴다. PR이 아직 없으면(첫 실행) 결정 사항 없이 Step 4·5-1까지 한 뒤 코멘트를 남기고, 결정 사항을 넣어 한 번 더 커밋한다 — Step 5-3의 대상 커밋은 이 커밋이다. 이미 남긴 답은 다시 남기지 않는다.

```markdown
## 결정 기록

아래와 같이 답을 받아 반영했습니다.

- Q-01. <질문>
  - 답: <고른 선택지> (<덧붙인 말>)
  - 답한 사람: @<login>, <Jira 코멘트 링크 | 작업 세션>
```

### Step 3: 산출물 쓰기

양식은 플러그인 `templates/sdlc/<intent|spec|plan>.md`를 Read해 쓴다. 맨 위 표준 사본 표시 주석과 안내 HTML 주석은 지우고, 절 제목과 순서는 유지한다. 산출물에 코드 블록을 넣지 않는다(Step 4에서 스크립트가 확인한다).

- **intent.md**: 문제·기대 결과·영향 범위·제약·미결 질문. 해결 방법은 쓰지 않는다.
- **spec.md**: 등급, 이슈 링크, 참조(정책·도메인·용어 링크), 요구사항(버그면 "버그" 절 — "현재 동작"에 이슈의 재현 절차와 실제 결과를 그대로), 수용 조건 `AC-01`…(이슈의 AC를 검증 가능한 문장으로; 고객 요구사항 ID가 있으면 괄호로. 버그면 첫 조건은 `AC-01 [재현]: 이슈 재현 절차를 기본 설정 그대로 밟으면 <이슈의 기대 동작>` — 재현 절차에 없는 설정·사전 조건을 붙이지 않는다. 붙여야만 성립하면 Step 2.5 질문으로 묻는다), 범위 밖. "결정 사항"에는 기록이 있는 결정만 적는다(SD-COM-ART-010) — 형식 `- <내용>. 결정: @<login>(<코멘트 URL>, YYYY-MM-DD)`. AC가 15개를 넘으면 작업을 나눌지 Step 2.5 질문으로 묻는다.
- **plan.md**: 위험 신호(context `riskSignals`), 바뀌는 파일, 작업 순서(마지막은 지속 지식 옮기기 — 옮길 문서가 없으면 "없음"), 위험과 되돌리는 방법, 검증 방법(AC마다 테스트 이름이나 확인 방법 — test-write가 이 표로 테스트를 쓴다), 결정 기록(비워 둠). 양식에 없는 설계 절을 만들지 않는다. 구현에 필요한 설계는 작업 순서 항목에 결론만 적고, 오래 남을 결정은 ADR로 옮긴다.

산출물에 "승인됨" 같은 상태 문구를 쓰지 않는다. 승인은 PR 코멘트로만 기록된다.

**미결 질문**: 수용 조건이나 계획을 정하는 데 답이 필요한 질문은 spec·plan 파일에 두지 않고 Step 2.5로 묻는다(표준 spec 양식에는 미결 질문 절이 없고, 미결 질문이 남은 판을 승인하면 무엇을 승인했는지 흐려진다). intent의 미결 질문은 intent 양식의 "미결 질문" 절에 그대로 둔다(intent는 열린 질문을 담은 채 승인할 수 있다).

### Step 4: 커밋

이번에 만든 파일만 add한다.

```bash
python3 "<scripts>/sdlc-gate.py" lint --key <TASK-ID> work/<TASK-ID>/spec.md work/<TASK-ID>/plan.md   # exit 1이면 findings의 message대로 고치고 다시 실행. rule open-questions는 고치지 말고 Step 2.5로 묻는다
git add work/<TASK-ID>/spec.md work/<TASK-ID>/plan.md        # L3는 그 단계 파일 하나
git commit -m "docs(<TASK-ID>): spec·plan"                      # L3: "docs(<TASK-ID>): intent" 등
SHA=$(git rev-parse --short HEAD)
```

산출물을 고친 재실행이면 메시지 끝에 수정 사유를 붙인다(예: `docs(<TASK-ID>): spec AC-02 수정`). 승인 뒤 수정하면 앞선 승인은 무효가 된다는 것을 응답에 적는다(SD-COM-GAT-006).

### Step 5: draft PR과 승인 요청

1. `Read skills/_shared/pr-body.md` 후 push, draft PR 생성 또는 본문 갱신.

2. 승인자 계정: 프로젝트 `AGENTS.md` "## 승인자" 표의 `@계정`. intent·spec(L3)은 제품 책임자, plan은 작업 담당자(PR 작성자) — 위험 신호가 있으면 기술 책임자. 표가 없으면 PR 작성자·CODEOWNERS로 보고 경고를 코멘트에 넣는다. 승인자가 PR 작성자가 아니면 `gh pr edit feature/<TASK-ID> --add-reviewer <login>`.
2-1. **본인 승인 확인**: `python3 "<scripts>/sdlc-gate.py" check <TASK-ID> <plan|intent|spec>`. exit 0이고 출력 `mode`가 `self`면 승인을 요청하지 않는다. 3번 코멘트를 제목 `## 계획 요약`으로 바꾸고 "검토 후 승인하시면" 이하를 빼고 남긴다. 그 밖(exit 1)이면 3번대로 승인을 요청한다.
3. PR 코멘트(`gh pr comment feature/<TASK-ID> --body-file <파일>`):
   ```markdown
   ## 승인 요청: <spec·plan | intent | spec | plan>

   - 바뀌는 동작: <사용자나 호출자가 겪는 변화 1~3줄. 파일명 대신 동작으로>
   - 재현 결과: <버그 이슈만. "이슈 재현 절차를 그대로 밟으면: <화면에 보이는 결과>". 설정이 있어야 달라지면 "설정 없이: … / 설정하면: …">
   - 에이전트가 정한 것: <묻지 않고 정한 기본값·구현 선택 중 승인자가 알아야 할 것. 없으면 "없음">
   - 위험: <위험 신호 이름과 되돌리는 방법, 미확인 가정. 없으면 "없음">

   - 대상 커밋: <SHA>
   - 파일: work/<TASK-ID>/spec.md, work/<TASK-ID>/plan.md
   - 승인자: @<login> (<역할>)

   검토 후 승인하시면 아래 형식의 한 줄을 코멘트로 남겨 주세요. `<SHA>` 자리에 위 대상 커밋을 넣습니다.

       APPROVE <plan|intent|spec> <SHA>

   수정이 필요하면 코멘트로 알려 주세요. 파일을 고치면 새 커밋으로 다시 승인을 요청합니다.
   ```
   사람이 정해야 하는 것을 "에이전트가 정한 것"에 적어 넘기지 않는다 — Step 2.5로 묻는다. 바뀌는 동작, 재현 결과, 에이전트가 정한 것, 위험은 합쳐 12줄을 넘지 않는다. 세부는 spec·plan에 맡긴다. L2는 `APPROVE plan`이 spec·plan을 함께 승인한다. **PR 코멘트에는 실제 SHA를 형식 줄과 붙여 쓰지 않는다** — 그 줄은 승인 기록으로 읽히고, hook과 pms-cli가 막는다. 대신 Step 7 완료 요약(사용자에게 보이는 응답)에는 실제 SHA로 채운 줄을 준다. 승인자가 승인 코멘트에 새 질문이나 조건을 달면 그 승인은 쓰지 않는다 — 반영·커밋 후 다시 요청한다.

### Step 6: Jira 반영

```bash
python3 "<scripts>/pms-cli.py" attach <TASK-ID> work/<TASK-ID>/spec.md work/<TASK-ID>/plan.md --artifact
python3 "<scripts>/pms-cli.py" comment <TASK-ID> @<scratchpad md>
```

코멘트:
```markdown
## Approval Requested
- 산출물: <spec·plan | intent | spec | plan> (커밋 <SHA>)
- PR: <PR URL> (draft)
- 승인자: <역할> @<login>
- 원본은 저장소 `work/<TASK-ID>/`, 첨부는 사본입니다.
```
본인 승인이면 제목을 `## Plan Ready`로, 승인자 줄을 `- 승인: 본인 @<login> (질문 <n>건 답변 | 질문 없음)`으로 쓴다. 첨부 실패는 경고 1줄 후 계속한다.

### Step 7: context와 완료 요약

plan의 승인을 요청했거나 본인 승인으로 확정했을 때만(L2, L3 plan) `approach`를 기록한다. L3 intent·spec 단계와 "답변 대기"로 끝낸 경우에는 기록하지 않는다 — 다음 실행이 approach로 돌아와 답을 반영해야 하기 때문이다.

```bash
SCRIPT_NAME="context-update.py" OUT_VAR="CTX_UPDATE_PY"
# Read skills/_shared/script-lookup.md and execute its lookup block here
python3 "$CTX_UPDATE_PY" <TASK-ID> approach "-" \
    "<worktree>/.greenlight-context.json" \
    "<repoRoot>/.greenlight-context.json"
```

```
---
⏸ **승인 대기** — <TASK-ID> (<L2|L3>)

- 산출물: work/<TASK-ID>/<파일> (커밋 <SHA>)
- PR: <URL> (draft)
- 승인자: @<login> — 검토 후 PR에 아래 한 줄을 코멘트로 남깁니다

      APPROVE <plan|intent|spec> <SHA>

**Progress**: init → start → **approach(L2·L3) ⏸** → test-write → impl → verify → pr → done

**Next**: 승인 뒤 `/greenlight test-write <TASK-ID>` (L3 intent·spec 단계면 `/greenlight approach <TASK-ID>`로 다음 산출물)
---
```

승인 줄은 **실제 값으로 채운다** — `<plan|intent|spec>`은 이번에 승인을 요청한 산출물(L2는 `plan`), `<SHA>`는 Step 4의 `SHA`. 플레이스홀더를 남기지 않는다. 사용자가 그대로 복사해 쓴다.

본인 승인으로 확정한 경우(Step 5의 2-1):
```
---
✅ **계획 확정** — <TASK-ID> (<L2|L3>)

- 바뀌는 동작: <1~2줄>
- 답한 질문: <Q-NN 요지 → 고른 답. 없으면 "없음">
- 에이전트가 정한 것·위험: <있으면 한 줄씩 3줄까지. 없으면 "없음">
- 산출물: work/<TASK-ID>/<파일> (커밋 <SHA>) / PR: <URL> (draft)

**Progress**: init → start → **approach(L2·L3) ✓** → test-write → impl → verify → pr → done

**Next**: `/greenlight test-write <TASK-ID>` (L3 intent·spec 단계면 `/greenlight approach <TASK-ID>`로 다음 산출물). 방향을 바꾸려면 지금 알려 주세요.
---
```

답을 받지 못하고 멈춘 경우(Step 2.5-3):
```
---
⏸ **답변 대기** — <TASK-ID> (<L2|L3>)

- 질문 <n>건 — 답할 사람: @<login> (<Jira 코멘트 URL | 이 세션에서 답하기>)
- 답이 오면 `/greenlight approach <TASK-ID>`가 spec에 반영하고 승인을 요청합니다
---
```
