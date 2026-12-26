# pms-cli.py 레퍼런스

플러그인의 모든 Jira 호출을 담당하는 단일 스크립트 (`scripts/pms-cli.py`, Python 3.10+ 표준 라이브러리만). atlassian MCP 서버를 대체한다 — 설계 배경은 `tasks/pms-cli-design.md`, 스킬 작성 규약은 `skills/_shared/pms-cli.md`.

```
python3 <plugin>/scripts/pms-cli.py <subcommand> [args] [--fields a,b] [--limit N] [--raw]
```

## 자격증명

정본은 **메인 레포 `.greenlight-context.json`의 `jira` 블록**과 같은 폴더의 `.greenlight-credentials.json`(API 키만) — 워크스페이스 단위이며 worktree에서도 메인 레포 파일을 찾아 읽는다 (`git rev-parse --git-common-dir`). 조회 순서: `jira` 블록 → 환경변수(`JIRA_URL`/`JIRA_USERNAME`/`JIRA_API_TOKEN`/`JIRA_DEFAULT_PROJECT`) → 레거시 MCP 설정(`.mcp.json`, `~/.claude.json`, `.claude/settings*.json`). 블록이 없을 때 뒤의 둘에서 찾으면 자동으로 블록에 기입하고, `.greenlight-context.json`이 `.gitignore`에 없으면 추가한다.

| 명령 | 설명 |
|---|---|
| `config set <url> <username> <token> [project]` | 블록 기록 (gitignore 자동 등록) |
| `config split-key` | v1.1.0 전 설정처럼 블록 안에 남은 키를 `.greenlight-credentials.json`으로 옮긴다. `init`·`loop`·`setup`이 부른다 |
| `config show` | 블록 조회 — 토큰은 `ATAT…5AA9`처럼 마스킹 |

### 예시

```
$ python3 scripts/pms-cli.py config set https://example.atlassian.net myid@example.com <token>
$ python3 scripts/pms-cli.py config show
{"url":"https://example.atlassian.net","username":"myid@example.com","apiToken":"ATAT…5AA9","project":null}
```

### Easy Redmine (experimental)

```
$ python3 scripts/pms-cli.py config set --pms easyredmine https://pm.example.com - myproject   # 키는 stdin으로 준다
```

`.greenlight-context.json`의 `pms`를 `easyredmine`으로 바꾸고 `easyredmine` 블록 `{url, project, keyPrefix, bodyFormat}`에, 키는 `.greenlight-credentials.json`에 적는다. 기본 프로젝트는 `config project <key>`, 이름 대응은 `config options`로 보고 `config map '{"trackers": {"Epic": "일감"}, "priorities": {"High": "상"}, "statuses": {"review": "검토중"}}'`로 정한다. 이때 `jira` 블록과 `JIRA_*` 환경변수는 쓰지 않는다. 키는 `RM-1234`이고 `#1234`와 이슈 URL도 받는다. `search`·`boards`·`sprints`는 오류로 끝난다. 태그를 저장하지 않는 인스턴스에서 라벨을 쓰면 `update`는 오류로, `create`는 `warnings`로 알린다. 같은 이름의 첨부는 새 버전으로 쌓인다. 비공개 메모는 읽지 않는다. 설계는 `tasks/pms-adapter-design.md`.

토큰은 어떤 서브커맨드 출력에도 나오지 않는다. 스킬은 `jira` 블록을 인용·출력하지 않는다.

## 서브커맨드

| 명령 | 인자 | 출력 (압축 JSON) |
|---|---|---|
| `get` | `<KEY>` | `{key, summary, status, issuetype, priority, assignee, parent, labels, description, attachments[{id, filename, mimeType, size}]}` |
| `search` | `"<JQL>" [--limit N]` | `[{key, summary, status, issuetype, priority, assignee, parent, labels}]` — `project`가 설정돼 있고 JQL에 project 조건이 없으면 자동 삽입 |
| `find` | `[--mine] [--open] [--parent KEY] [--type T] [--text 글] [--sprint ID] [--sort priority\|created\|status] [--project P] [--limit N]` | `search`와 같은 목록 — JQL 없이 조건을 모두 만족하는 이슈 |
| `children` | `<KEY>` | `[{key, summary, done, labels, blockers[{key, done}], children[{key, done}]}]` — 끝난 하위작업도 포함 |
| `comment` | `<KEY> <markdown \| - \| @file>` | `{id, created}` — markdown→wiki 변환 (제목·굵게·인라인/블록 코드·불릿·번호·표·링크·구분선) |
| `transitions` | `<KEY>` | `[{id, name, to}]` |
| `url` | `<KEY>` | `{key, url}` |
| `transition` | `<KEY> <id \| 상태명 \| @progress \| @review \| @done>` | `{key, status}` — 전이 후 재조회한 실제 상태 (별도 fresh fetch 불필요) |
| `whoami` | — | `{accountId, displayName, email}` |
| `assign` | `<KEY> [accountId \| me]` | `{key, assignee}` |
| `update` | `<KEY> '<fields json>'` | `{key, updated: [필드명]}` — `description`은 markdown으로 주면 변환 |
| `create` | `'<json>' \| @file` | `{key, id}` — `{"project","summary","issuetype","description","parent","labels","priority","assignee":"me"}` |
| `link` | `<TYPE> <OUTWARD> <INWARD>` | 예: `link Blocks MAE-1 MAE-2` = MAE-1 blocks MAE-2 |
| `epic-link` | `<KEY> <EPIC>` | parent 필드 설정 |
| `boards` | `[PROJECT]` | `[{id, name, type}]` |
| `sprints` | `<BOARD-ID> [active\|future\|closed]` | `[{id, name, state, startDate, endDate}]` |
| `active-sprints` | `[--project P]` | `[{id, name, startDate, endDate}]` — 기본 프로젝트의 진행 중인 스프린트 |
| `projects` | — | `[{key, name, type}]` |
| `link-types` | — | `[{name, inward, outward}]` |
| `attach` | `<KEY> <file>...` | `[{file, id}]` |
| `download` | `<DIR> <ATTACHMENT-ID>...` | `[{id, path, mimeType, size}]` — `DIR/<filename>`로 저장 |

`--fields subtasks,issuelinks`처럼 압축 필드 밖의 raw 필드를 덧붙일 수 있고, `--raw`는 API 응답 전체를 돌려준다. avatar·self URL·reporter·worklog는 기본 출력에 절대 포함되지 않는다 (sub-agent 컨텍스트 절약).

## 종료 코드와 에러

| exit | 의미 | stderr |
|---|---|---|
| 0 | 성공 | — |
| 1 | HTTP 4xx/5xx | `pms-cli: 401 Unauthorized — 토큰/이메일 확인 (/greenlight setup) <Jira 에러 메시지>` |
| 2 | 인자 누락·자격증명 없음·네트워크 오류 | `pms-cli: …` |

`loop`의 시스템 실패 판정은 이 메시지를 그대로 매칭한다 (401/403 → 전체 중단).

## API

REST v2 (`/rest/api/2/…`) — description·코멘트가 wiki markup 문자열이라 ADF 변환이 필요 없다. 검색만 v3 `/rest/api/3/search/jql` (구 `/search`는 Jira Cloud에서 제거됨, `nextPageToken` 페이지네이션). 애자일은 `/rest/agile/1.0/…`.

## 프로젝트별 주의

- 로컬라이즈된 Jira(한국어 등)는 이슈 타입명이 다르다 — 예: MAE 프로젝트는 상위 `작업`, 하위 `Subtask`, `Story` 없음. `create` 전에 `projects`/기존 이슈의 `issuetype`으로 확인.
- 우선순위 이름도 로컬라이즈될 수 있다 — 모르면 `priority`를 생략(기본값).
