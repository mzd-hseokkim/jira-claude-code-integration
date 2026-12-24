# 공용 규약

모든 greenlight 스킬이 따르는 규칙. Claude Code와 Codex 등 다른 harness에서 같은 스킬을 쓰므로, harness마다 다른 부분은 여기서만 정한다.

## 언어

사용자 응답, 생성 문서, Jira 코멘트 본문은 한국어로 쓴다. 코드·변수명·브랜치명·파일명·명령어는 영어 그대로 둔다. Jira 코멘트의 섹션 제목(`##`, `###`)은 영어, 내용은 한국어.

문서, PR 본문과 코멘트, Jira 코멘트를 쓰기 전에 `skills/_shared/writing.md`를 Read해 따른다. 사용자 응답에도 같은 규칙을 적용한다.

## 이름

플러그인 이름은 greenlight이고 예전에는 jira-integration이었다. 옛 이름은 모두 계속 동작한다. 폴더에 `.jira-context.json`이나 `.jira-epic.json`이 있으면 그 파일이 `.greenlight-context.json`·`.greenlight-epic.json`이다. 새 이름으로 또 만들지 말고 그 파일을 읽고 쓴다. 스크립트에는 어느 이름을 넘겨도 있는 파일을 찾는다.

API 키는 메인 레포의 `.greenlight-credentials.json`에 있다. 이 파일은 읽지 않는다. 예전 설정은 context 파일에 키가 남아 있을 수 있으므로 메인 레포의 context를 볼 때는 Read나 `cat` 대신 `context-update.py --show <파일>`을 쓴다(접속 정보를 뺀다). worktree의 파일은 그대로 읽어도 된다.

## TASK-ID

인자로 받지 못했으면 다음 순서로 찾는다. 찾지 못했는데 그 단계에 필요하면 사용자에게 묻는다.

1. `git branch --show-current`가 `feature/<TASK-ID>`
2. 현재 디렉터리 이름이 `[A-Z]+-\d+`
3. `.greenlight-context.json`의 `taskId`

Easy Redmine 이슈는 `RM-1234`로 쓴다. 사용자가 `#1234`나 이슈 URL을 주면 `RM-1234`로 바꿔 모든 명령·브랜치·파일에 쓴다.

## Cache-First Fetch

context `cachedIssue.key === <TASK-ID>`이고 `fetchedAt`이 있으면 그 값을 쓰고 `pms-cli.py get`을 생략한다. 없으면 `get <KEY> --fields subtasks,issuelinks > <임시 파일>` 후 `context-update.py <KEY> - - <worktree ctx> --cache-issue <임시 파일>`로 저장한다. JSON을 직접 편집하지 않는다.

## 프로젝트 표준

산출물·테스트·코드는 프로젝트가 정한 설계·코딩·테스트 표준을 따른다. 표준은 루트 `AGENTS.md`(또는 `CLAUDE.md`)와, 바꿀 파일이 있는 폴더에서 루트까지의 `AGENTS.md`가 정하고 가리키는 문서다. 하위 폴더의 문서는 자동으로 실리지 않을 수 있으니 직접 Read한다. 이 스킬의 규칙(문서 위치, 억제 주석, 검사 명령)과 충돌하면 프로젝트 규칙을 따른다.

## 약속 장부

worktree context에 `ledger`가 있으면 단계 시작에 `skills/_shared/ledger.md`를 Read하고 되읽기를 한다. 사용자가 작업 지시를 주면 그 자리에서 장부에 기록한다(장부가 아직 없어도). 바꾸기·채우기와 단계 끝 대조도 그 문서를 따른다.

## 질문

스킬이 "멈추고 묻는다"고 한 지점의 질문은 `context-update.py --questions`로 기록한다. `artifact`에는 단계 이름(`test-write`·`impl`·`verify`)을, `class`·`classReason`에는 `skills/_shared/question-class.md`의 분류를 넣는다. 대화 세션이면 그 자리에서 "사람에게 묻기"(아래 표)로 답을 받아 기록하고, auto의 단계 에이전트면 기록만 하고 `result=awaiting_answers`로 끝낸다.

단계를 시작할 때 context `questions`에서 `artifact`가 이 단계이거나 `test-dispute`·`decision`이고 `answer`가 있는 항목을 읽는다. 사람이 정한 답이므로 따른다.

고르면 plan에 적힌 선택이 바뀌는 선택지는 `effect` 맨 앞에 `plan 변경:`을 붙인다. 그런 선택지나 `decision`의 "바꾼다"를 사람이 골랐을 때만 plan "결정 기록"에 답한 사람과 출처(Jira 답이면 URL)를 적고 바꾼다. 표시 없이 고른 답이 plan과 다르면 plan을 고치지 말고 바꾸기로 다룬다(`skills/_shared/ledger.md`).

## Lint

test-write·impl·fix가 바꾼 파일에 lint를 돌릴 때 명령은 이 순서로 정한다.

1. 바꾼 파일과 가장 가까운 `AGENTS.md`가 lint·format 명령이나 기준(예: 경고 0건)을 정했으면 그것을 따른다.
2. 없으면 바꾼 파일과 가장 가까운 `package.json`·`pyproject.toml`·`pom.xml`·`build.gradle*`이 있는 폴더를 패키지 루트로 보고 `bash <scripts>/detect-lint.sh <패키지 루트>`를 1회 호출한다(`LINT <name> <cmd>` / `FORMAT <name> <cmd>` / `NONE`). 출력 명령은 그 패키지 루트에서 실행한다. 패키지 루트에서 `NONE`이면 저장소 루트로 한 번 더 호출한다.
3. 파일 단위로 돌릴 수 있는 명령이면 바꾼 파일만 넘긴다. 여러 패키지에 걸치면 패키지마다 한 번씩 돌린다.

## 프로젝트 스코핑

기본 프로젝트(`JIRA_DEFAULT_PROJECT` 또는 설정의 `project`)가 있으면 모든 검색에 그 프로젝트 조건이 들어간다(`pms-cli.py`의 `find`·`search`가 자동으로 넣는다). 스킬은 `find`를 쓴다. JQL(`search`)은 Jira에서만 되고, 사용자가 JQL로 물을 때만 쓴다.

## PMS

이슈는 Jira나 Easy Redmine에 있다(`.greenlight-context.json`의 `pms`). 차이는 `pms-cli.py`가 처리하므로 스킬은 구분하지 않는다. 이 문서들의 "Jira"는 설정된 PMS를 뜻한다. 지원하지 않는 기능은 `pms-cli.py`가 오류로 알린다 — 다른 방법으로 우회하지 않고 사용자에게 알린다.

## harness 차이

| 항목 | Claude Code | 도구가 없는 harness(Codex 등) |
|---|---|---|
| 사람에게 묻기 | `AskUserQuestion` | 질문과 번호 선택지를 텍스트로 쓰고 턴을 끝낸다. 답을 받기 전에 다음 단계로 가지 않는다 |
| 임시 파일(`<scratchpad>`) | 세션 scratchpad | OS 임시 디렉터리(`python3 -c "import tempfile;print(tempfile.gettempdir())"`). 레포 안에 만들지 않는다 |
| 다음 단계 안내(`/greenlight <action> <KEY>`) | 그대로 | `$greenlight-<action> <KEY>` |
| 작성 도구 기록(PR 본문, 검증 서명) | `Claude Code` | 지금 실행 중인 harness 이름(예: `Codex`) |
| auto | Workflow | worktree 터미널에서 `node <scriptsDir>/auto-codex.js <KEY>` (단계마다 새 `codex exec`) |
| loop | 지원 | 지원 안 함. 태스크마다 auto나 단계 스킬을 쓴다 |

**묻지 않는 실행**: 환경 변수 `GREENLIGHT_HEADLESS=1`(옛 이름 `JIRA_TASK_HEADLESS=1`)이면(외부 실행기가 `claude -p`로 돌리는 경우) 사람이 세션에 없다. 어떤 스킬도 `AskUserQuestion`을 부르거나 답을 추정하지 않는다. auto는 사람에게 묻지 않고 질문을 Jira 코멘트로 남긴 뒤 반환한다(`auto-run.py`). 결과 계약은 `docs/run-log/README.md` "외부 실행기 계약".
