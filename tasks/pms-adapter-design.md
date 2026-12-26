# PMS 어댑터 설계 — 1부 Easy Redmine

> 상태: 초안 (2026-12-23). 1단계 구현(v0.103.0, 실제 Jira에서 조회와 쓰기 확인. §7.3). 2단계 구현(v0.104.1, 실제 인스턴스에서 조회 확인. §7.1). 3단계 구현(v0.105.0, 테스트 프로젝트에서 명령별로 확인. §7.2). 4단계 구현(v0.106.0, L1 한 건을 start → auto → 머지 → done까지 확인 2026-12-24. L2 한 건과 `create`·`report`·`init`·`start`·`pr`·`setup` 스킬 확인 2026-12-26. 실제 Jira의 스킬 흐름과 L3는 남음). §8은 정했고(사용자 확인 2026-12-23) 코멘트 링크 형식은 확인하지 못했다.
> 배경: Jira 외 PMS 지원은 사용자가 전에 정한 목표이나 기록이 없어 새로 설계한다(사용자 확인 2026-12-23).

## 1. 목표와 범위

- Jira를 쓰는 레포의 동작은 바꾸지 않는다.
- Easy Redmine(2026년부터 이름은 Easy8)을 쓰는 레포에서 start → approach → test-write → impl → verify → pr → done과 auto를 실행할 수 있다.
- 다음 PMS는 provider 파일 하나와 설정을 더해 붙일 수 있다.

범위 밖: PMS 사이의 이슈 이관·동기화, 레포 하나에서 여러 PMS 동시 사용, 웹훅, dashboard의 Easy Redmine 지원, 다른 PMS의 실제 구현, 플러그인·커맨드 이름 변경.

## 2. 원칙

- **원본 하나**: harness 어댑터(`tasks/harness-adapter-design.md` §1)와 같다. 스킬을 PMS별로 나누지 않는다. 차이는 provider 코드에 두고, 코드로 없앨 수 없는 것만 공용 문서에 한 줄로 적는다.
- **경계는 정규화된 형식**: 스킬과 스크립트는 PMS의 원본 JSON, REST 경로, URL 형식을 알지 않는다.
- **모르면 멈춘다**: 지원하지 않는 기능은 빈 결과가 아니라 "지원하지 않음" 오류로 알린다. 다른 PMS의 자격증명으로 넘어가지 않는다.

## 3. 현재 결합 지점

| 지점 | 근거 | 처리 |
|---|---|---|
| CLI 명령마다 Jira REST 경로 포함 | `scripts/jira-cli.py`의 `cmd_*` | §4.1 |
| 원본 JSON 직접 해석 | `auto-loop.py` `parse_issue`, `load_issues` | §4.2 `children` |
| 코멘트 URL·REST 직접 사용 | `sdlc-gate.py` `JIRA_COMMENT_RE`, `jira_comment` | §4.2 `comment_by_url` |
| 코멘트 URL 조립과 작성자 필드 | `jira-cli.py` `collect_answers`, `collect_fixes` | §4.2 `comments` |
| 완료·진행 상태 이름 | `auto-loop.py` `begin_task`, start·pr·done 스킬 | §5.3 |
| JQL | init·report·epic·create·setup 스킬, `auto-loop.py` | §4.3 |
| 별도 Jira 호출과 자격증명 조회 | dashboard `collectors/jira.js`, `jira-metrics.js`, `credentials.js` | 고치지 않는다. Jira 전용으로 둔다 |

## 4. 구조

### 4.1 진입점과 provider

- 진입점은 `scripts/jira-cli.py` 그대로 둔다. 스킬, 훅, 테스트가 이 이름을 쓰고, `guard-approval.js`는 이 이름으로 승인 줄을 쓰는 호출을 찾는다. 새 이름을 만들면 고칠 곳과 차단이 빠질 곳만 늘어난다.
- PMS마다 다른 코드는 `scripts/pms/jira.py`, `scripts/pms/easyredmine.py`에 둔다.
- 공통으로 남기는 것: 인자 처리, 재시도, 답·위임·수정 요청 파서, 승인 줄 거부, 설정 읽기와 쓰기.
- 승인·답·수정 요청 줄 거부는 provider를 부르기 전 공통 코드에서 한다. provider가 빠뜨릴 수 없게 한다.

### 4.2 provider가 구현할 것

| 기능 | 돌려주는 값 |
|---|---|
| `get` | 지금의 압축 형식(`key, summary, status, issuetype, priority, assignee, parent, labels, description, attachments`). 본문은 markdown 또는 평문 |
| `children` | `[{key, summary, done, labels, blockers: [{key, done}], children: [{key, done}]}]` |
| `find` | `get`에서 본문과 첨부를 뺀 목록 |
| `comments` | `[{id, url, body, created, author: {ids, name}}]`. `body`는 줄 단위 평문 |
| `comment_by_url` | 위의 한 건. 설정된 PMS의 주소가 아니면 오류 |
| `comment`, `create`, `update`, `assign`, `transitions`, `transition`, `link`, `attach`, `download`, `whoami`, `projects` | 지금의 출력 형식 유지 |
| `boards` | Jira 전용. 다른 PMS는 "지원하지 않음" |
| `active_sprints` | `[{id, name, startDate, endDate}]`. Jira는 보드를 거쳐 찾는다. 없으면 빈 목록, 기능이 없으면 "지원하지 않음" |

`--raw`는 Jira 전용으로 남기되 플러그인 안에서는 쓰지 않는다.

### 4.3 검색

JQL은 Easy Redmine에 대응하는 언어가 없다. JQL을 해석하는 변환기는 만들지 않는다. 대신 스킬이 쓰는 조건만 옵션으로 받는 `find`를 더한다.

`find --mine --open --parent <KEY> --type epic --text <글> --sprint <ID> --sort priority --limit N`

스킬의 `search "<JQL>"`은 모두 `find`로 바꾼다. `search`는 Jira에서 사용자가 직접 물을 때만 쓴다. 기본 프로젝트 조건은 `find`도 항상 넣는다.

### 4.4 이슈 키: `RM-1234`

플러그인 안에서는 숫자 ID 앞에 접두어를 붙인 키를 쓰고, provider가 API를 부를 때만 뗀다. 접두어는 설정값이고 기본은 `RM`이다. 영문 대문자만 허용한다.

- 확인(2026-12-23): `phase-gate.js`, `session-start.js`, `auto-loop.py`, `routes/ingest.js`, `metrics-spaces.js`, `conventions.md`의 키 정규식은 `RM-1234`를 모두 받고 `1234`는 모두 받지 않는다. 접두어를 쓰면 이 여섯 곳을 고치지 않는다.
- 숫자만 쓰면 `/jira-task init 5`가 5건인지 5번 이슈인지 구분할 수 없다. `phase-gate.js`는 메인 레포에서 태스크를 찾지 못해 판정 없이 통과시킨다.
- `#1234`는 셸에서 주석이 되고 URL에서 잘린다.
- 대가: Easy Redmine 화면에 없는 표기다. PR 본문과 코멘트에는 이슈 URL을 함께 적는다. 입력은 `#1234`와 이슈 URL도 받아 `RM-1234`로 바꾼다(`conventions.md`의 TASK-ID 감지에 한 줄).

### 4.5 설정

메인 레포 `.jira-context.json`에 둔다. 파일 이름은 바꾸지 않는다.

- `pms`: `jira` 또는 `easyredmine`. 없으면 `jira`.
- `easyredmine` 블록: `url`, `apiKey`, `project`, `keyPrefix`, `bodyFormat`, 상태·트래커 대응표.
- `pms`가 `easyredmine`이면 `JIRA_*` 환경변수와 MCP 설정 파일을 찾지 않는다. 엉뚱한 Jira에 쓰는 것을 막는다.
- `easyredmine` 블록도 `jira` 블록처럼 출력·인용하지 않는다. Redmine의 `users/current` 응답에는 API 키가 들어 있으므로 `whoami`는 필요한 필드만 고른다.
- context의 `source`·`via` 값 `"jira"`는 "PMS 코멘트"라는 뜻으로 그대로 쓴다. 기존 파일을 옮기지 않아도 된다.

## 5. Easy Redmine 대응

근거 표기: [문서]는 공식 문서나 소스로 확인, [실측 필요]는 §7에서 확인한다. 조회 결과는 §7.1에 있다.

| 기능 | Easy Redmine | 근거 |
|---|---|---|
| 인증 | `X-Redmine-API-Key` 헤더. 관리자가 REST API를 켜야 한다 | [문서] |
| 조회·생성·수정 | `/issues.json`, `/issues/{id}.json` | [문서] |
| 상태 변경 | `allowed_statuses` 조회 → `status_id` PUT → 다시 조회 | [문서], 거부 동작은 [실측 필요] |
| 코멘트 | 이슈 PUT의 `notes`, `include=journals` | [문서] |
| 첨부 | `/uploads.json`으로 token을 받아 이슈 PUT. 교체는 업로드 뒤 옛것 삭제 | [문서], 같은 이름의 버전 처리는 [실측 필요] |
| 하위작업 | `parent_issue_id` | [문서] |
| 선행 관계 | relations의 `blocks` | [문서] |
| 라벨 `sdlc-L*` | `tag_list`. 저장되지 않으면 `## SDLC Level` 코멘트 | §7.2 |
| Epic | 전용 개념 없음. 설정한 트래커의 이슈를 부모로 둔다 | 조직 설정에 따름 |
| 스프린트 | §5.5 | 필드는 [문서], 어느 방식인지는 [실측 필요] |

공식 MCP 서버는 OAuth 전용이고 개인 API 키로는 동작하지 않는다. 무인 실행에 맞지 않아 쓰지 않는다.

### 5.1 본문 형식

- 현재 Easy8의 본문은 HTML이고, 구버전은 Textile이나 Markdown일 수 있다. `bodyFormat` 설정으로 정한다.
- 쓸 때: markdown을 해당 형식으로 바꾼다. 지금 `md_to_wiki`가 다루는 문법만 지원한다.
- 읽을 때: HTML을 줄 단위 평문으로 바꾼다. `<p>`, `<br>`, `<li>`가 줄의 시작이 되어야 `ANSWER Q-01 1`을 읽을 수 있다.

### 5.2 사람의 답과 승인 통제

- journal의 작성자는 `user.id`와 이름만 준다. 승인자 표에는 이메일이 아니라 사용자 ID를 적는다: `@gh-login (easyredmine: 42)`. `(jira: …)`는 그대로 읽는다.
- 비공개 메모(`private_notes`)는 읽지 않는다. 답과 수정 요청은 PR에 옮겨 적히므로 볼 수 없던 사람에게 드러난다.
- 코멘트 한 건을 바로 읽는 API가 없다. `comment_by_url`은 이슈의 journals에서 ID로 찾는다. 지금은 `#change-ID`만 받는다. URL 형식(`#note-N`, `#change-ID`)은 [실측 필요].
- `guard-approval.js`는 `curl`로 보내는 본문의 줄 맨 앞만 본다. HTML 본문에서는 `<p>ANSWER Q-01 1</p>`도 답으로 읽히므로, 태그 바로 뒤도 줄의 시작으로 보게 고친다. 회귀 테스트를 `guards.test.js`에 더한다.

### 5.3 상태 변경

Redmine은 허용되지 않은 `status_id`를 오류 없이 무시한다. 함께 보낸 다른 필드는 저장된다.

- `transition`은 보내기 전에 `allowed_statuses`에 있는지 보고, 보낸 뒤 다시 읽어 다르면 실패로 끝낸다.
- 상태만 보낸다. 코멘트를 같이 보내지 않는다.
- 상태 이름은 인스턴스마다 다르다. `진행`, `검토`, `완료` 세 역할에 쓸 상태를 setup에서 고르게 하고 설정에 둔다. 스킬은 역할(`@progress`·`@review`·`@done`)로 요청하고, 설정이 없으면(Jira 포함) 흔한 이름으로 찾는다. `auto-loop.py`는 아직 흔한 이름으로만 찾는다.

### 5.4 요청 한도와 목록

- Easy8 15.3부터 IP당 읽기 150회/분, 쓰기 50회/분이다. 429면 `Retry-After`, 없으면 `RateLimit-Reset`만큼(최대 60초) 기다린다.
- 목록은 기본이 열린 이슈뿐이고 한 번에 100건까지다. `find`는 1,000건을 읽고도 끝나지 않으면 오류로 끝낸다. `children`은 목록 필터 대신 부모의 `include=children`에서 번호를 얻어 한 건씩 읽는다(닫힌 이슈 포함).
- 필터가 무시되면 전체 목록이 올 수 있다. `find`는 받은 이슈가 조건에 맞는지 다시 본다. 기본 프로젝트의 하위 프로젝트에 있는 이슈는 뺀다.

### 5.5 스프린트

플러그인이 스프린트를 쓰는 곳은 init과 report뿐이고, 필요한 것은 두 가지다: 진행 중인 스프린트 찾기, 그 스프린트에서 내 이슈 고르기. 스프린트를 만들거나 이슈를 넣고 빼는 기능은 없다.

Easy8 API에는 스프린트가 두 종류 있다.

| 종류 | 진행 중인 스프린트 찾기 | 내 이슈 고르기 |
|---|---|---|
| 구형 `easy_sprints` | 목록 API가 스펙에 없다. 내 열린 이슈의 `easy_sprint`를 모아 한 건씩 조회하고 `closed`와 기간으로 판정 | 이슈의 `easy_sprint`로 고른다 |
| 신형 `easy_agile_sprints` | 목록 API의 `status`가 `running` | 스프린트가 이슈가 아니라 PBI(제품 백로그 항목)를 담는다. PBI를 거쳐 이슈로 이어지는지 [실측 필요] |

구형은 2단계에 넣는다. 신형은 실측 결과를 보고 넣는다. 신형만 쓰는 인스턴스에서는 지원하지 않는다고 stderr에 알린다. 둘 다 쓰지 않는 프로젝트는 지금처럼 스프린트 없이 담당 이슈로 진행한다.

## 6. 작업 순서

| 단계 | 내용 | 통과 기준 |
|---|---|---|
| 1. 경계 만들기 | provider 분리, `find`·`children`·`comments`·`comment_by_url`, `auto-loop.py`와 `sdlc-gate.py` 이전. Jira만 지원 | 기존 테스트 통과. 실제 Jira에서 조회 명령의 출력이 이전과 같음 |
| 2. Easy Redmine 조회 | 설정, 키 변환, `get`·`find`·`children`·`comments`, `active_sprints`, HTML 읽기 | 가짜 응답 테스트 통과. 실제 인스턴스 조회 |
| 3. Easy Redmine 쓰기 | 코멘트, 상태, 담당자, 첨부, 생성, 관계, 태그, guard 수정 | 테스트 프로젝트에서 각 명령 확인. 거부된 상태 변경이 실패로 보고됨 |
| 4. 스킬 | JQL을 `find`로, 상태를 역할로, setup에 PMS 선택 추가 | 테스트 프로젝트에서 L1 한 건과 L2 한 건을 start부터 done까지. Jira에서도 L1 한 건 |

1단계는 Easy Redmine 접속 없이 할 수 있다. 단계마다 버전을 올리고 CHANGELOG를 쓴다. dashboard는 Easy Redmine 레포에서 "지원하지 않음"으로 표시한다.

## 7. 실측할 것

조회만으로 확인:

1. 버전과 `/easy_swagger` 사용 가능 여부
2. 기존 이슈의 `description`과 `notes` 원문 형식
3. `assigned_to_id=me`, `status_id=open`, `parent_id` 필터가 적용되는지(`total_count` 비교)
4. `allowed_statuses`가 오는지, `users/current`가 되는지
5. 트래커·상태 목록, 화면의 코멘트 링크 형식
6. 쓰는 스프린트의 종류(구형·신형·없음)와 이슈와의 연결

테스트 프로젝트에서 쓰기로 확인:

7. 허용되지 않은 상태를 보냈을 때의 응답
8. HTML 코멘트의 저장 결과, 사람이 화면에서 쓴 `ANSWER Q-01 1`의 원문
9. 같은 이름의 첨부를 다시 올렸을 때
10. `tag_list` 쓰기

### 7.1 조회 결과 (2026-12-23, 일반 사용자의 읽기 전용 키)

| 항목 | 결과 |
|---|---|
| 인증 | 읽기 전용 API 키로 조회된다. 계정마다 일반 키와 읽기 전용 키가 있다 |
| 필터 | `set_filter=1`과 `status_id`(`open`·`closed`·`*`), `assigned_to_id=me`, `parent_id`가 적용된다. `set_filter`가 없으면 닫힌 이슈가 빠진다. 모르는 필터는 무시하고 전체를 준다 |
| 상태 | 예정, 진행중, 검토중, 완료(닫힘). `allowed_statuses`가 온다 |
| 유형 | 일감, 이슈. Epic에 해당하는 유형이 없다. `trackers` 설정으로 대응시킨다 |
| 본문 | 설명은 HTML. 코멘트는 줄 태그 없이 `<a>`만 든 것뿐이었다. 사람이 화면에서 쓴 코멘트의 형식은 확인하지 못했다 |
| 주소 | 본문 링크가 `http://`로 온다 |
| 권한 | `include=children`은 볼 수 없는 하위작업의 번호도 준다. 상세는 403이다 |
| 라벨 | 응답에 `tag_list`가 없다. 태그가 비어서인지 기능이 꺼져서인지 모른다 |
| 스프린트 | 구형은 쓰는 이슈가 없다. 신형은 6건 있으나 기간이 모두 지났거나 시작하지 않은 상태로 남아 있고, 보이는 PBI 4건에 연결된 이슈가 없다. PBI에 스프린트 필드가 없고 스프린트 필터도 무시된다. 신형은 API로 이슈를 고를 수 없어 지원하지 않는다 |
| 코멘트 링크 | 확인하지 못했다. 테스트 코멘트를 쓸 때 본다 |

### 7.2 쓰기 결과 (2026-12-24, 일반 사용자의 API 키, 테스트 프로젝트)

| 항목 | 결과 |
|---|---|
| 상태 | 없는 `status_id`는 422로 거부된다. 있지만 허용되지 않은 상태는 이 계정에서 모두 허용되어 확인하지 못했다. 앞뒤 확인은 그대로 둔다 |
| 코멘트 | HTML이 그대로 저장되고 태그 사이에 `\r\n`이 들어가기도 한다. PUT 응답이 비어 있어 코멘트 id는 이슈에서 다시 찾는다 |
| 자동 코멘트 | 하위 이슈가 바뀌면 상위 이슈에 바꾼 사람 이름으로 자동 코멘트가 달린다 |
| 첨부 | 같은 이름을 다시 올리면 같은 id의 새 버전이 된다. 옛것을 지우지 않는다 |
| 태그 | `tag_list`를 보내도 오류 없이 버린다. 등급은 라벨로 남길 수 없다. `get`과 `children`이 마지막 `## SDLC Level` 코멘트의 등급을 `labels`에 넣는다 |
| 사람의 코멘트 | 화면에서 쓴 두 줄은 `<p>확인했습니다<br>ANSWER …</p>`로 온다. 답으로 바르게 읽힌다 |
| 관계 | 상위와 하위 이슈 사이에는 관계를 만들 수 없다(422) |

### 7.3 실제 Jira (2026-12-24 조회, 2026-12-26 쓰기, 프로젝트 CLAR)

- 조회: 이전 main 버전과 명령별 출력을 비교했고 같았다.
- 쓰기: 시험 이슈 두 건으로 `create`(하위작업 포함)·`comment`·`update`·`assign`·`attach --artifact`(교체)·`download`·`transition @progress|@review|@done`·`link`를 확인했다. CLI 명령만 확인했고 스킬 흐름은 실행하지 않았다.
- `link Blocks A B`가 0.59.0부터 반대로 저장됐다. `POST /issueLink`는 `inwardIssue`가 `outwardIssue`를 막는다고 저장한다. v1.1.1에서 고쳤다.

### 7.4 Easy Redmine 스킬 (2026-12-26, 테스트 프로젝트)

- L2 한 건(RM-4990): `create` → `init`(선행 작업이 남은 하위작업 제외) → `start` → 무인 실행 → 질문 게시 → 사람의 `ANSWER` 반영 → 명세·테스트·구현·검증 → 사람이 draft 해제 → `pr`이 검토중으로 전이.
- `setup`: 기존 연결 확인과 새 저장소의 키 등록 안내까지. 새 저장소에서 키를 등록한 뒤의 이름 대응은 스킬로 이어서 실행하지 않았다.
- 찾아 고친 것: `init`이 worktree의 `.gitignore`를 커밋하지 않은 채 바꿔 첫 검증이 실패했다.

## 8. 결정 (2026-12-23, 사용자)

| # | 질문 | 결정 |
|---|---|---|
| 1 | 이슈 키 표기 | `RM-1234` |
| 2 | 레포와 PMS의 관계 | 우선 레포 하나에 PMS 하나 |
| 3 | 1차 범위 | dashboard는 필요 없어 제외. 스프린트는 넣는다(§5.5) |
