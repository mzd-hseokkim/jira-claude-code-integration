# Changelog

`jira-integration` 플러그인의 주요 변경 이력입니다. 형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를, 버전은 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다. 자잘한 패치가 이어진 구간은 버전 범위로 묶어 요약했습니다.

## [Unreleased]

### Changed
- GitHub 저장소 이름을 `jira-claude-code-integration`에서 `greenlight`로 바꿨다. 옛 주소로 등록한 마켓플레이스도 그대로 설치·업데이트된다. 마켓플레이스 이름(`@jira-claude-code-integration`)은 그대로다.

## [1.1.1] - 2026-12-26

### Fixed
- Jira에서 `link Blocks A B`가 "A가 B를 막는다"가 아니라 반대로 저장됐다(0.59.0부터). `/greenlight create`가 만든 선후 관계도 뒤집혔을 수 있으니, 이미 만든 `Blocks` 링크는 Jira 화면에서 확인한다. Easy Redmine은 해당하지 않는다.
- Easy Redmine을 쓰는데도 무인 실행의 안내가 "Jira 코멘트에 답합니다"라고 나왔다. 실행 결과와 오류 안내를 "이슈"로 바꿨다.
- `init`이 worktree의 `.gitignore`를 고치고 커밋하지 않아, 첫 검증이 "커밋하지 않은 파일"로 실패하고 수정이 한 번 더 돌 수 있었다. 이제 이 컴퓨터의 `info/exclude`에 적는다.

### Changed
- README의 준비물, 연결, 이슈 연계 설명을 Jira와 Easy Redmine에 모두 맞게 고쳤다. 사용자 매뉴얼과 자동 실행 가이드에도 새 이름, Easy Redmine 연결, API 키 저장 위치를 적었다.

## [1.1.0] - 2026-12-24

### Changed
- API 키를 메인 레포의 `.greenlight-credentials.json`에 따로 저장한다(본인만 읽는 권한, git 제외). 에이전트가 작업 목록을 읽다가 키를 세션 기록에 남기는 일을 막기 위해서다. 주소·계정·프로젝트는 그대로 context 파일에 있다.
- 예전 설정처럼 context 파일에 든 키도 계속 읽는다. `/greenlight init`·`loop`·`setup`과 `config set`이 키 파일로 옮기고, `pms-cli.py config split-key`로 바로 옮길 수 있다. 옮긴 뒤 1.1.0보다 낮은 버전으로 되돌리면 그 버전에서 키를 다시 등록해야 한다.

## [1.0.1] - 2026-12-24

### Changed
- 플러그인을 옛 이름 `jira-integration`으로도 계속 업데이트하고 설치할 수 있다. 마켓플레이스에 `greenlight`와 `jira-integration`을 함께 올렸고 내용은 같다. 1.0.0의 `renames` 방식은 옛 이름으로 업데이트하면 "not found"로 실패해 뺐다. 둘 중 하나만 설치한다.
- 셸 함수 `jira-auto`·`jira-auto-loop`는 옛 이름으로 설치했으면 바꾸지 않아도 된다.

### Fixed
- 설치 폴더에서 스크립트를 찾을 때 `greenlight`와 `jira-integration`을 모두 보고, 폴더 이름이 아니라 버전으로 최신을 고른다.

## [1.0.0] - 2026-12-24

### Changed
- 플러그인 이름을 `jira-integration`에서 **greenlight**로 바꿨다. Jira만 다루지 않고, 에이전트가 이슈를 끝까지 진행하되 사람이 허락해야 다음으로 넘어간다는 뜻이다. 설치된 플러그인은 마켓플레이스를 업데이트하면 새 이름으로 바뀐다(`renames`, Claude Code 2.1.193 이상. 실제 설치본에서 바뀌는 것은 아직 확인하지 않았다). **1.0.1에서 바뀜**: `renames`를 빼고 옛 이름으로도 업데이트한다. 마켓플레이스와 저장소 이름은 그대로다.
- 명령은 `/greenlight` 하나로 모았다(`setup`과 `dashboard` 포함). 새 이름: 스킬 `greenlight-*`, 파일 `.greenlight-context.json`·`.greenlight-epic.json`, 스크립트 `pms-cli.py`·`context-update.py`·`pms-attach.sh`, 환경 변수 `GREENLIGHT_HEADLESS`·`GREENLIGHT_GATE_BYPASS`·`GREENLIGHT_GUARD_LOG`.
- 옛 이름은 모두 계속 동작한다: `/jira`, `/jira-task`, `$jira-task-*`, `.jira-context.json`, `.jira-epic.json`, `jira-cli.py`, `jira-context-update.py`, `jira-attach.sh`, `JIRA_TASK_HEADLESS`, `JIRA_PHASE_GATE_BYPASS`, `JIRA_GUARD_LOG`, `~/.claude/jira-integration/`. 옛 이름의 파일이 있으면 옮기지 않고 그 파일을 계속 쓴다. 승인 차단과 단계 검사는 옛 이름과 새 이름을 모두 본다.
- 셸 함수 `jira-auto`·`jira-auto-loop`는 옛 설치 경로를 가리키므로 README의 새 함수로 바꿔야 한다(**1.0.1에서 바뀜**: 옛 이름으로 설치했으면 그대로 쓴다). 옛 명령 이름을 계속 쓰는 방법도 README에 있다.

### Added
- 옛 이름의 context 파일이 있는 폴더에 새 이름으로 또 만들려 하면 훅이 막는다. 새 context 파일이 무시 목록에 없으면 이 컴퓨터의 `info/exclude`에 적어 자격증명이 커밋되지 않게 한다.
- `context-update.py --show <파일>`: 접속 정보를 뺀 context를 출력한다. `status`와 `loop`가 메인 레포의 context를 통째로 읽어 API 키가 세션 기록에 남을 수 있었다. `init`과 `loop`가 큐를 직접 고칠 때는 아직 파일을 읽는다.

## [0.106.0] - 2026-12-24

### Added
- (experimental) `/jira-task` 스킬을 Easy Redmine 이슈에도 쓸 수 있다. `/jira setup`에서 Easy Redmine을 고르면 연결, 기본 프로젝트, 유형·우선순위·상태 이름 대응까지 정한다. L1 일감 한 건을 start부터 무인 실행, PR 머지, done까지 끝냈다. L2·L3 일감과 `create`·`init`·`report`·`pr` 스킬은 아직 실행해 보지 않았다. 대시보드는 Jira만 지원한다.
- `jira-cli.py transition <KEY> @progress|@review|@done`: 상태 이름을 몰라도 역할로 옮긴다. 이미 그 상태면 그대로 둔다.
- `jira-cli.py url <KEY>`, `find`·`active-sprints`의 `--project`, Easy Redmine용 `config project|options|map`.

### Changed
- 스킬이 JQL 대신 `find`·`children`·`active-sprints`를 쓴다. "미완료"는 상태 이름(Done, Closed)이 아니라 완료 분류로 판단한다.
- 태그를 저장하지 않는 Easy Redmine에서는 마지막 `## SDLC Level` 코멘트의 등급을 라벨로 읽는다.
- Easy Redmine으로 정한 레포에서는 대시보드가 남아 있는 Jira 자격증명이나 환경 변수를 쓰지 않는다.

## [0.105.0] - 2026-12-24

### Added
- (experimental) `jira-cli.py`로 Easy Redmine에 쓸 수 있다: `create`·`update`·`comment`·`transition`·`assign`·`link`·`epic-link`·`attach`. 서버가 저장하지 않은 필드도 성공으로 답하는 일이 있어, 쓴 뒤 다시 읽어 다르면 오류나 `warnings`로 알린다. 태그를 저장하지 않는 인스턴스에서는 라벨을 기록하지 못한다. 유형과 우선순위 이름은 `easyredmine` 블록의 `trackers`·`priorities`로 바꿔 쓸 수 있다. `/jira-task` 스킬은 아직 Jira 기준이다.

### Changed
- `epicTracker` 설정 대신 `trackers`(예: `{"Epic": "일감"}`)를 쓴다.

### Fixed
- `guard-approval.js`가 HTML 본문의 `<p>` 등 태그 바로 뒤에 쓴 답·위임·수정 요청 줄을 막지 못했다.

## [0.104.1] - 2026-12-23

### Fixed
- Easy Redmine 조회를 실제 인스턴스에서 확인하고 다른 점을 고쳤다. 줄을 나누는 태그 없이 링크만 든 코멘트에서도 줄을 구분하고, 서버가 `http://`로 준 이슈·첨부 주소를 설정한 `https://` 주소로 읽는다.
- Easy Redmine에서 볼 권한이 없는 하위작업이 있으면 `children`이 이유 없이 403으로 끝났다. 이제 어느 이슈인지 알린다.
- 기간이 지났는데 닫지 않은 신형 스프린트는 안내하지 않는다.

## [0.104.0] - 2026-12-23

### Added
- (experimental) `jira-cli.py`가 Easy Redmine을 조회할 수 있다. `config set --pms easyredmine <url> <apiKey|-|@파일> [project]`로 연결하면 `get`·`find`·`children`·`transitions`·`whoami`·`projects`·`download`와 답·수정 요청 읽기가 `RM-1234` 키로 동작한다. 코멘트 쓰기와 상태 변경 등은 아직 지원하지 않고 오류로 끝난다. 스킬도 아직 Jira 기준이다. API 문서를 본뜬 가짜 응답으로만 확인했고 실제 Easy Redmine에 요청한 기록은 없다.
- `jira-cli.py active-sprints`: 보드를 고르지 않고 기본 프로젝트의 진행 중인 스프린트를 찾는다.
- `AGENTS.md` 승인자 표에 `(easyredmine: <사용자 ID>)`를 적을 수 있다.

### Fixed
- 서버가 JSON이 아닌 응답(로그인 화면 등)을 주면 `jira-cli.py`가 Python 오류를 그대로 출력했다. 이제 주소를 확인하라고 알린다.

## [0.103.0] - 2026-12-23

### Added
- `jira-cli.py`에 `find`(JQL 없이 `--mine --open --parent --type --text --sprint` 조건으로 검색)와 `children`(하위작업의 완료 여부·선행 작업·라벨)을 더했다.

### Changed
- Easy Redmine 등 다른 PMS를 붙일 수 있게 Jira 전용 코드(REST 경로, 응답 해석, 본문 변환)를 `scripts/pms/jira.py`로 나눴다. 아직 Jira만 지원하고, 기존 명령의 사용법과 출력은 그대로다.
- README와 매뉴얼의 준비물에 `python3` 명령이 필요하다고 적고, Windows용 `jira-auto-loop` 함수도 `python3`를 부르게 맞췄다. 전에는 `python --version`만 확인해 `python3`가 없는 PC를 걸러내지 못했다.
- README와 매뉴얼에 `jira-auto`·`jira-auto-loop`의 기본 출력이 텍스트라는 것과, `--json`에서 JSON만 보거나 파일로 저장하는 명령을 적었다.

## [0.102.0] - 2026-12-22

### Added
- (experimental) 부모 이슈의 하위작업을 의존 순서대로 끝까지 무인 실행하는 `auto-loop.py`(`jira-auto-loop`)를 더했다. 통합 브랜치 `feature/<부모 KEY>`를 만들고, 검증을 통과한 하위작업을 하나씩 합친 뒤 기본 브랜치로 가는 draft PR을 연다. 답을 기다리거나 실패한 작업이 있으면 거기에 의존하는 작업만 멈춘다. 최종 PR의 머지는 사람이 하고, 머지한 뒤 다시 실행하면 하위작업을 Jira 완료로 옮긴다. 사용법과 주의할 점은 README에 있다. 실제 Jira와 GitHub에서 끝까지 실행한 기록은 아직 없다.

### Changed
- hands-on 매뉴얼에 하위작업 순차 실행 절을 더하고, 사용량 한도에서 무인 실행기가 기다렸다가 이어 가는 동작을 적었다.

## [0.101.2] - 2026-12-22

### Fixed
- 승인자가 다른 사람인 L2 작업은 PR에서 승인해도 무인 실행기(`auto-claude.js`, `jira-auto`)가 이어서 실행하지 않고 대기 시간이 끝날 때까지 기다렸다. L2에는 없는 spec 단독 승인까지 확인했기 때문이다. 이제 plan 승인만 확인한다.
- 다른 작업 위에 쌓은 PR이 앞 작업의 브랜치로 머지되면 기본 브랜치에 들어가지 않았는데도 완료로 처리될 수 있었다. 이제 `merged_to_stack`으로 구분하고, 앞 작업의 PR이 기본 브랜치에 머지된 뒤에 완료한다.
- 무인 실행기와 Codex 실행기에 이슈 키를 여러 개 주면 알리지 않고 마지막 것만 실행했다. 이제 오류로 끝낸다.

## [0.101.1] - 2026-12-22

### Fixed
- 무인 실행기가 사용량 한도나 네트워크 오류로 끊기면 "실행 결과가 run-log에 남지 않았습니다"로 끝나고, 한도가 풀릴 때까지 다시 실행해도 같은 오류만 나왔다. 이제 한도가 풀리는 시각까지 기다렸다가(네트워크·서버 오류는 간격을 늘려 가며) 멈춘 단계부터 이어서 실행한다. 풀리는 시각이 `--wait-hours`보다 뒤면 그 시각을 알리고 끝낸다.
- 결과를 얻지 못하고 끝날 때 짐작 대신 실제 원인(인증 오류, 비용 상한 등)을 보여 준다.

## [0.101.0] - 2026-12-22

### Added
- 무인 실행기(`auto-claude.js`, `jira-auto`)에 `--json`을 더했다. 표준 출력에는 JSON 이벤트만 한 줄에 하나씩 나오고, 사람이 읽는 출력은 stderr로 나간다. 마지막 이벤트 `finished`의 `outcome`으로 완료, 대기, 사람 확인, 오류, 중지를 구분한다. 전에는 텍스트뿐이고 종료 코드 0이 완료와 대기에 같이 쓰여, 다른 프로그램이나 에이전트가 결과를 판정할 수 없었다. 옵션이 없을 때의 출력과 종료 코드는 그대로다. 형식은 `docs/run-log/README.md`에 있다.

## [0.100.0] - 2026-12-22

### Added
- 자동 실행이 검증을 통과했어도 경고(Warning)가 하나라도 있으면 목록과 함께 고칠지 묻고 답을 기다린다. 무인 실행이면 Jira 코멘트로 묻고, 답이 달리면 무인 실행기가 이어서 처리한다. "고친다"면 수정하고 재검증하며, 메모로 일부만 고를 수 있다. "그대로 둔다"면 리뷰 요청 준비로 끝나고 같은 경고를 다시 묻지 않는다. 전에는 건수만 나오고 바로 끝나 무엇을 어떻게 할지 정할 곳이 없었다.

### Changed
- 검증 미통과 질문에 함께 나온 경고도 적는다.
- 여러 줄짜리 질문을 Jira에 올릴 때 딸린 목록을 질문 아래로 들여 쓴다. 전에는 목록이 다른 질문처럼 보이고 분류 표시가 마지막 줄에 붙었다.
- `verify` 기록에 경고 목록(`verifyResult.warnings`)이 필요하다. 없거나 검증 결과의 경고 건수보다 적으면 기록이 거부된다.

### Fixed
- 검증까지 끝난 작업을 다시 실행하면 완료 출력에 수용 조건 수치가 빠졌다. 앞선 검증의 수치를 보여 준다.

## [0.99.3] - 2026-12-22

### Fixed
- Pro 요금제에서 무인 실행기(`auto-claude.js`)가 "Workflow 도구가 없다"며 시작하지 못했다. Claude Code는 Pro에서 dynamic workflows를 기본으로 꺼 두므로 실행기가 `enableWorkflows`를 켜서 띄운다. 대화 세션이나 직접 부르는 `claude -p`에서는 `/config`의 Dynamic workflows를 켠다.

### Changed
- hands-on 매뉴얼 본문에 0.97.3~0.99.0의 동작을 더했다. 실행 근거 없는 수용 조건의 미확인 판정, 검증 미통과 질문과 선택지별 결과, 무인 실행기의 작업 파일·종료 수치 출력이 들어간다.

## [0.99.2] - 2026-12-21

### Changed
- 자동 실행에서 L2·L3의 테스트 작성(테스트 이견 판정, 빠진 테스트 추가 포함)을 opus로 돌린다. 테스트가 틀리면 구현 세션이 고칠 수 없어 이견과 질문으로 번지기 때문이다. L1과 구현·수정은 sonnet 그대로다.

## [0.99.1] - 2026-12-20

### Fixed
- 수정 세션이 다 고치고도 전체 검사를 다시 돌리지 않았으면 재검증 없이 "검증을 통과하지 못했습니다" 질문이 올라갔다. 수정이 수렴했다고 보고하면 재검증이 판정한다. 수렴하지 못해 올라가는 질문은 목록을 "고치려던 항목"으로 적는다.
- 검사가 제한 시간을 넘기면 그때까지의 출력이 버려져 어느 검사가 오래 걸렸는지 알 수 없었다. 출력을 파일로 받아 시간 초과여도 마지막 줄들을 남긴다.
- 제한 시간을 넘기고도 남아 있던 검사 실행(PC 절전 뒤 등)을 새 검증이 이어받았다. 오래된 실행은 끝내고 새로 띄운다.
- 승인 보호 hook이 `--body-file c.md;`처럼 경로 뒤에 붙은 `;`까지 파일명으로 읽어, 있는 파일을 읽지 못했다고 거부했다.
- 검증 단계가 검사 결과를 파일로 받으려다 hook에 막혀 검사를 여러 번 다시 띄웠다. 결과를 파일로 받지 않는다.
- 테스트 이견을 판정하거나 빠진 테스트를 더하러 온 테스트 작성 세션이 역할 표시 없이 시작해 테스트 파일 쓰기가 막혔다. 실행 지시에 역할 표시 명령을 넣는다.
- 검증 미통과 질문에 선택지 대신 직접 쓴 답이 고칠 것에 들어가지 않았다.

## [0.99.0] - 2026-12-19

### Changed
- 자동 실행이 검증을 통과하지 못한 채 말없이 끝나지 않는다. 두 번 고쳐도 통과하지 못하거나, 수정이 lint·typecheck·테스트를 통과시키지 못하거나, 이슈가 "미해결"이면 남은 항목을 질문으로 올린다. "한 번 더 고친다"고 답하면 남은 항목부터 다시 고치고 답에 덧붙인 글도 고칠 것에 넣는다. "직접 본다"고 답하면 자동 실행을 끝내고(`handed_over`), 직접 고쳐 커밋한 뒤 다시 실행하면 처음부터 검증한다. 전에는 `scope_shortfall`·`fix_exhausted`·`fix_unconverged`로 끝나 사람이 `FIX`를 쓸 때까지 서 있었다.
- 미충족이나 Critical이 많아도 수정을 건너뛰지 않는다. 전에는 미충족 2건 이상이면서 30% 초과이거나 Critical 3건 이상이면 수정 없이 끝났다. 이슈 "미해결"만 수정 없이 질문으로 간다.
- 검증이 빠졌다고 본 테스트는 테스트 작성 세션이 먼저 더한 뒤 수정으로 넘어간다. 수정 중에 나온 테스트 이견도 구현 단계처럼 테스트 작성 세션이 먼저 판정하고, 그 뒤에도 남은 것만 질문이 된다. 전에는 수정 세션이 테스트를 쓸 수 없어 바로 사람에게 물었다.

### Fixed
- 검증 세션이 미통과를 실행 실패로 보고하면 자동 실행이 수정 단계로 넘어가지 않고 `aborted`로 끝났다. 판정 수치와 고칠 항목이 같이 왔으면 미통과 판정으로 보고 수정과 재검증으로 이어 간다.

## [0.98.0] - 2026-12-19

### Changed
- 검증이 코드 읽기만으로는 수용 조건을 충족이라 판정하지 않는다. 실행해서 얻은 근거(테스트 실행, 명령 출력, 화면·값 비교)가 없으면 미확인이다. 수용 조건이 여러 경우를 묶었으면 경우마다 본다. 검증 결과 표에 코드 읽기만 근거로 적힌 충족이 있으면 검증 기록이 거부된다. 전에는 테스트가 없는 경우를 "코드상 맞아 보인다"로 충족 처리해 구현되지 않은 동작이 통과했다.
- plan이나 spec이 적어 둔 테스트가 없으면 그 수용 조건은 미충족이다. 전에는 Warning으로 남아 검증을 통과했다.
- 무인 실행기가 리뷰 요청 준비로 끝날 때 수용 조건 수치와 Warning 건수를 보여 주고, 미확인이나 Warning이 있으면 검증 결과의 "직접 확인할 것"을 출력한다. 전에는 "리뷰 요청 준비됨"만 나와서 사람이 봐야 할 것이 남았는지 알 수 없었다.
- hands-on 문서와 자동 실행 가이드를 0.97.2 기준으로 맞췄다. `jira-auto` 명령을 만드는 방법(Windows PowerShell, macOS zsh)과 시작 카드 설명을 넣었다.

## [0.97.3] - 2026-12-19

### Changed
- 무인 실행기의 진행 표시에 커밋 전 작업 파일을 보여 준다. 새로 바뀐 파일은 `작업 파일: …`로 바로 알리고, 이미 알린 파일을 다시 고친 것은 5분마다 나오는 "진행 중" 줄에 `그동안 수정: …`으로 붙인다. 전에는 test-write처럼 커밋 전까지 오래 걸리는 단계에서 "새 커밋·단계 기록 없음"만 이어져 일을 하는지 알 수 없었다.

## [0.97.2] - 2026-12-19

### Fixed
- auto에서 질문 하나가 두 번 올라가던 문제. 단계가 질문을 기록하고 멈추면서 그 질문의 설명을 결정 요청 칸에도 적으면, 같은 내용이 "계획이나 약속에 적힌 선택을 바꿀까요?"라는 두 번째 질문으로 한 번 더 올라갔다. 질문을 남기고 멈춘 단계의 결정 요청 칸은 읽지 않는다.

## [0.97.1] - 2026-12-19

### Changed
- 무인 실행기가 시작할 때 카드를 보여 준다. 플러그인 이름과 버전, 작업과 등급, 다음에 할 단계, 끝난 단계, 브랜치, worktree, 실행 설정이 들어간다. 전에는 작업 키와 경로만 나와서 어느 버전이 도는지 알 수 없었다.
- README에 `jira-auto` 명령을 만드는 방법을 Windows PowerShell과 macOS zsh로 나눠 적었다. PowerShell 함수는 수정 시각 대신 버전 번호로 최신 실행기를 고른다.

## [0.97.0] - 2026-12-19

### Added
- 빠른 검사. 구현을 기록하기 전과 검증을 시작할 때 포맷처럼 값싼 검사를 먼저 돌린다. 명령은 `AGENTS.md` "## 프로젝트 정보"의 `- 빠른 검사 명령: <명령>`이고, 없으면 프로젝트가 선언한 포맷 도구를 바뀐 파일에만 돌린다. 실패하면 구현이 완료로 기록되지 않는다. 전에는 포맷 하나가 어긋나도 5분짜리 전체 검사 뒤에야 드러나 검증과 수정을 한 바퀴 더 돌았다.

### Changed
- 검증이 전체 검사를 띄워 둔 채 수용 조건을 판정한다. 전에는 검사가 끝난 뒤에 판정을 시작했다. 검사가 실패해도 판정 결과를 버리지 않고 함께 보고해서, 수정 한 번에 둘 다 고친다.
- 수정 뒤 재검증은 직전에 실패한 항목을 먼저 본다. 아직 남은 것이 있으면 전체 검사를 기다리지 않고 바로 수정으로 돌아간다.
- 수정 단계가 고친 뒤 빠른 검사도 돌린다.

## [0.96.0] - 2026-12-19

### Added
- 수정 요청(`FIX <고칠 것>`)을 Jira 이슈 코멘트에 남길 수 있다. 전에는 PR에 남긴 것만 읽어서, 질문과 답은 Jira에서 하고 수정 요청만 PR로 가야 했다. 작업 담당자와 승인자 표에 Jira 계정이 적힌 사람의 요청을 인정하고, 고친 뒤 Jira에 `Fix Result` 답글을 달고 PR에도 받은 요청과 결과를 기록한다. PR의 `FIX`는 전과 같이 읽는다.
- 검증 미통과(`scope_shortfall` 등)로 멈춘 작업도 Jira에 `FIX`를 남기고 다시 실행하면 수정부터 이어 간다. PR이 없는 작업에서도 된다.
- `jira-cli.py fixes pull <KEY>`, `sdlc-gate.py pr-state`의 `fixRequests`가 Jira의 요청도 센다(loop가 대상을 고를 때 쓴다).

### Changed
- 에이전트는 `FIX`로 시작하는 줄이 든 Jira 코멘트를 쓸 수 없다(jira-cli가 거부).

## [0.95.5] - 2026-12-19

### Fixed
- 무인 실행기가 검증 미통과로 멈췄을 때 원인을 `-`로만 보여 주던 문제. 수용 조건 수치(미충족·미확인·Critical), 멈춘 이유, 지적이 적힌 곳(Jira의 Verification 코멘트와 `work/<KEY>/evidence/verification.md`), 다음에 할 일을 출력한다.

## [0.95.4] - 2026-12-18

### Added
- 무인 실행기가 실행 중에 진행 상황을 보여 준다. 단계의 시작과 결과(멈춘 이유 포함), 지금 하는 일(테스트 작성·구현·검증), 새 커밋을 그때그때 출력하고, 5분 동안 변화가 없으면 진행 중이라고 알린다. 전에는 실행이 끝날 때까지 아무것도 나오지 않았다.

### Changed
- 구현 중 테스트 이견을 테스트 작성 세션이 한 실행에서 세 번까지 판정한다. 테스트를 고친 뒤 구현이 다른 테스트로 이견을 올리면 다시 판정하고, 테스트가 맞다는 판정 뒤에도 이견이 올라오거나 세 번을 채우면 사람에게 묻는다. 전에는 한 번만 판정해서, 옛 모델에 기댄 테스트가 여러 파일에 흩어져 있으면 발견될 때마다 질문이 올라왔다. 사람이 고치기로 답한 뒤 올라온 이견도 같은 방식으로 판정한다.
- 테스트 작성 세션이 이견으로 테스트를 고칠 때 같은 원인으로 깨질 다른 테스트와 픽스처를 저장소 전체에서 찾아 함께 고친다.

## [0.95.3] - 2026-12-18

### Fixed
- Jira에서 답글로 답하면 줄 앞에 사람 언급이 붙는데(`@이름 답 줄`), 이 답을 읽지 못하고 알림도 없이 계속 기다리던 문제. 언급 뒤에 이어 쓴 답과 위임 줄도 읽는다. 에이전트가 같은 모양으로 쓰는 것은 훅과 jira-cli가 막는다.

## [0.95.2] - 2026-12-18

### Fixed
- 테스트 이견이 올라온 뒤 사람이 테스트를 직접 고쳐 커밋하고 "테스트를 고친다"로 답하면, 다시 돈 테스트 작성 단계가 더 고칠 것이 없어 "커밋이 없다"로 멈추던 문제. 커밋이 있었는지는 답을 반영한 때가 아니라 이견이 올라온 때부터 센다.

## [0.95.1] - 2026-12-18

### Changed
- 구현 중에 테스트가 틀렸다는 보고가 나오면 사람에게 묻지 않고 테스트 작성 세션이 명세를 기준으로 정한다. 틀렸으면 고쳐 커밋하고, 맞으면 이유를 붙여 구현으로 돌려보낸다. 그 뒤에도 같은 보고가 올라올 때만 양쪽 의견과 함께 질문이 된다. 전에는 보고마다 "테스트를 고칠까요?"를 물었다. 검증 뒤 수정 단계에서 나온 보고는 전처럼 질문이 된다.

### Fixed
- "테스트를 고친다"고 답해도 다시 돈 테스트 작성 단계가 아무것도 고치지 않고 끝나, 같은 질문이 되풀이되던 문제. 이제 무엇을 고칠지 실행 지시에 넘기고, 답한 뒤로 커밋이 없으면 테스트 작성 단계가 기록되지 않아 원인을 보여 주고 멈춘다.
- 무인 실행기가 답변 대기 안내에 늘 `ANSWER Q-01 <번호>`를 예로 보여 주던 것을 실제로 답을 기다리는 질문 번호로 바꿨다. 예를 그대로 옮겨 적으면 다른 질문의 답으로 읽혀 무시됐다.
- 무인 실행기가 기다리는 동안 반영하지 않은 답이 있으면 이유와 답을 기다리는 질문 번호를 알린다. 전에는 아무 표시 없이 계속 기다렸다.

## [0.95.0] - 2026-12-18

### Added
- 무인 실행기 `scripts/auto-claude.js`. `node <plugin>/scripts/auto-claude.js <KEY>` 한 줄로 `claude -p "/jira-task auto <KEY>"`를 무인 실행 설정(환경 변수, 권한, 비용 상한)과 함께 실행한다. 질문이나 승인을 기다리며 멈추면 LLM 없이 재개 신호만 확인하다가 답이나 승인이 달리면 이어서 실행한다. 일시적인 오류는 세 번까지 다시 실행하고, 실행마다 시간과 비용을 출력한다. 전에는 환경 변수 두 개와 옵션을 직접 적고, 멈출 때마다 같은 명령을 손으로 다시 실행해야 했다.

### Changed
- 사용법 가이드와 hands-on 매뉴얼에 사전 질문(`refine`) 사용법을 더했다.

## [0.94.0] - 2026-12-18

### Added
- PR에 `FIX <고칠 것>`을 남기면 다음 `/jira-task loop`나 `auto`가 읽어 수정하고 재검증한 뒤 답글을 단다. 코드 줄에 단 코멘트, PR 코멘트, 리뷰 본문을 모두 읽는다. 작업 담당자와 코드 오너, 승인자 표의 계정만 인정하고, 에이전트가 이 줄을 쓰는 것은 훅이 막는다. 전에는 실행한 세션에서 말해야만 했고, 무인 실행과 loop에는 수정 요청을 전달할 방법이 없었다.
- 중단된 실행이 다시 실행하면 될 실패인지 알린다(`retryable`). 사용량 한도, 네트워크 오류, sub-agent 비정상 종료가 해당한다. loop는 이런 태스크를 격리하지 않고 한 번 더 부른다.
- Jira와 GitHub 읽기는 일시적인 오류면 간격을 두고 세 번까지 시도한다. 코멘트 작성처럼 두 번 실행되면 안 되는 요청은 다시 보내지 않는다(요청 한도 초과 응답은 예외).
- Codex runner의 단계마다 제한 시간을 둔다(`--stage-timeout <분>`, 기본 90분). 넘으면 그 단계가 띄운 프로세스까지 끝낸다.
- `/jira-task loop`와 `refine`도 `JIRA_TASK_HEADLESS=1`이면 묻지 않는다. 등급이 없는 태스크는 "등급 확정 대기"로 넘기고 질문은 Jira에 올린다.
- 같은 worktree에서 `/jira-task auto`를 두 번 실행하면 뒤의 실행은 `already_running`으로 바로 끝난다. 중단된 실행의 잠금은 다음 실행이 회수한다. 실행 앞뒤의 처리(잠금, 답 반영, 질문 게시, 실행 기록)는 새 스크립트 `auto-run.py`가 하고, Claude Code와 Codex가 같이 쓴다.
- `jira-cli.py answers ask <KEY>`: 답 없는 질문을 이슈 코멘트 하나로 올린다. 무인 실행과 Codex runner도 이 명령으로 묻는다.
- run-log 한 줄에 auto가 어디서 왜 멈췄는지 남긴다: `stoppedAt`(멈춘 단계), `awaitingKind`(승인 대기·답변 대기), `artifact`, `gateDetail`, `questions`(답 있는·없는 질문 개수와 산출물별 개수, 본문 없음), `prUrl`, `completedSteps`, `costUsd`·`durationSec`(실행기가 알 때). 외부 실행기가 읽는 계약이라 `schemaVersion`(현재 2)을 둔다. 스키마와 완주율·멈춤 사유 분포·권장안 채택률 같은 지표 정의는 `docs/run-log/README.md`에 있다.
- 질문에 물은 시각(`askedAt`)과 처음 답한 시각(`answeredAt`)이 자동으로 기록된다. 질문 응답 시간을 잴 수 있다.
- `/jira-task refine [KEY...]`: 실행 전에 L2·L3 이슈의 질문을 모아 받는다. 이슈·첨부·요구사항 문서를 읽고 사람이 정해야 할 것을 고르지만 산출물·PR은 만들지 않는다. 본인이 답할 질문은 여러 이슈 것을 모아 한 번에 묻고, 다른 사람이 답할 질문은 Jira 코멘트 `## Questions Pending`으로 남긴다. 이슈당 6건까지 묻는다(실행 중 질문은 지금처럼 3건).
- Jira 코멘트로 답을 받는다: `ANSWER Q-01 2 메모: <덧붙일 말>`. `jira-cli.py answers pull <KEY>`가 답을 context에 반영한다. 작업 담당자 본인과, AGENTS.md "## 승인자" 표의 계정 칸에 `@<gh-login> (jira: <accountId 또는 email>)`처럼 Jira 계정을 함께 적은 사람의 답만 인정하고, 질문하기 전에 단 코멘트는 무시한다. 에이전트는 답 줄이 든 코멘트를 쓸 수 없다(`jira-cli.py comment`가 거부).
- `/jira-task loop`에 refine 패스를 더했다. 인자 없이 돌리면 `prep → sync → refine → plan → build`.
- 무인 실행: 환경 변수 `JIRA_TASK_HEADLESS=1`이면 `/jira-task auto`는 사람에게 묻지 않는다. 등급이 없으면 `level_unconfirmed`로 끝나고, 사람이 답할 질문은 Jira 코멘트 `## Questions Pending`으로 남긴다. 외부 실행기가 읽을 결과 필드, 상태별 다음 행동, 재개 신호(`answers pull`의 `all_answered`, `sdlc-gate.py check`의 exit code)를 `docs/run-log/README.md` "외부 실행기 계약"에 정리했다.
- 질문의 사전 위임: 이슈 Jira 코멘트에 `DELEGATE defaultable` 한 줄을 남기면 `defaultable`로 분류된 질문은 권하는 선택지로 진행한다. 답은 `source: "delegated"`로 기록되고, spec "결정 사항"에 위임 코멘트를 출처로 ` — 위임`을 붙여 적는다. 승인 요청의 "에이전트가 정한 것"과 PR 본문 "변경 내용"에 한 줄씩 드러난다. 위임 줄도 그 질문에 답할 수 있는 사람이 남겨야 인정한다. `blocking` 질문은 위임과 관계없이 답을 기다린다.

### Changed
- `/jira-task auto`의 테스트 작성·구현·검증·수정 단계가 사람 확인이 필요한 지점에 오면 중단(`aborted`)하지 않고 질문을 남긴 뒤 답변 대기(`awaiting_answers`)로 멈춘다. 대화 세션이면 그 자리에서 묻고 멈춘 단계부터 이어 간다. 답이 기록된 뒤 `/jira-task auto`를 다시 실행해도 그 단계부터 이어 간다. 전에는 실패로 끝나 사람이 원인을 읽고 단계를 직접 실행해야 했다.
- 질문에 분류(`class: blocking | defaultable`)와 이유를 붙인다. 기준은 `skills/_shared/question-class.md`.
- `/jira-task loop`는 태스크마다 묻지 않고 질문을 모아 리포트 "질문 답변 대기"에 보여 준 뒤 한 번에 묻는다.
- Codex runner(`auto-codex.js`)도 답변 대기를 보여 주고, 답을 기록하는 명령을 안내한다.
- `/jira-task auto`가 sub-agent를 띄우기 전에 답 없는 질문을 확인한다(Ready 확인). Jira 답을 먼저 반영하고, 본인이 답할 질문은 그 자리에서 묻는다. 그래도 남으면 sub-agent 없이 답변 대기로 멈춘다. 전에는 approach sub-agent가 떠서 같은 질문으로 다시 멈췄다. Codex runner도 같다.
- approach는 refine이 받은 답을 다시 묻지 않고 spec "결정 사항"에 옮긴다. Jira로 받은 답은 그 코멘트가 결정 기록의 출처다.

- 다른 사람이 답할 질문은 PR이 아니라 Jira 이슈에 올리고, 답도 Jira에서만 읽는다. 받은 답은 에이전트가 PR 코멘트 `## 결정 기록`으로 남긴다. 질문을 기다리는 상태는 `awaiting_answers` 하나로 합쳤다.
- 구현·수정 단계가 "테스트가 틀렸다"고 보고하거나 계획을 바꾸자고 요청하면 질문으로 묻는다. 무인 실행이면 Jira에 올라가고, 답이 오면 이어 간다. "테스트를 고친다"고 답하면 다음 실행이 테스트 작성 단계부터 다시 돈다. 전에는 사람이 세션에서 단계를 직접 실행해야 했고, 구현 단계는 같은 자리에서 다시 멈췄다. 결과 상태 `awaiting_decision`과 `test_dispute`, loop 격리 종류 `test-dispute`는 없앴다.
- 승인된 계획은 고르기 전에 "plan 변경:"이라고 표시된 선택지를 사람이 골랐을 때만 바꾼다.
- approach는 refine이 다루지 않은 질문이 남으면 더 묻는다. 전에는 refine을 거친 이슈에서 새 질문을 낼 수 없었다.
- 승인자 표는 base 브랜치의 `AGENTS.md`에서 읽는다. 작업 브랜치에서 고친 표는 머지된 뒤에 적용된다.
- 작업 담당자 본인(설정한 Jira 토큰의 주인)이 Jira에 단 답은 승인자 표 없이 반영한다. 표는 다른 사람이 정해야 하는 작업에만 필요하다.
- 답한 사람이 그 산출물의 승인자가 아니면 반영하지 않는다. 사전 위임은 이미 물은 질문에만 적용하고, 위험 신호가 있는 이슈에는 적용하지 않는다.
- test-write가 끝난 뒤에는 테스트 파일이 든 커밋을 test-write 단계만 올릴 수 있다. `git checkout <이전 커밋> -- tests/…`처럼 셸로 테스트를 바꿔도 커밋에서 막힌다.
- 에이전트가 PR·이슈에 `ANSWER Q-NN …`, `DELEGATE defaultable` 줄을 쓰거나 승인 줄의 SHA 자리에 셸 변수를 넣는 것을 hook이 막는다. 본문 파일을 읽을 수 없는 `gh`·`curl` 호출도 막는다. 본문 파일은 먼저 만들고 변수 없이 실제 경로로 넘긴다.
- `.jira-context.json`이 깨져 있으면 hook이 저장소 안의 파일 쓰기와 커밋을 막는다. 전에는 판정 없이 통과시켰다.
- run-log 지표를 다시 정의했다. 완주율은 이슈 단위로 세고 대기 중인 이슈는 분모에서 뺀다. 권장안 채택률은 위임한 답을 뺀다. 외부 실행기 계약의 최소 필드에서 `costUsd`를 뺐다(비용은 `claude -p --output-format json`의 `total_cost_usd`로 얻는다).
- README에 무인 실행 설정(권한, 비용 상한, 결과 형식, `--bare`를 쓰지 않는 이유)을 적었다.

### Fixed
- 검증 단계에서 `git log --format='%h -> %s'`나 `awk '$1 > 5'`처럼 따옴표 안에 `>`가 든 명령이 파일 쓰기로 막히던 문제를 고쳤다.
- worktree의 하위 폴더에서 실행하거나 `/c/…` 경로를 쓰면 테스트 파일 보호가 적용되지 않던 문제를 고쳤다.
- `gh -R <저장소> pr merge`처럼 옵션을 앞에 두거나 `\`로 줄을 이어 쓴 `--no-verify`가 hook을 통과하던 문제를 고쳤다. `gh api`로 PR을 머지하는 호출도 막는다.
- 플러그인 설치 경로에 공백이 있으면 hook이 실행되지 않던 문제를 고쳤다.
- 여러 작업이 동시에 단계를 기록하면 일부 기록이 사라지거나 `.jira-context.json`이 깨지던 문제를 고쳤다. 깨진 파일은 덮어쓰지 않고 알린다. 파일을 바꾸는 순간에 hook이 읽기에 실패해 막아야 할 명령을 통과시키지 않도록 다시 읽는다.
- loop가 push한 브랜치를 base 위로 옮긴 뒤 push하지 않아 다음 단계의 push가 거절되던 문제를 고쳤다. 커밋하지 않은 변경이 있는 태스크는 격리하지 않고 그대로 이어 간다. 원격에만 있는 커밋은 덮어쓰지 않는다.
- loop의 plan 패스가 승인자가 본인인 태스크를 base를 맞추지 않은 채 구현까지 하던 문제를 고쳤다. 구현은 build 패스가 한다.
- 실행이 끊길 때마다 수정 횟수를 0부터 다시 세어 상한을 넘겨 고치던 문제를 고쳤다.
- 테스트를 커밋한 직후 끊긴 실행이 테스트를 처음부터 다시 쓰지 않고 이어 간다.
- 검증 뒤 고쳐 달라고 한 요청이 실행이 중단되면 사라지고, 다음 실행이 고치지 않은 채 완료로 끝나던 문제를 고쳤다. 요청은 수정 커밋이 끝날 때까지 남는다.
- 질문이 하나도 없는 이슈를 loop마다 refine이 다시 읽던 문제를 고쳤다.
- 한글 Windows에서 단계 기록이 거부된 이유가 깨진 글자로 나오던 문제를 고쳤다.
- 승인 확인이 Jira 답을 실제 코멘트와 대조한다. 에이전트가 답을 직접 써 넣거나 없는 코멘트를 결정 기록으로 적으면 통과하지 못한다. Jira 답은 `answers pull`만 기록할 수 있고, 이미 물은 질문의 선택지는 바꿀 수 없다.
- 줄바꿈이 다르거나 목록·코드 서식으로 적은 답을 읽지 못하던 문제를 고쳤다. 뜻이 분명하지 않은 답은 추측하지 않고 이유를 알린다. 코멘트가 100건을 넘어도 모두 읽는다.
- `/jira-task auto`가 검증에 실패한 작업을 완료로 끝내던 문제를 고쳤다. 전에는 검증 sub-agent가 단계를 기록했다고 보고하기만 하면 통과로 봤다. 이제 판정 수치로 통과를 계산하고, 수치와 기록이 어긋나면 한 번 다시 검증한 뒤 그래도 어긋나면 중단한다. 수치는 통과인데 기록만 빠졌을 때 고칠 것 없이 수정 단계를 돌리던 문제도 함께 고쳤다.
- `verify` 단계는 근거가 맞을 때만 기록된다: 구현 기록, 통과한 판정 수치, 같은 코드로 통과한 검사 명령, 커밋하지 않은 파일 없음, push 완료. 하나라도 어긋나면 `jira-context-update.py`가 거부하고 이유를 알린다.
- 커밋하지 않은 파일 덕분에 검사를 통과하던 문제를 고쳤다. 검증 단계는 커밋하지 않은 파일이 있으면 검사를 돌리지 않고 미통과로 처리한다.
- L2·L3에서 승인 확인이 통과가 아니면 구현으로 넘어가지 않는다.
- 실패한 테스트가 하나도 없거나 테스트 파일보다 오래된 보고서를 "올바른 이유로 실패함"으로 판정하지 않는다. 회귀 방지 테스트만 썼으면 `--guards-only`로 밝힌다.

## [0.90.0] - 2026-12-15

### Added
- 보호 hook과 Phase Gate가 막거나(deny) 경고하거나(warn, L1) 우회된(bypass) 판정을 `~/.claude/jira-integration/guard-log.jsonl`에 한 줄씩 남긴다. 규칙 ID, 태스크, 역할, 마지막 단계, 등급, 세션 ID, 막힌 파일을 적고 명령 본문은 적지 않는다. `node "<플러그인>/hooks/scripts/deny-log.js" [--since YYYY-MM-DD]`로 규칙별 건수를 본다. 경로는 `JIRA_GUARD_LOG`로 바꾸고, `off`로 두면 기록하지 않는다. 스킬 문장 중 어느 규칙이 자주 깨지는지 보고 문장을 코드로 옮기거나 지울 근거로 쓴다.

## [0.89.1] - 2026-12-13

### Fixed
- `git worktree remove` 차단 hook(`guard-worktree-remove.js`)이 Windows에서만 동작한다. junction을 따라 들어가 메인 레포를 지우는 문제는 Windows git의 동작이라, macOS·Linux에서는 안전한 명령을 막고 있었다. 대안인 `clean-worktree.py`는 `<TASK-ID>` worktree만 다뤄 다른 worktree는 지울 방법이 없었다. (#2, #3 — @ElfoLiNk 제보·수정안)

## [0.89.0] - 2026-12-12

### Changed
- 테스트 작성 단계가 새 테스트의 실패 원인을 스크립트로 판정한다(`test-failure-check.py`). 테스트를 JUnit XML 보고서를 내게 실행하고, 실패마다 단언 실패나 껍데기의 `not implemented` 예외인지 본다. 시드 SQL 오류·import 오류·픽스처 예외로 난 실패는 「올바른 실패」로 커밋되지 않는다. 판정을 건너뛰거나 판정 뒤 테스트를 고친 채 커밋하면 훅이 막는다. 전에는 에이전트가 표를 보고 판단해서, 시드 SQL 오류로 실패한 테스트가 커밋되고 구현 단계가 테스트를 고치지 못해 멈췄다.
- 껍데기(아직 없는 함수·클래스)가 던지는 예외에는 이름이나 메시지에 `not implemented`가 들어가야 한다. 주요 러너(vitest·jest·pytest·JUnit·Rust)에 없는 단언 실패 표지는 프로젝트 `AGENTS.md` "## 프로젝트 정보"에 `- 단언 실패 표지:` 줄로 더한다(값은 백틱으로 감싼 정규식, 쉼표로 구분).
- `/jira-task auto`의 수정 단계는 직전 검증이 검사 명령 실패로 끝났으면 넘기기 전에 검사 명령을 다시 돌려 통과해야 재검증으로 간다. 통과하지 못하면 재검증을 돌리지 않고 멈춘다. 전에는 lint·타입체크·이 작업의 테스트만 보고 넘겨, 재검증이 같은 종류의 검사 실패(format, 미사용 코드 검사 등)로 다시 멈췄다. 같은 작업 트리로 통과한 검사는 재검증에서 다시 돌지 않는다.
- 수용 조건이 다른 기능과 같은 조건·결과를 요구하면, 테스트 작성 단계가 조건을 골라 쓰지 않고 그 조건 타입의 필드마다 테스트를 쓴다. 뺀 필드는 이유를 남긴다.

## [0.88.0] - 2026-12-08

### Changed
- verify의 검사가 540초 안에 끝나지 않으면 스크립트가 직접 끝내고 "시간 초과"로 알린다. 그동안 돌던 테스트 프로세스(pnpm·vitest 등)도 함께 끝낸다. 전에는 Bash 도구의 10분 제한에 끊겨 "실행 환경 문제"로 멈췄고, 같은 명령으로 다시 돌리라는 안내만 나왔다. 이제는 `AGENTS.md`에 verify용으로 범위를 줄인 검사 명령을 지정하라고 안내한다.
- 같은 작업 트리 내용으로 이미 통과한 검사는 다시 돌리지 않는다. auto 수정 단계가 끝에서 검사를 돌렸으면, 바로 뒤의 재검증은 그 결과를 재사용한다. 커밋하지 않은 변경도 내용에 포함되므로 코드가 바뀌면 다시 돈다.
- base 충돌을 푼 뒤에는 이 작업의 테스트만 돌린다. 전체 검사는 바로 뒤의 재검증에서 한 번만 돈다.
- `AGENTS.md`에서 검사 명령을 찾지 못하면 verify 완료 요약에 `## 프로젝트 정보`의 `- 검사 명령:` 줄을 추가하라는 안내가 붙는다.

### Fixed
- `AGENTS.md` "## 검사"가 "`pnpm check`가 통과해야 한다"처럼 쓰여 있으면 검사 명령을 찾지 못하던 문제. 이 경우 검증 세션이 명령을 추측해 전체 검사를 직접 돌렸다.

## [0.87.0] - 2026-12-05

### Changed
- 검증이 끝난 뒤에는 코드를 그냥 고쳐 올릴 수 없다. `verify`가 기록된 worktree에서 `work/<KEY>/` 밖 파일을 커밋하면 훅이 막고, 검증 기록을 지운 뒤 다시 검증하라고 안내한다. 전에는 검증 뒤에 고친 코드가 "검증 통과" 그대로 PR에 올라갔다.
- `/jira-task auto`가 끝난 뒤 무언가를 고치라고 하면 그 세션이 직접 고치지 않고 수정 sub-agent에 넘긴 다음 다시 검증한다(Workflow args `fixItems`, Codex는 `auto-codex.js --fix "<고칠 것>"`).
- 테스트 작성이 끝난 태스크에서는 역할 표시가 없는 세션도 테스트 파일을 고치거나 옮기지 못한다. 테스트는 `/jira-task test-write`만 바꾼다. 전에는 단계 사이에 launcher 세션이 테스트 파일 이름을 바꿀 수 있었다.
- 검증이 Warning으로 넘기던 것을 좁혔다. 동작이 spec·plan과 다르면 그 수용 조건을 미충족으로(해당 조건이 없으면 Critical), plan이나 `AGENTS.md`가 요구한 확인이 빠졌으면 검증 세션이 직접 실행하거나 Critical로 올린다. 둘 다 자동 수정 대상이 된다.

### Fixed
- 구현·검증이 끝난 뒤에도 PR 본문의 "테스트 기대값 변경 / 계획과 달라진 점 / 공통 문서에 옮긴 내용"이 "해당 단계 전"으로 남던 문제. 검증 단계가 남은 절을 채운다.

## [0.86.0] - 2026-12-05

### Changed
- 승인자가 작업을 실행하는 본인이면 `APPROVE` 코멘트를 요구하지 않는다. 자기 계획을 자기가 승인하는 한 줄은 판단을 담지 못해서, 사람의 판단은 질문의 답으로 받는다. 승인자 목록에 지금 `gh` 계정이 있고 답 없는 질문이 없으면 `sdlc-gate.py check`가 통과한다(출력 `mode: self`). 위험 신호가 있어 기술 책임자가 승인자인 작업도 그 기술 책임자가 직접 실행하면 같다.
- `/jira-task approach`는 본인 승인이면 승인 요청 대신 "계획 요약"을 PR과 응답에 남기고 계획을 확정한다. 방향을 바꾸려면 그때 말하면 된다.
- `/jira-task auto`와 `loop`는 본인 승인이면 approach 뒤에 멈추지 않고 "리뷰 요청 준비됨"까지 간다. 중간에 멈추는 것은 질문이 있을 때뿐이다.
- 승인자가 다른 사람이면 전과 같다. PR에 승인 코멘트가 달려야 구현으로 넘어간다.
- 답 없는 질문이 남아 있으면 본인 승인으로 통과하지 못한다. 전에는 답이 왔는지를 에이전트가 판단했다.

## [0.85.1] - 2026-12-04

### Fixed
- 사람이 정해야 하는 것이 질문으로 오지 않고 승인 요청의 "결정할 것"에 적힌 채 넘어가던 문제. 실패했을 때의 동작, 범위 밖으로 빼는 기대 결과, 이슈가 말한 자료 대신 다른 것으로 확인하는 경우는 이제 질문으로 묻는다. 승인 요청의 "결정할 것"은 "에이전트가 정한 것"(측정으로 조정할 기본값, 내부 구현 선택)으로 바뀌었다.
- `/jira-task auto`의 approach 단계가 사용자에게 물을 수 없다는 이유로 질문을 건너뛸 수 있던 문제. 질문을 기록하고 답변 대기로 돌아오게 했다.

## [0.85.0] - 2026-12-04

### Added
- `/jira-task approach`가 질문을 선택지로 묻는다. 수용 조건이나 계획이 답에 따라 달라지고 저장소를 봐서는 알 수 없는 것만, 최대 3건. 질문마다 선택지 2~4개와 각 선택의 결과가 붙고 첫 선택지가 제안이다. 3건을 넘는 것은 가정으로 적어 승인 요청 "위험"에 올린다.
- 답할 사람이 본인이면 그 세션에서 바로 묻고 이어서 진행한다. 전에는 PR 코멘트로 묻고 멈춘 뒤, 답하고 다시 실행해야 했다. `/jira-task auto`도 질문이 나오면 그 자리에서 묻고 이어간다.
- 질문과 답을 worktree context `questions`에 구조화해 남긴다(`jira-context-update.py --questions`). 답 없는 질문이 3건을 넘으면 스크립트가 거부한다.
- 0.80.0~0.84.0 변경을 팀에 알리는 공지문(`docs/reports/notice-0.80-0.84.md`).

### Changed
- 다른 승인자가 답해야 하는 질문은 지금처럼 PR 코멘트로 묻되, 선택지와 결과를 붙인다.
- 세션에서 받은 답은 PR 코멘트 "결정 기록"으로 남기고 spec "결정 사항"이 그 코멘트를 가리킨다.
- context의 `openQuestions`는 `questions`로 바뀌었다. 답변 대기 중이던 작업은 approach를 다시 실행하면 이전 방식으로 답을 찾아 반영한다.

## [0.84.0] - 2026-12-04

### Added
- 산출물(`work/<KEY>/`의 intent·spec·plan)을 올리는 `git commit`마다 훅이 `sdlc-gate.py lint --key`를 실행하고, 위반이면 커밋을 거부한다. approach 지침의 lint 호출을 건너뛰거나 `--key`를 빼도 커밋에서 막힌다.
- 승인 확인(`sdlc-gate.py check`)이 spec "결정 사항"의 코멘트 URL이 이 PR에 실제로 있고 적힌 계정이 남긴 코멘트인지 대조한다. 다르면 승인을 인정하지 않는다. 이 PR 밖의 URL은 경고로 남긴다.

### Changed
- 이슈 해결이 "미확인"이면 검증 결과 머리말을 "검증 통과 — 이슈 해결 미확인"으로 쓴다. 완료 요약 제목에도 같은 표시를 붙인다.
- `lint --key`가 context에 `cachedIssue`가 없으면 버그 규칙을 건너뛰지 않고 위반으로 막는다.
- README를 0.83.0 기준으로 현행화했다: 산출물 커밋 lint 게이트, 이슈 해결 판정, 승인 요청의 재현 결과·미확인 가정, 재오픈된 이슈 처리, 트러블슈팅 항목.

### Fixed
- intent 미결 질문에 "- 없음. <설명>"처럼 설명을 붙이면 질문 1건으로 세어 결정 기록을 요구하던 문제.
- 재오픈된 이슈에서 start의 재오픈 모드를 거치지 않으면(`supersededPrs` 없음) 승인 확인이 머지된 이전 PR의 승인을 여전히 인정하던 문제. 이제 열린 PR의 승인만 인정한다.

## [0.83.0] - 2026-12-04

### Added
- `/jira-task approach` 승인 요청에 버그 이슈의 "재현 결과" 줄을 둔다: 이슈 재현 절차를 그대로 밟으면 화면에 무엇이 보이는지. 설정에 따라 달라지면 설정 없이·설정하면을 나눠 쓴다.
- approach가 설계가 기대는 저장소 밖의 가정(외부 사이트 화면, 실제 데이터, 사용자 환경)을 spec 전에 뽑아, 볼 수 있으면 보고 기록하고, 볼 수 없는데 설계가 달렸으면 사람에게 관찰을 요청한다. 그 밖의 미확인 가정은 승인 요청 "위험"에 적는다.

### Changed
- 승인 요청 "결정할 것" 맨 앞에 이슈 기대 동작이나 intent 기대 결과 중 어느 수용 조건으로도 확인되지 않거나 "범위 밖"에 걸린 것을 둔다.
- `/jira-task test-write`가 `AC-01 [재현]` 테스트에 이슈의 재현 값과 기본 설정을 그대로 쓰고, 외부 성질을 대역으로 꾸민 테스트에는 그 가정을 주석으로 남긴다.

### Fixed
- 재오픈된 이슈에서 draft PR을 만들 때 머지된 이전 PR의 본문을 고치던 문제. 열린 PR이 없으면 새 draft를 만든다.

## [0.82.0] - 2026-12-04

### Added
- `/jira-task verify`의 검증 세션이 이슈 원문(재현 절차·기대 동작, 재오픈이면 재오픈 사유)을 받아 수용 조건과 따로 "이슈 해결"을 판정한다: 해결·미해결·미확인·해당 없음. 이슈 재현 절차를 실제로 밟은 증거가 있어야 "해결"이고, 외부 성질을 대역으로 꾸민 테스트는 증거로 치지 않는다. 기본 설정에서 이슈의 기대 동작이 나오지 않는 설계는 Critical로 올린다.
- "미확인"이면 verification.md "직접 확인할 것", 완료 요약, Jira 코멘트의 맨 앞에 "이슈 재현은 사람이 확인해야 함"을 적는다. `/jira-task auto` 완료 요약도 같다.
- review-log에 `issueResolved`와 재오픈 원인(`reopenCause`)을 남기고, `analyze-review-log.py`가 이슈 해결 판정 분포와 "검증 통과 뒤 재오픈" 건수·원인을 집계한다.

### Changed
- `/jira-task auto`는 이슈가 "미해결"로 판정되면 자동 수정 루프에 들어가지 않고 멈춘다. 설계가 이슈와 어긋난 것이라 구현 수정으로는 메울 수 없다.

## [0.81.0] - 2026-12-04

### Added
- `/jira-task approach`가 spec을 커밋하기 전에 `sdlc-gate.py lint --key`로 두 가지를 더 확인한다. 버그 이슈면 "버그" 절의 현재 동작(재현 절차와 실제 결과)과 첫 수용 조건 `AC-01 [재현]`이 있어야 한다. intent에 미결 질문이 있으면 그 수만큼 spec "결정 사항"에 승인자 코멘트 링크가 달린 결정 기록이 있어야 한다. 에이전트가 답을 정해 승인을 요청하는 대신 질문으로 묻게 된다.

### Changed
- 이슈 본문의 결정 요청 절("결정이 필요한 것", "PM 결정" 등)을 미결 질문으로 옮긴다.

## [0.80.0] - 2026-12-04

### Added
- `/jira-task start`가 다시 열린 이슈를 알아본다. 같은 브랜치의 PR이 머지되거나 닫힌 뒤 다시 시작하면 재오픈 모드로 들어가 원격 추적 참조를 정리하고, 재오픈 사유 코멘트를 읽어 원인(재현 미검증·가정 오류·범위 누락·회귀·환경 차이·기타)을 Jira와 context에 남긴다. 판정은 `sdlc-gate.py prior-prs`가 한다.
- `/jira-task approach`가 재오픈된 이슈에서는 이전 산출물을 승인된 것으로 보지 않고 처음부터 다시 쓴다. 새 판의 문제 절에 이전 수정이 실패한 이유를 적는다.

### Fixed
- 재오픈된 이슈에서 승인 게이트가 머지된 이전 PR의 승인을 유효로 읽던 문제. 새 판을 쓰지 않고 다음 단계로 넘어갈 수 있었다.
- 재오픈 직후 `/jira-task loop`가 이전 PR의 머지를 보고 이슈를 다시 완료로 옮길 수 있던 문제.

## [0.79.2] - 2026-12-02

### Fixed
- Linux·macOS에서 `/jira-task clean`이 worktree 안의 디렉터리 symlink(예: `node_modules`)를 끊지 못하고 "link(s) still present"로 멈추던 문제. Windows 동작은 그대로다.

## [0.79.1] - 2026-12-02

### Changed
- 훅과 스크립트가 이미 강제하는 규칙을 스킬 본문에서 되풀이하던 문장을 지웠다: JQL의 `project` 조건 자동 삽입 안내(init·report·create·epic), `cachedIssue` 기록 위치, `--patch`와 `jira` 블록, `git add -A` 금지 문구. 동작은 달라지지 않는다.

## [0.79.0] - 2026-12-02

### Added
- `/jira-task approach`가 산출물을 커밋하기 전에 `sdlc-gate.py lint`로 intent·spec·plan에 코드 블록이 있는지 확인한다. 있으면 파일과 줄 번호를 알려 주고 커밋하지 않는다. 인라인 백틱은 허용한다.

## [0.78.0] - 2026-12-02

### Added
- 진행 중인 태스크의 worktree에서 에이전트가 `git add -A`·`--all`·`-u`·`.`, `git commit -a`, `--no-verify`(커밋의 `-n` 포함), `gh pr ready`, `gh pr merge`를 실행하면 훅이 거부한다(`guard-task-commands.js`). 스킬 본문에 문장으로만 있던 규칙이다. 태스크 context가 없는 저장소와 메인 레포의 일반 작업은 판정하지 않는다.
- 구현 세션이 `rm`, `git rm`, `mv`, `git mv`, `Remove-Item`, `Move-Item`으로 테스트 파일을 지우거나 옮기는 것도 훅이 거부한다. 지금까지는 쓰기만 막았다.

### Changed
- Phase Gate가 기본으로 켜진다. 선행 단계 없이 `approach`·`test-write`·`impl`·`verify`를 실행하면 스킬이 시작되기 전에 막힌다(L1은 경고만). 우회 방법은 그대로다: `JIRA_PHASE_GATE_BYPASS=1` 또는 context의 `bypassGate: true`.
- Phase Gate가 메인 레포에서 실행한 단계도 판정한다. 인자의 TASK-ID로 그 태스크의 worktree context를 찾아 읽고, 찾지 못하면 통과시킨다. 다른 태스크의 worktree에서 실행한 호출은 판정하지 않는다.
- Phase Gate의 `start`·`pr`·`done`에서 선행 단계 조건을 뺐다. `start`는 init 없이 시작할 수 있고, `pr`은 검증 전에도 본문 갱신에 쓰며, `done`은 GitHub의 머지 사실로 판정하기 때문이다.

## [0.77.1] - 2026-12-02

### Fixed
- `jira-cli.py search`가 JQL에 `project = MAE`처럼 등호 뒤에 공백이나 따옴표가 오는 조건이 이미 있는데도 기본 프로젝트 조건을 한 번 더 붙이던 문제. 기본 프로젝트와 다른 키를 직접 적은 검색이 0건으로 나왔다.

## [0.77.0] - 2026-11-29

### Added
- 약속 장부(`skills/_shared/ledger.md`). 사용자가 대화 중에 준 작업 지시(범위, 금지, 방식, 분량)를 그 자리에서 worktree context `ledger`에 기록한다. 단계마다 세션이 새로 열려도 다음 단계가 이 목록을 읽는다. 애매한 지시("짧게", "이 부분만")는 확인 기준으로 바꿔 한 번 확인받는다.
- 모든 단계가 시작할 때 아직 지키지 않은 약속을 3~5줄로 되읽고, test-write·impl은 끝낼 때 하나씩 대조한다.
- verify가 약속마다 AC와 같은 방식(Default-FAIL, 확인 방법 명시)으로 판정해 `verification.md`와 장부에 기록한다. 미충족 약속은 검증 결과를 바꾸지 않고 PR에서 사람이 판단한다.
- PR 본문에 장부의 예외만 나온다: "계획과 달라진 점"에 확인 대기 중인 바꾸기와 에이전트가 정한 것, "직접 확인할 것"에 못 지킨 것·확인 못 한 것·사람이 다르게 정한 것. 지킨 약속은 개수만.
- `jira-context-update.py --ledger`: 장부 항목 추가(`D-NN` 자동 부여)와 id별 병합, 상태 값 검증.
- auto 결과 상태 `awaiting_decision`. impl·test-write·fix가 plan이나 약속에 적힌 선택을 바꿔야 하면 바꾸지 않고 멈춰 사람에게 묻는다. 실패가 아니라 승인 대기와 같은 사람 게이트로 다루고(loop는 격리하지 않음, Codex runner는 exit 0), run-log에 `decision`으로 남는다.

### Changed
- impl이 plan과 달라질 때 먼저 채우기(적히지 않은 부분을 정함)인지 바꾸기(적힌 선택을 바꿈)인지 가린다. 바꾸기는 사후 기록이 아니라 바꾸기 전에 묻는다.

## [0.76.1] - 2026-11-29

### Changed
- verify가 수용 조건마다 확인 방법(테스트 실행, 명령 출력, 코드 읽기, 화면 인상 비교, 값 비교)을 근거 앞에 적는다. 그 방법이 구조상 놓치는 차이(예: 화면 인상 비교는 radius·그림자·1~2px 간격을 판정 못 함)는 "직접 확인할 것"으로 보내 PR 본문에 나온다. 방법 없이 "화면 검증 완료"처럼 결과만 쓰지 않는다.
- 약속 장부 설계 문서(`tasks/commitment-ledger-design.md`)를 추가했다. 이번 변경은 그 첫 단계(P1)다.

## [0.76.0] - 2026-11-29

### Added
- `/jira-task test-write`가 테스트가 참조할 함수·클래스가 아직 없으면 인터페이스 껍데기(시그니처 + 미구현 예외)를 만들어 테스트보다 먼저 따로 커밋한다(`chore(<KEY>): 인터페이스 껍데기`). 구현 전 테스트 커밋이 타입체크·빌드를 깨서 pre-commit 훅에 막히고 `--no-verify`로 넘어가던 문제를 없앤다.
- verify가 껍데기 커밋에 로직·기본값 반환·기존 코드 변경이 섞였거나, 구현 뒤에도 미구현 예외가 남아 있으면 Critical로 보고한다.

### Changed
- test-write가 커밋 전에 lint와 함께 프로젝트의 타입체크·컴파일도 돌린다. 오류·경고가 하나라도 남으면 커밋하지 않는다.
- test-write 커밋이 pre-commit 훅에 막혔을 때 원인이 이번에 쓴 테스트·껍데기 파일의 lint·타입 오류면 고치고 1회 다시 시도한다. 그 밖의 원인일 때만 멈춰서 보고한다.
- impl Self-Check가 껍데기에 미구현 예외가 남았는지 확인한다.

### Fixed
- approach·auto·loop·Codex runner의 승인 대기 안내가 승인 줄을 실제 산출물 이름과 SHA로 채워 보여 준다(`APPROVE plan a1b2c3d`). 그대로 복사해 PR에 남기면 된다. SHA를 채울 때도 있고 `<SHA>`로 남길 때도 있던 문제를 고친다. PR 코멘트에는 여전히 형식 줄에 SHA를 붙이지 않는다(승인으로 읽히므로 hook이 막는다).

### Removed
- 아직 없는 모듈 때문에 생기는 lint 오류를 따로 세던 `testWrite.lint.pendingImpl`을 없앴다. 껍데기가 있으면 이런 오류가 생기지 않는다.

## [0.75.1] - 2026-11-26

### Changed
- `/jira-task test-write`의 lint 판정이 경고까지 보고, 출력 전체로 판정한다. 아직 구현되지 않은 모듈 때문인 것은 규칙별 건수로 Jira 코멘트에 남기고, 그 밖의 것이 하나라도 남으면 커밋하지 않는다.
- test-write 커밋이 pre-commit 훅에 막히면 `AGENTS.md`가 정한 방법을 따르고, 정한 게 없으면 `--no-verify` 없이 멈춰서 보고한다.

## [0.75.0] - 2026-11-24

### Added
- MIT `LICENSE` 파일을 추가했다. README의 라이선스 배지 링크가 이제 열린다.
- `/jira-task test-write`가 커밋 전에 새로 쓴 테스트 파일에 프로젝트 lint·format을 돌리고 오류를 고친다. 아직 구현되지 않은 모듈 때문에 생기는 오류만 남기고 건수를 기록한다. 구현 세션은 테스트 파일을 고칠 수 없어, 테스트 파일의 lint 오류가 impl·verify를 막던 문제를 없앤다.

### Changed
- approach·test-write·impl과 auto의 수정 단계가 프로젝트 표준을 따른다. 루트와 바꿀 파일 폴더의 `AGENTS.md`(또는 `CLAUDE.md`)가 정한 설계·코딩·테스트 규칙이 플러그인 규칙보다 앞선다. 규칙은 `skills/_shared/conventions.md` "프로젝트 표준"에 있다.
- impl이 "기존 코드 패턴을 따른다" 대신 프로젝트 표준을 먼저 따른다. 표준과 다른 기존 코드의 방식은 프로젝트가 정한 예외일 때만 새 코드에 옮긴다. L1도 바꿀 대상 폴더의 `AGENTS.md`를 읽는다.
- lint 명령은 바꾼 파일과 가장 가까운 `AGENTS.md`가 정한 것을 쓰고, 없으면 패키지 루트에서 `detect-lint.sh`로 찾는다. 하위 패키지 파일이 저장소 루트 설정으로 검사되던 문제를 고친다.
- approach와 impl이 공통 문서(정책, 용어, ADR 등)의 위치를 프로젝트 `AGENTS.md`가 정한 대로 쓴다. 정하지 않았을 때만 `docs/policies/` 등 기본 위치를 쓴다.
- 억제 주석은 프로젝트가 허용한 형식이면 쓸 수 있고 PR 본문에 적는다. verify는 이 경우 Critical 대신 Info로 본다.
- verify가 검사 명령 없이 직접 lint할 때도 같은 lint 규칙을 쓴다.
- 플러그인과 마켓플레이스의 작성자 표기를 김형석(hseokkim@mz.co.kr)으로 바꿨다.

## [0.74.0] - 2026-11-08

### Added
- `/jira-task verify`가 LLM 검증 전에 프로젝트 `AGENTS.md`의 검사 명령(표준 ai-kit의 "## 검사", 예: `./gradlew build`)을 스크립트(`scripts/verify-checks.py`)로 실행한다. 통과 여부는 exit code로 정한다.

### Changed
- 검사가 코드 문제로 실패하면 LLM 검증을 하지 않고 바로 "검증 미통과"로 기록한다. auto는 실패한 task·테스트 요약을 수정 agent에 넘기고, 수정 agent는 수렴 직전에 같은 검사 명령을 1회 돌려 확인한다.
- 검사가 실행 환경 문제(Docker 미실행, 런타임 없음, 네트워크, 시간 초과 등)로 실패하면 검증 결과를 남기지 않고 멈춘다. auto는 수정 루프에 들어가지 않고 중단한다.
- 검증 세션은 통과한 검사를 다시 실행하지 않는다. 구현 세션이 보고한 lint 결과(`implSelfCheck.lint`)도 더는 인용하지 않는다.

## [0.73.2] - 2026-11-01

### Fixed
- `/jira-task impl`이 PR 본문의 절을 옛 이름 "지속 지식 옮김"으로 가리키던 곳을 "공통 문서에 옮긴 내용"으로 고쳤다.

## [0.73.1] - 2026-11-01

### Changed
- 전사 표준의 문구 변경을 반영했다. PR 본문의 "지속 지식 옮김" 절은 "공통 문서에 옮긴 내용"으로, spec의 "검토한 판"은 "검토한 버전"으로 바뀐다.

## [0.73.0] - 2026-11-01

### Added
- 공용 글쓰기 규칙 `skills/_shared/writing.md`를 추가했다. 산출물, PR, Jira 코멘트, 응답에 적용한다.
- 승인 요청 코멘트 맨 앞에 바뀌는 동작, 결정할 것, 위험을 적는다.
- 검증 결과, PR 본문, Jira 코멘트, 완료 요약에 "직접 확인할 것"(실행하지 않은 검사, 미확인 조건, 테스트가 덮지 못한 동작)을 적는다.

### Changed
- 수용 조건별 판정 표에 조건 내용을 한 줄로 함께 적는다.
- 위험 신호를 번호만 쓰지 않고 이름을 함께 쓴다.
- 사용자에게 보이는 메시지에서 표준 조항 코드를 뺐다.
- 요구사항 문서에서 내용 없는 절과 코드 발췌를 쓰지 않고, 8천 자를 넘으면 주제를 나눌지 묻는다.
- plan에 양식 밖 설계 절을 만들지 않고, 결정 기록은 항목당 3줄 이내로 쓴다. 조사 경위와 측정 기록은 `evidence/`에 둔다.
- 수용 조건이 15개를 넘으면 승인 요청에서 작업을 나눌지 묻는다.
- README Codex 절에 auto 사용 순서(등급 확정 → 터미널에서 runner → 승인 후 재실행)와 사용량을 적었다.

### Removed
- 응답 요약의 Used 줄(사용한 스킬·서브커맨드 목록)을 없앴다.

## [0.72.0] - 2026-10-20

### Added
- Codex에서 auto 실행: `scripts/auto-codex.js` runner가 Claude Code와 같은 `auto.workflow.js`를 단계마다 새 `codex exec` 세션으로 돌린다. worktree 터미널에서 `node <scriptsDir>/auto-codex.js <KEY>`로 실행하고, `$jira-task-auto`는 이 명령을 안내한다. 옵션은 `--model`, `--bypass-hook-trust`.
- `CHANGELOG.md`를 추가했다(0.1.0부터의 이력).

### Changed
- 지원 harness를 Claude Code·Codex 두 가지로 명시하고 Copilot은 계획으로만 남겼다. README에 v0.71 변경 요약과 Codex auto 사용법을 반영했다. loop·대시보드는 계속 Claude Code 전용이다.

### Fixed
- `/jira-task verify`가 검증 diff를 로컬 main이 아니라 `origin/<Base>` 기준으로 계산한다. 오래된 로컬 main과 비교해 다른 작업의 커밋을 범위 밖 변경으로 보고하던 문제를 고쳤다.
- 역할 보호 hook(`guard-test-files.js`)이 Edit·`apply_patch`로 저장소 밖 임시 파일을 쓰는 것까지 막아 verify가 PR 본문 파일(`--body-file`)을 쓰지 못하던 문제를 고쳤다. 셸 명령과 같이 저장소 밖 경로는 판정하지 않는다.

### Removed
- Stop hook `stop-sync.js`를 제거했다. 출력 규격에 없는 키를 내보내 Claude Code에서는 효과가 없었고, Codex에서는 세션마다 hook 실패로 기록됐다.

## [0.71.0] - 2026-10-17

### Added
- Codex 지원: 같은 원본을 Codex에도 설치한다. 스킬 공용 규약을 `skills/_shared/conventions.md`(언어, TASK-ID 감지, Cache-First, harness 차이 표)로 모았고, 질문 도구가 없으면 텍스트로 묻는다.
- 테스트 보호 hook이 Codex의 `apply_patch` 편집도 판정한다.
- `loop`·`pr`·`done`: 먼저 머지된 PR과 충돌하는 열린 PR을 `base-conflict`로 격리하고 해결 절차(rebase → 역할별 수정 → 재검증)를 안내한다. `sdlc-gate.py pr-state`에 `mergeable`을 추가했다.
- `jira-context-update.py`에 `--cache-issue`, `--remove-step` 옵션을 추가했다.

### Changed
- 산출물 승인을 SHA 이력이 아니라 산출물 내용으로 판정한다. rebase로 승인 SHA가 이력에서 빠져도 spec·plan 내용이 같으면 승인이 유지된다.
- `approach`는 미결 질문이 남은 spec·plan에 승인 요청 대신 질문을 남기고, 받은 답을 spec 결정 사항에 기록한 뒤 승인을 요청한다.
- `start`는 등급 확정 전에 담당자 지정·상태 전이를 하지 않는다. `cachedIssue` 캐시 hit 조건을 `key` + `fetchedAt`으로 통일했다.
- review-log·run-log를 메인 레포 로컬 관측 데이터로 바꾸고 `init`이 `docs/review-log/`·`docs/run-log/`를 `.gitignore`에 등록한다.
- `auto` triage 기준을 "미충족 2건 이상이면서 30% 초과, 또는 Critical 3건 이상"으로 조정해 AC가 적은 작업도 fix 루프에 들어간다.

### Fixed
- context 파일이 없을 때 `jira-context-update.py`가 조용히 성공(rc=0)하던 문제를 exit 1로 고쳤다.
- 스크립트 lookup이 구버전 플러그인 캐시를 잡던 문제를 고쳐 지금 로드된 플러그인을 먼저 찾는다.
- Windows Git Bash의 MSYS 경로(`/c/...`, `/tmp/...`)를 Python이 열지 못해 context 갱신·review-log가 실패하던 문제를 고쳤다.
- rebase로 test 커밋 SHA가 바뀌면 verify가 Critical로 오판하던 문제, delta 재검증 뒤 PR 본문 검증 절이 갱신되지 않던 문제를 고쳤다.

## [0.70.0] - 2026-10-16

### Added
- 전사 SDLC 표준(`00-ai-native-sdlc-process`) 정합. `start`가 등급(L1/L2/L3)을 판정·확정해 context `level`과 Jira 라벨 `sdlc-L1|L2|L3`에 기록한다.
- `sdlc-gate.py`: PR 코멘트 `APPROVE <artifact> <sha>`로 산출물 승인과 PR 상태를 판정한다.
- `approach`: 표준 산출물(intent·spec·plan)을 `work/<KEY>/`에 작성하고 draft PR로 승인을 요청한 뒤 멈춘다. 양식은 `templates/sdlc/`.
- `test-write` 단계 신설: plan 승인 확인 후 AC별 실패 테스트를 먼저 커밋한다.
- 역할 분리 hook: `guard-test-files.js`(implementer는 테스트 파일, verifier는 evidence 밖 쓰기 차단), `guard-approval.js`(에이전트의 승인 토큰 작성 차단).

### Changed
- `review`를 수용 조건별 검증 `verify`로 교체했다. L2·L3는 `work/<KEY>/evidence/verification.md`를 커밋하고, draft 해제는 사람이 한다.
- `pr`은 PR 상태 기반으로 Jira에 반영하고, `done`은 GitHub에서 머지를 확인한 뒤에만 완료 전이한다.
- `auto`는 다음 사람 게이트까지만 진행하고, `loop`는 prep/plan/build/sync 패스와 stacked PR 재정렬로 재구성했다.
- `create`·`discover`의 분해 형태 이름을 `single`/`story`/`tree`로 바꿔 등급과 구분했다.
- 첨부·대시보드 자격증명을 `.jira-context.json`의 `jira` 블록 기준으로 조회한다.

### Removed
- `test` 스킬, 로컬 병합(`jira-local-merge` 스킬·`merge` 명령), 구 PR 템플릿을 폐지했다.
- `session-start`가 프로젝트 `.claude/settings.json`에 권한을 자동 추가하던 동작을 제거했다.

## [0.64.2] - 2026-09-29

### Fixed
- `jira-attach.sh`가 `.jira-context.json`의 `jira` 블록 자격증명을 읽지 못하던 문제. `jira-cli.py attach`에 위임하는 래퍼로 바꿨다.

## [0.64.1] - 2026-09-20

### Fixed
- SessionStart hook의 미지원 키 `once`를 제거해 세션 시작 경고를 없앴다.

## [0.64.0] - 2026-09-20

### Added
- 요구사항 문서와 티켓을 양방향으로 연결한다. `approach`가 제목 유사도 대신 연결 정보로 입력 요구사항 문서를 확정한다.

## [0.63.0] - 2026-09-17

### Added
- `approach`가 Jira 첨부 이미지·PDF·텍스트를 내려받아 읽고 References·Open Items에 반영한다. `jira-cli.py`에 `download` 서브커맨드를 추가했다.

## [0.62.2] - 2026-09-10

### Fixed
- 대시보드가 꺼져 있을 때 ingest hook이 매번 연결을 시도해 지연·타임아웃 경고를 내던 문제.

## [0.62.1] - 2026-09-03

### Fixed
- Workflow `scriptPath` 경로 제한으로 `auto`가 실행되지 않던 문제. `ensure-workflow-dir.py`가 플러그인 설치 경로를 `permissions.additionalDirectories`에 등록한다.

## [0.62.0] - 2026-08-26

### Fixed
- Windows에서 `git worktree remove`가 worktree 안의 junction을 따라 들어가 메인 레포 소스까지 지우던 문제. `clean-worktree.py`가 링크를 먼저 끊고 검증한 뒤 삭제하며, `guard-worktree-remove.js` hook이 직접 실행을 막는다.

## [0.61.2] - 2026-08-23

### Fixed
- `jira-cli.py search`의 project 조건 자동 삽입이 `ORDER BY`를 괄호 안에 넣던 문제.

## [0.61.1] - 2026-08-23

### Changed
- `done`이 aggregate `.jira-context.json`에서 완료 항목을 제거한다. 기존 누적분은 `--prune-done`으로 일괄 정리한다.

## [0.61.0] - 2026-08-23

### Changed
- 모든 스킬의 Jira 호출을 MCP에서 `jira-cli.py`로 전환했다. atlassian MCP는 선택(`/jira setup --mcp`)이 됐다.
- `/jira setup`을 `jira-cli config set` 기반 워크스페이스 자격증명 위자드로 다시 만들고 레거시 설정을 자동 이관한다.
- 자격증명 자동 기입 시 `.gitignore`에 없으면 등록까지 한다.

## [0.60.1] - 2026-08-23

### Added
- `jira` 블록이 없으면 환경변수·레거시 MCP 설정에서 자격증명을 찾아 메인 레포 `.jira-context.json`에 자동 기입한다.

## [0.60.0] - 2026-08-23

### Added
- 자격증명을 워크스페이스 단위로 관리한다. 메인 레포 `.jira-context.json`의 `jira` 블록이 정본이고, worktree는 메인 레포 파일을 읽는다. `config set/show` 서브커맨드 추가.

## [0.59.0] - 2026-08-23

### Added
- `scripts/jira-cli.py`: atlassian MCP를 대체하는 표준 라이브러리 REST CLI. 압축 JSON 출력, markdown→wiki 코멘트 변환, `JIRA_DEFAULT_PROJECT` JQL 자동 삽입을 지원하고 일부 스킬부터 전환했다.

## [0.58.0] - 2026-08-23

### Changed
- `auto` stage agent의 반복 의식 호출(lookup, self-check 기록, 재-Read 등)을 줄였다. launcher가 `scriptsDir`를 한 번 해석해 넘기고, `jira-context-update.py --patch`로 기록을 한 번에 처리한다.
- README를 두 루프 모델·Jira 연계 모델·운영 규칙 중심으로 다시 썼다.

## [0.57.0] - 2026-08-23

### Added
- run-log 스키마 문서 `docs/run-log/README.md`.

### Fixed
- Windows에서 한국어가 담긴 JSON을 stdin으로 넘길 때 인코딩 오류가 나던 문제. loop의 init→start 간격은 `queueWaitSec`로 분리해 단계 소요와 구분한다.

## [0.56.0] - 2026-08-23

### Fixed
- `loop`의 worktree 진입을 Bash `cd` 대신 `EnterWorktree`/`ExitWorktree`로 바꿔 stage agent가 메인 cwd를 보던 문제를 고쳤다.

## [0.55.0] - 2026-08-23

### Changed
- `loop`가 태스크 하나의 실패(게이트 미통과, 단계 실패, merge·rebase 충돌)를 격리하고 다음 태스크를 계속 진행한 뒤 예외 리포트를 낸다. 시스템 실패로 판정될 때만 전체를 멈춘다.

## [0.54.0] - 2026-08-23

### Changed
- `auto` fix loop를 lint/typecheck/관련 테스트만 도는 inner loop와 직전 지적만 재검증하는 delta 재리뷰로 재구성했다. 수렴하지 않으면 `fix_unconverged`로 멈춘다.

## [0.53.0] - 2026-08-23

### Added
- `append-run-log.py`: `auto` 실행 결과를 `docs/run-log/_index.jsonl`에 단계 소요시간과 함께 기록한다.

## [0.52.1] - 2026-08-23

### Fixed
- Windows checkout의 CRLF 때문에 `*.workflow.js`가 Workflow 승인에서 거부되던 문제(`.gitattributes`로 LF 고정).
- impl+test sub-agent가 스킵된 test를 임의로 실행하던 문제, L1 리뷰가 opus로 승격되던 문제.

## [0.52.0] - 2026-08-23

### Changed
- `auto` 오케스트레이션을 Workflow 스크립트 `scripts/auto.workflow.js`로 옮겼다. 단계 순서·게이트·triage·fix loop가 결정론적으로 동작하고, SKILL.md는 얇은 launcher가 됐다.

## [0.51.0] - 2026-08-17

### Added
- `impl` 종료 직전 Self-Check(Plan 대조 + lint 1회)를 추가하고 결과를 `implSelfCheck`에 기록한다.

### Changed
- lint는 1회만 돌리고, L1 리뷰는 sonnet으로 수행한다.

## [0.50.0] - 2026-08-15

### Fixed
- `review`가 정상 구현을 반복해서 Request Changes로 판정하던 오탐 7건을 고치고, `auto` triage를 구조화해 근거 없는 fix loop를 줄였다.

## [0.49.0] - 2026-08-07

### Added
- 프로젝트 Epic 스코프(`.jira-epic.json`)를 고정하는 `/jira-task epic`. 스코프가 있으면 `create`가 새 이슈를 그 Epic 아래에 만든다.

## [0.48.0] - 2026-08-05

### Fixed
- 서브태스크 크기 산정을 파일군 기준으로 바꿔 0.47.1의 과분해 가드가 실제로 동작하게 했다.

## [0.47.1] - 2026-08-04

### Fixed
- `discover`가 FR 개수만큼 서브태스크를 만들어 과분해하던 문제를 세 지점에서 막았다.

## [0.47.0] - 2026-06-14

### Changed
- 대시보드: loop/auto sub-agent의 활동을 해당 worktree 카드로 라우팅한다.

## [0.46.0] - 2026-06-12

### Added
- `/jira-task loop`: init된 태스크 큐를 순차로 소진하는 태스크 단위 오케스트레이터.

### Fixed
- aggregate `.jira-context.json`의 스키마 오염(`cachedIssue` 최상위 기록)을 자동으로 치유한다.

## [0.45.3] - 2026-06-07

### Changed
- `jira-reviewer`가 증거를 직접 확인한 항목만 충족으로 표시하고, 미확인 항목은 Request Changes로 처리한다.

## [0.45.2] - 2026-06-01

### Fixed
- `auto`가 impl+test와 review를 병렬로 띄워 미완성 코드를 리뷰하던 문제.

## [0.45.1] - 2026-05-31

### Added
- `start`가 실행한 사용자를 담당자로 자동 지정한다.

## [0.45.0] - 2026-05-30

### Changed
- `auto`의 impl과 test를 하나의 sub-agent로 묶어 컨텍스트 재구성 비용을 줄였다.

## [0.44.9] - 2026-05-30

### Added
- `auto`에서 사용자가 "test 스킵"처럼 단계를 명시해 건너뛸 수 있다.

### Changed
- `jira-local-merge`가 미커밋 변경을 질문 없이 커밋하고 `--no-ff`로만 병합한다.

## [0.44.8] - 2026-05-30

### Changed
- phase-gate가 L1에서는 차단 대신 권고(advisory)로 동작한다.

## [0.44.6] - 2026-05-30

### Changed
- L1/L2/L3 등급별 산출물·검증 수준을 `impl`·`test`·`review`까지 확장했다.

## [0.44.5] - 2026-05-24

### Changed
- 대시보드 analytics의 스페이스 선택기를 dropdown으로 바꾸고 최근 추가순으로 정렬한다.

## [0.44.4] - 2026-05-24

### Added
- `start`가 worktree를 만든 뒤 atlassian MCP 설정을 전파한다.

## [0.44.3] - 2026-05-24

### Fixed
- 대시보드 analytics의 스페이스 탐지·집계 정합성과 자격증명 경로 해석을 고치고 뷰를 다시 디자인했다.

## [0.44.2] - 2026-05-22

### Added
- 대시보드 analytics: cycle/lead time, 사람별 처리량, aging WIP, SDLC 퍼널, 에이전트 처리량, priority·epic 분포.

### Fixed
- 좁은 카드에서 SDLC stepper가 잘리던 문제, busy/awaiting 카드 상태가 잘 보이지 않던 문제.

## [0.44.0] - 2026-05-21

### Added
- 대시보드 analytics 데이터 파이프라인: 스페이스 탐지, JQL 수집기, SQLite/JSON 저장소, 상태·처리량 차트.

## [0.43.1] - 2026-05-21

### Changed
- 대시보드 header/footer를 캔버스와 시각적으로 분리했다.

## [0.43.0] - 2026-05-21

### Changed
- 대시보드 UI를 라이트 테마로 다시 디자인했다.

## [0.42.1 – 0.42.2] - 2026-05-21 ~ 2026-05-21

### Fixed
- busy/awaiting 상태의 활성 세션 카드에서 텍스트와 ActivityPanel이 밝은 배경 위에서 보이지 않던 문제(CSS 적용 순서).

## [0.42.0] - 2026-05-20

### Changed
- `approach`가 고정 섹션 대신 작업이 실제로 건드리는 설계 차원만 다뤄, 데이터 모델·트랜잭션 경계 같은 비가역 결정을 코딩 전에 정한다.

## [0.41.1 – 0.41.2] - 2026-05-19 ~ 2026-05-19

### Fixed
- hook payload의 `tool_name`이 객체로 오거나 `cachedIssue`에 Jira 응답 객체가 그대로 저장되면 대시보드가 깨지던(React #31) 문제.

## [0.41.0] - 2026-05-19

### Fixed
- 대시보드가 `workspaces.json` 변경을 재시작 전까지 반영하지 못하던 문제. 파일 변경을 감시해 바로 반영한다.

## [0.40.0] - 2026-05-15

### Added
- 대시보드 SessionCard에도 busy/awaiting 상태를 표시한다.

## [0.39.0] - 2026-05-14

### Fixed
- 0.38.0의 PreToolUse 기반 awaiting 추정을 제거하고 Notification 기반으로 되돌렸다. 느린 도구마다 응답 대기로 표시되던 오탐 때문이다.

## [0.38.0] - 2026-05-14

### Changed
- 대시보드 "응답 대기" 표시가 늦게 켜지는 문제를 PreToolUse 기반 조기 감지로 보정했다.

## [0.37.0] - 2026-05-13

### Changed
- `start`/`approach`/`impl`/`test`/`review`의 context 갱신을 `jira-context-update.py`로 통일했다. `-` status로 상태를 보존하는 기록 전용 호출을 지원한다.

## [0.36.0] - 2026-05-13

### Fixed
- 대시보드가 워크스페이스 하위 디렉터리에서 자격증명을 찾지 못하던 문제, 정리 대상 worktree가 이미 사라졌을 때의 처리.

## [0.35.0] - 2026-05-13

### Fixed
- 대시보드에서 종료된 sub-agent가 계속 active로 남던 문제, Last response가 실시간으로 갱신되지 않던 문제.

## [0.34.0] - 2026-05-07

### Fixed
- L3 Epic에 child가 없으면 `approach`가 빈 시퀀싱 표를 만들지 않고 분해를 안내한다.
- `auto` SKILL.md의 임계값 출처와 흐름을 정리했다.

## [0.33.1 – 0.33.2] - 2026-05-07 ~ 2026-05-07

### Fixed
- `impl`이 구 plan/design 경로를 참조해 `docs/approach/<TASK-ID>.approach.md`를 읽지 않던 문제(0.33.1). `start`·`auto`에 남아 있던 plan/design 참조도 정리했다.

## [0.33.0] - 2026-05-07

### Removed
- `jira-task-plan`·`jira-task-design` 스킬과 `plan`·`design` 템플릿을 제거했다. 해당 단계는 `approach`로 통합됐다.

## [0.32.38] - 2026-05-07

### Added
- phase-gate를 `approach` 기준으로 재배선했다.
- 기존 plan/design 진행 기록을 `approach`로 인정하는 마이그레이션(`jira-context-update.py --migrate-approach`)과 `plan`/`design` alias를 추가했다.

## [0.32.37] - 2026-05-06

### Added
- `/jira-task approach`: plan과 design을 하나로 합친 단계. 작업 규모(L1/L2/L3)에 따라 분량을 조절한다.

### Changed
- 라우팅·`auto`·`report`·대시보드의 단계 목록을 `approach` 기준으로 갱신했다.

## [0.32.36] - 2026-05-06

### Added
- `create --from-requirements`가 Single·Story·Tree 세 가지 분해 형식을 읽는다.

## [0.32.35] - 2026-05-06

### Changed
- `discover`가 반복 인터뷰(최소 4, 최대 10라운드)로 요구사항을 모으고, 3단계 분해와 Technical Approach Hint를 제안한다.

## [0.32.18 – 0.32.34] - 2026-05-04 ~ 2026-05-05

### Added
- 대시보드 Claude Sessions 섹션(SessionCard)과 WorktreeCard 활성 뱃지(0.32.30). SessionStart/SessionEnd hook을 ingest에 연결하고, worktree와 무관한 cwd는 `session_id` 기반 session 항목으로 관리한다(5분 TTL, SessionEnd 시 즉시 제거).
- `start`가 이슈 정보를 보고 생략할 수 있는 단계를 권고하고, `auto`가 그 권고를 반영한다(0.32.21).

### Changed
- 스킬 구조 정리: 인라인 스크립트를 `scripts/`로 분리, 공용 스크립트 lookup을 `skills/_shared/script-lookup.md`로 단일화, 상태 전이 확인 절차를 `skills/_shared/transition-verify.md`로 공유, review/auto의 긴 설명은 `refs/`로 분리했다.
- `discover`가 분해 형식을 Tree로 강제하지 않고 작업에 맞게 Tree/Single을 고른다.
- plan/design/review의 Jira 코멘트를 두 줄 요약으로 줄이고 상세는 첨부 문서로 넘긴다(0.32.33).
- 대시보드 UI 다듬기(빈 상태 카드 중앙 배치, footer 플러그인 버전 표시, blocked 표시를 corner badge로 단순화).

### Fixed
- 그래프 뷰가 간헐적으로 비거나 노드가 다시 배치되던 문제, 엣지가 꼬이고 교차하던 문제(blocks 의존을 계층 깊이에 반영, parent/epic과 blocks 핸들 분리, 부모-자식 세로 정렬).
- worktree 수집기가 `cachedIssue`를 덮어써 관계 데이터가 주기적으로 사라지던 문제.
- SessionCard의 blocked 뱃지 텍스트가 보이지 않던 문제, 취소된 도구가 계속 실행 중으로 표시되던 문제.

## [0.32.1 – 0.32.17] - 2026-05-03 ~ 2026-05-04

### Added
- 대시보드 멀티 워크스페이스 운영(0.32.3): workspace registry 영속화, `dashboard-control.sh`로 여러 워크스페이스 등록·연결, hook ingest의 longest-prefix 매칭, 카드 뷰의 workspace 단위 묶음, 로그의 workspace 식별자.
- `scripts/jira-context-update.py`: worktree-local과 aggregate context를 함께 갱신하는 공용 스크립트. done/merge에 먼저 적용했다(0.32.12).

### Changed
- `impl`은 테스트를 쓰지 않고 테스트 책임을 `test`로 일원화했다. design은 템플릿 복사 후 치환 방식으로 작성하고, plan/design 템플릿은 줄였다.
- init 직후 `start`는 post-init 모드로 중복 작업을 건너뛰고, merge/pr 이후 `done`은 git 호출 없이 기존 기록으로 변경 요약을 만든다.
- `auto`의 review 이중 nesting을 제거하고 scope shortfall triage를 추가했다.
- 대시보드 UI 다듬기(빈 상태 화면 카드화).

### Fixed
- Windows에서 대시보드 hook 페이로드의 한글이 깨지던 문제(argv 대신 stdin 전달), hook cwd와 worktree 경로 구분자가 달라 매칭이 실패하던 문제.
- `cachedIssue` 갱신이 타임존 파싱 때문에 막히던 문제, `cachedIssue.status`를 Jira에서 확인한 값으로 갱신하지 않던 문제, `plan`에 Cache-First가 빠져 있던 문제, merge 타임스탬프에 타임존이 없던 문제.
- 메인 레포에서 `done`을 실행하면 worktree-local context에 `done`이 기록되지 않던 문제, sub-agent 환경에서 `review`를 실행할 수 없던 문제(self-mode 추가).
- 스크립트 lookup이 오래된 플러그인 캐시 버전을 잡던 문제, 대시보드가 stale registry 항목을 primary workspace로 잡던 문제.

## [0.32.0] - 2026-05-03

### Changed
- 스킬 description을 압축해 매 턴 로드되는 토큰을 줄였다.

## [0.31.0] - 2026-05-02

### Added
- 대시보드 그래프 뷰: 카드/그래프 토글, force-directed 계층 레이아웃, 관계별 엣지(blocks/parent/epic), status·assignee 필터, 고립 노드·순환 의존 표시, 렌더 오류 시 카드 뷰 fallback.
- 완료된 worktree 카드의 정리 버튼.
- `cachedIssue`에 parent·epic 정보를 보존한다.

### Fixed
- blocks/blockedBy 방향이 뒤집혀 있던 문제, 카드의 blocks 정보가 갱신 때 사라지던 문제, 카드 스크롤이 버벅이던 문제.

## [0.30.1] - 2026-05-02

### Fixed
- 이벤트가 몰리면 카드의 Last prompt/Last response가 비던 문제.

## [0.30.0] - 2026-05-02

### Added
- 대시보드 카드에 blocker 표시(blocked 배지와 강조 stripe).

## [0.29.1 – 0.29.2] - 2026-05-02 ~ 2026-05-02

### Fixed
- `CLAUDE_PLUGIN_ROOT`가 없는 셸에서 `/jira dashboard`가 실패하던 문제.
- 매핑되지 않은 세션 카드에 실제 cwd와 디렉터리명을 표시한다.

## [0.29.0] - 2026-05-02

### Added
- `/jira dashboard`: 대시보드 셋업·기동·중지·상태 확인을 한 명령으로 처리한다.

## [0.28.1 – 0.28.4] - 2026-05-02 ~ 2026-05-02

### Added
- LIVE 칩에 다음 polling까지의 진행률을 표시하고 서버 수집 주기와 맞췄다.

### Changed
- SDLC stepper에 skipped 상태를 추가했다.
- 대시보드 UI 다듬기(단계 chip 가독성, priority dot 제거, 헤더 여백).

## [0.28.0] - 2026-05-01

### Changed
- 대시보드 UI 개편: sticky header, fixed footer, 정렬·필터, SSE 자동 재연결 보강.

## [0.27.2 – 0.27.7] - 2026-05-01 ~ 2026-05-01

### Added
- 대시보드 카드의 busy/awaiting/stale 상태 표시, Jira 상태 배지 분리, 응답 결론 줄 표시(0.27.2).

### Changed
- README 대시보드 섹션을 카드 상태 표시와 hook 구성에 맞춰 갱신했다.

### Fixed
- 사용자가 응답한 뒤에도 blocked/awaiting 상태가 풀리지 않던 문제.
- 응답 미리보기가 결론 대신 도구 사용 전 안내 문구나 박스 그리기 문자 구분선을 잡던 문제, Stop hook이 transcript 기록보다 먼저 실행돼 잘못된 응답을 잡던 문제.

## [0.26.0] - 2026-05-01

### Added
- Stop hook으로 마지막 응답 미리보기를 카드에 표시한다.

## [0.25.2 – 0.25.5] - 2026-05-01 ~ 2026-05-01

### Added
- 대시보드 카드에 status/priority 컬러 배지와 SDLC stepper(0.25.2). stepper는 단계명·아이콘 chip 형태로 흐름을 보여준다.

### Changed
- 대시보드 웹 빌드 산출물을 git에서 제외하고 빌드 절차를 README에 적었다.
- 대시보드 UI 다듬기(카드·WorktreeCard 레이아웃, 타이포그래피, 모션 효과).

### Fixed
- 서버와 hook forwarder의 기본 포트가 달라 ingest가 실패하던 문제. 8765로 통일했다.
- Jira 한국어 상태값 "검토 중"이 배지 색에 매칭되지 않던 문제.

## [0.25.1] - 2026-05-01

### Added
- 대시보드 React UI(카드 그리드, 활동 패널), `npm run dashboard` 기동과 자동 브라우저 열기.

### Fixed
- 대시보드 cold start 시 `cachedIssue`가 채워지지 않던 문제, `done`이 `cachedIssue`를 갱신하지 않던 문제.

## [0.25.0] - 2026-04-30

### Added
- 실시간 대시보드의 기반: worktree·git·Jira 수집기와 상태 저장소, Claude Code hook 이벤트를 받는 ingest 파이프.

## [0.24.0] - 2026-04-30

### Changed
- 주요 스킬의 상세 절차를 `skills/<name>/refs/`로 분리하는 리팩터링을 마무리했다.

## [0.23.1 – 0.23.2] - 2026-04-30 ~ 2026-04-30

### Changed
- `jira-task-discover` SKILL.md를 538줄에서 236줄로, `jira-task-create` SKILL.md를 694줄에서 249줄로 줄였다. discover는 `templates/requirements.template.md`를 단일 출처로 삼는다.

## [0.23.0] - 2026-04-30

### Added
- 스킬 리팩터링용 회귀 검증 체크리스트 템플릿.

### Changed
- `review`·`init` SKILL.md를 줄였다. review-log 기록은 `scripts/append-review-log.py`로 분리했다.

### Removed
- 플러그인과 무관한 문서와 dogfooding 산출물을 저장소에서 정리했다.

## [0.22.1] - 2026-04-29

### Added
- `scripts/analyze-review-log.py`: 누적 review 통계(횟수, 심각도 분포, 카테고리 빈도, FP 비율)를 출력한다.

### Fixed
- Reviewer Calibration Log의 견고성 보강과 UTC 타임스탬프.

## [0.22.0] - 2026-04-29

### Added
- Reviewer Calibration Log: `review` 결과를 `docs/review-log/`에 기록하고 민감 정보를 redact한다.

## [0.21.1] - 2026-04-29

### Changed
- `auto`의 plan 단계 모델을 sonnet에서 opus로 올렸다.

## [0.21.0] - 2026-04-29

### Changed
- `auto`가 6개 단계를 다시 sub-agent에 위임하고 단계별로 모델을 다르게 쓴다.

## [0.20.0] - 2026-04-29

### Changed
- `discover` 요구사항 템플릿에 Goals↔FR 매핑, 제약 4종 분리, NFR 표를 추가했다.

## [0.19.0] - 2026-04-29

### Changed
- design 템플릿에 결정 근거 기록과 plan과의 양방향 추적을 추가했다.

## [0.18.0] - 2026-04-29

### Changed
- plan 템플릿에 discover 산출물 연결과 결정 근거 기록을 추가했다.
- `.claudeignore`로 탐색 노이즈를 줄였다.

## [0.17.11 – 0.17.20] - 2026-04-28 ~ 2026-04-28

### Added
- phase-gate(0.17.12): 단계 의존 그래프(`hooks/scripts/phase-gate.config.json`)를 기준으로 단계 스킬 호출 전에 선행 단계와 산출물을 확인하는 PreToolUse hook. 우회 수단(환경변수, context 플래그)과 시나리오 테스트를 함께 넣었고, README에 실험적 기능이며 기본 비활성화라는 점과 활성화 방법을 적었다.
- design·test-report·review·pr-description 템플릿. plan 템플릿의 섹션 규약을 통일하고 스킬들의 인라인 섹션 정의를 템플릿 참조로 바꿨다.

### Changed
- `review`를 항상 `jira-reviewer` subagent(opus)에 맡겨 구현한 세션이 자기 코드를 리뷰하지 않게 했다(0.17.19).

### Fixed
- `clean`이 메인 레포의 aggregate `.jira-context.json`을 통째로 지우던 문제.

### Removed
- 쓰이지 않던 `jira-planner`·`jira-reporter` agent를 삭제했다.

## [0.17.1 – 0.17.10] - 2026-04-27 ~ 2026-04-28

### Added
- Cache-First: `start`·`plan`이 가져온 이슈를 `cachedIssue`에 저장하고 이후 단계는 이를 재사용한다(0.17.4).
- `discover --from` 모드에서 기존 자료 간 충돌을 찾아 Open Questions에 넣는다.

### Changed
- `auto`가 sub-agent 위임 없이 부모 컨텍스트에서 단계 스킬을 직접 호출한다(0.21.0에서 되돌림).
- 16개 스킬의 Language Rule 블록을 한 줄 참조로 바꾸고, 네 스킬에 중복돼 있던 첨부 업로드 블록을 `scripts/jira-attach.sh`로 모았다.
- 문서 정리: CLAUDE.md 문서 목록·워크플로 그래프 갱신, 요구사항 템플릿 placeholder 구체화, README 워크플로 다이어그램에 discover 추가, `/jira-local-merge` 표기를 `/jira-task merge`로 통일.

### Fixed
- `init`이 프로젝트 `.mcp.json`을 worktree에 우선 복사하고, user scope로 등록한 MCP 설정(`~/.claude.json` 최상위)도 찾아 전파한다.

## [0.17.0] - 2026-04-27

### Changed
- Jira 조회 호출에 fields·comment_limit·limit를 지정해 응답 크기를 줄였다.

## [0.16.1] - 2026-04-27

### Added
- `discover` 합성 결과에 출처 추적 marker를 붙인다.

## [0.16.0] - 2026-04-27

### Added
- `discover`에 합성 결과 확인 단계를 추가했다.

## [0.15.1] - 2026-04-27

### Added
- design 단계에 Data Model 섹션.

## [0.15.0] - 2026-04-27

### Added
- `create --from-requirements <경로>`: 요구사항 문서의 분해 트리를 읽어 이슈와 Blocks 링크를 만든다.

## [0.14.0] - 2026-04-27

### Changed
- `discover`·`create`를 `completedSteps` 유효 단계에 추가했다.

## [0.13.2] - 2026-04-27

### Added
- `/jira-task discover` 라우팅.

## [0.13.1] - 2026-04-26

### Added
- `templates/requirements.template.md`.

### Changed
- worktree마다 생성되는 `TASK-README.md`를 추적에서 빼고 `.gitignore`에 등록했다.

## [0.13.0] - 2026-04-26

### Added
- `jira-task-discover`: 자연어 주제에서 코드베이스 탐색과 질문을 거쳐 요구사항 분석서를 만든다.

## [0.12.0] - 2026-04-08

### Added
- `/jira-task create`: 대화로 Jira 이슈(서브태스크, Blocks 링크, Epic 연결 포함)를 만든다.

## [0.11.1] - 2026-03-15

### Removed
- `jira-local-merge`의 중복 MCP 설정 정리 단계(`done`이 처리).

## [0.11.0] - 2026-03-13

### Added
- `review`에 lint/format 검사 단계(Node.js/Python/Java).

### Changed
- 스킬의 Python 호출을 자동 승인되는 heredoc 형태로 바꿨다.

## [0.10.1] - 2026-03-13

### Fixed
- `start`가 프로젝트 `README.md`를 덮어쓰던 문제. `TASK-README.md`에 쓴다.

## [0.10.0] - 2026-03-13

### Added
- `/jira-task clean`: worktree·feature 브랜치·MCP 설정·context 파일을 정리한다(`--list`, `--all`, `--dry-run`).

## [0.9.0] - 2026-03-11

### Changed
- `auto`가 각 단계를 독립 sub-agent로 실행해 컨텍스트가 불어나지 않게 했다.

## [0.8.0] - 2026-03-11

### Added
- `auto`의 review 품질 게이트: Request Changes면 자동 수정 후 test → review를 다시 돈다(최대 2회).

## [0.7.1 – 0.7.4] - 2026-03-05 ~ 2026-03-10

### Added
- 세션 시작 시 플러그인에 필요한 권한을 `.claude/settings.json`에 자동 등록한다(0.7.2, 0.70.0에서 제거).

### Fixed
- 첨부 업로드용 자격증명을 `.mcp.json`·`~/.claude.json`에서 찾지 못해 업로드가 실패하던 문제. `~/.claude.json` projects와 `~/.claude/settings.json`도 찾고, Windows 경로 처리 오류를 고쳤다.

## [0.7.0] - 2026-03-05

### Added
- `init` 인자로 개수 외에 이슈 키(서브태스크와 의존 관계 분석)와 자연어를 받는다.

## [0.6.0] - 2026-03-01

### Added
- `/jira-task auto`: start부터 review까지 연쇄 실행하고 `completedSteps` 기준으로 재개한다.
- `/jira setup`: 대화형 MCP 설정 위자드.

## [0.5.1 – 0.5.5] - 2026-02-26 ~ 2026-02-26

### Changed
- Jira 코멘트는 섹션 제목을 영어, 내용을 한국어로 쓴다.
- README를 배지, 비교표, Mermaid 워크플로 다이어그램으로 정리했다.

### Fixed
- MCP 설정 전파 중 Python 탐지 결과가 유실되던 문제, Unix 드라이브 경로를 Windows 형식으로 바꾸지 않던 문제.
- 상태 전이 호출에 일반 텍스트 comment를 넘겨 오류가 나던 문제(ADF 필요).
- `/jira-task`가 하위 스킬을 Skill 도구 대신 Task 도구로 잘못 호출하던 문제.

## [0.5.0] - 2026-02-25

### Fixed
- `test` 스킬의 pytest 실행을 플랫폼 공통 Python 탐지로 바꿨다.

## [0.4.10 – 0.4.13] - 2026-02-24 ~ 2026-02-25

### Fixed
- Windows에서 `python3`가 Microsoft Store 스텁으로 연결돼 MCP 설정 전파가 실패하던 문제. 모든 스킬의 Python 탐지를 Windows/Linux/macOS 공통 방식으로 바꿨다.
- review 다음 단계 안내가 merge를 건너뛰고 pr을 제안하던 문제.

### Removed
- `done`의 PR 생성 로직(`pr` 단계에서 처리).

## [0.4.9] - 2026-02-24

### Changed
- 워크플로를 worktree에서 merge, 메인 레포에서 pr 순서로 재구성했다. merge는 feature 브랜치를 유지하고 In Review로만 전이한다.

## [0.4.8] - 2026-02-24

### Added
- 모든 스킬 출력을 한국어로 쓰는 Language Rule.

## [0.4.2 – 0.4.6] - 2026-02-23 ~ 2026-02-23

### Added
- `jira-local-merge`: 원격 없이 로컬에서 브랜치를 병합한다(0.4.3). `.jira-context.json`에 기록한 `repoRoot`를 사용하고, worktree를 직접 지우지 않고 정리 명령을 안내한다.
- `init`이 상위 프로젝트 MCP 설정을 각 worktree에 전파한다(0.4.3).

### Fixed
- `/jira` 연결 확인이 정상 연결을 실패로 보고하던 문제.
- worktree마다 `.gitignore`를 갱신해 merge 충돌을 막고, `init`이 사용자 프로젝트 `.gitignore`를 갱신하지 못하던 문제를 고쳤다.

## [0.4.1] - 2026-02-22

### Changed
- MCP 서버를 `mcp-jira-cloud`에서 `mcp-atlassian`(uvx)으로 바꾸고 서버 이름을 `atlassian`으로 바꿨다.

## [0.3.1] - 2026-02-19

### Changed
- `JIRA_DEFAULT_PROJECT`가 설정돼 있으면 모든 JQL에 project 조건을 넣는다.

## [0.3.0] - 2026-02-19

### Changed
- MCP 서버를 `mcp-jira-server`에서 `mcp-jira-cloud`로 바꿨다.

## [0.2.0] - 2026-02-18

### Added
- 마켓플레이스 등록(`marketplace.json`), 모든 워크플로 동작의 요약 리포트.
- `plan`이 이슈 정보가 부족하면 먼저 사용자에게 묻는다.
- 세션 시작 hook이 기존 PDCA 문서를 찾아 다음 단계를 제안한다.
- design에 구체적인 테스트 케이스, impl에 단위 테스트 작성 단계.

### Fixed
- `done`이 PR을 중복 생성하던 문제, plugin.json의 hooks 중복 선언으로 인한 로드 오류.

## [0.1.0] - 2026-02-15

### Added
- 최초 공개. Jira와 Claude Code를 연동해 개발 라이프사이클을 자동화하는 플러그인: init, start, plan, design, impl, test, review, pr, done, report 워크플로 스킬.
