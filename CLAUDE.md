# CLAUDE.md

이 저장소는 이슈(Jira, Easy Redmine)를 명세부터 검증된 PR까지 진행하고 사람이 정할 지점에서 멈추는 **Claude Code 플러그인** `greenlight`(옛 이름 `jira-integration`)이다. 이 문서는 플러그인 자체를 **개발/유지보수**할 때 필요한 컨벤션을 다룬다. 최종 사용자 문서는 `README.md` 참고.

## 작업 원칙

- **Surgical Changes**: 요청과 직접 관련된 라인만 수정. 인접 코드 "개선"/포맷팅 변경 금지. 본인의 변경으로 생긴 orphan import/변수만 정리하고, 기존 dead code는 건드리지 않는다.
- **Simplicity First**: 요청되지 않은 추상화/설정 옵션/방어 코드 추가 금지. 스킬은 prompt 마크다운이므로 분량이 곧 토큰 비용이다.
- **문장보다 검사**: 에이전트의 실수를 고칠 때 스킬에 문장을 더하기 전에 훅·스크립트·테스트로 막을 수 있는지 먼저 본다. 명령어 패턴, 파일 경로, 파일 내용으로 판정할 수 있는 규칙은 코드로 옮기고(`hooks/scripts/guard-*.js`, `sdlc-gate.py`, `pms-cli.py`) 스킬에는 할 일만 한 줄 남긴다.
- **버전 동기화**: 스킬/훅/스크립트/설정이 바뀌면 `.claude-plugin/plugin.json`의 `version`도 반드시 함께 올린다 (안 올리면 마켓플레이스 업데이트가 감지 안 됨). 같은 변경에서 `CHANGELOG.md`에 그 버전 섹션(Added/Changed/Fixed/Removed, 사용자 관점 한국어)을 추가한다. bump 없는 커밋은 `[Unreleased]`에 적고 다음 bump 때 그 버전으로 옮긴다.

## 이름과 호환 (v1.0.0)

새 이름은 greenlight이고 옛 `jira-*` 이름은 **모두 계속 동작해야 한다**(사용자 결정 2026-12-24). 예외: `/jira`·`/jira-task`는 자동완성에서 빼려고 `user-invocable: false`로 두었고 직접 입력할 수 없다(사용자 결정 2026-12-26, 숨기면서 입력만 되게 하는 설정은 없음). 이름을 다루는 코드는 `scripts/names.js`와 `scripts/greenlight_names.py`에만 둔다. context 경로는 파일명을 직접 쓰지 않고 `contextPath(dir)`·`gln.ctx(dir)`·`gln.resolve(path)`로 얻는다. guard의 정규식에는 옛 이름과 새 이름을 함께 넣는다 — 하나가 빠지면 오류 없이 보호가 꺼진다. `skills/greenlight-<x>`를 더하면 옛 이름 별칭도 더한다(예전에 있던 스킬만). 저장소는 `mzd-hseokkim/greenlight`로 바꿨다(2026-12-26). 옛 주소는 GitHub가 연결해 주므로 `jira-claude-code-integration`이라는 이름의 저장소를 새로 만들지 않는다(만들면 연결이 끊긴다). 마켓플레이스 이름도 `greenlight`로 바꿨다(1.1.2). 이미 등록한 PC는 옛 이름 `@jira-claude-code-integration`으로 계속 업데이트되고, 새로 설치할 때만 `@greenlight`를 쓴다(2026-12-26 실측). `marketplace.json`에는 `greenlight`와 `jira-integration`을 둘 다 둔다(`renames`를 쓰면 옛 이름으로 업데이트·설치할 수 없다, 2026-12-24 실측). 옛 이름으로 설치하면 캐시 폴더도 `jira-integration/`이므로 설치 경로를 찾는 코드는 두 폴더를 모두 본다. 회귀 테스트: `tests/test_old_names.py`.

## Repository Layout

- `skills/` — `/greenlight` SKILL.md 프롬프트 (단계별 1개)
- `commands/` — 슬래시 커맨드 정의
- `agents/` — 서브에이전트 정의 (greenlight-reviewer = verify 단계 검증 세션)
- `hooks/` — phase-gate 훅 + 동기화 스크립트 (`hooks/hooks.json` 자동 로드)
- `scripts/` — 공용 헬퍼 (`pms-attach.sh`, `context-update.py`, dashboard 서버 등)
- `templates/` — 문서 템플릿 (`sdlc/` 표준 산출물·PR 양식 사본, requirements, report)
- `tests/` — 플러그인 테스트
- `docs/` — 내부 문서 (`mcp-atlassian-tools.md`, requirements/plan/design/test 산출물)

빌드/테스트 스크립트는 `package.json`의 scripts 참고.

## Jira 호출: `scripts/pms-cli.py` (v0.61.0+ 전 스킬)

모든 스킬은 **`scripts/pms-cli.py`**를 Bash로 호출한다 (MCP 도구 사용 금지) — 표준 라이브러리 REST(v2 + search는 v3 `search/jql`), 압축 JSON 출력, 코멘트는 markdown→wiki 변환. PMS 전용 코드(REST 경로·원본 JSON·본문 변환)는 `scripts/pms/jira.py`·`scripts/pms/easyredmine.py`에만 두고, `pms-cli.py`와 호출자는 PMS와 무관한 형식만 다룬다(설계 `tasks/pms-adapter-design.md`). 규약·MCP 대응표: `skills/_shared/pms-cli.md`, 설계: `tasks/pms-cli-design.md`. 자격증명(v0.60.0): **메인 레포 `.greenlight-context.json`의 `jira` 블록** `{url, username, project}`과 같은 폴더의 `.greenlight-credentials.json`(API 키만, v1.1.0)이 정본. 블록에 남은 옛 키도 읽고, `config split-key`(init·loop·setup이 부름)와 `config set`만 옮긴다 — 조회 명령이 옮기면 같은 레포를 쓰는 옛 버전이 멈춘다 — `pms-cli.py config set`으로 기록, worktree에서는 `--git-common-dir`로 메인 레포 파일을 찾아 읽으므로 복제 금지. 조회 순서: `jira` 블록 → 환경변수 → (레거시 폴백) MCP 설정 파일. 블록이 없을 때 뒤의 둘에서 찾으면 자동으로 블록에 기입하고 .gitignore 미등록이면 등록까지 한다(정보 알림). 스킬은 `jira`·`easyredmine` 블록을 출력·인용하지 않는다 (토큰 노출 경로 차단). 스킬에는 JQL·상태 이름·이슈 URL 형식을 쓰지 않는다 — `find`, `transition @progress|@review|@done`, `url`을 쓴다.

atlassian MCP 서버는 **선택**(`/greenlight setup --mcp`, 대화 중 ad-hoc 질의용)이며 플러그인 워크플로에는 쓰지 않는다. 레퍼런스: `docs/pms-cli.md` (구 `docs/mcp-atlassian-tools.md`는 선택 MCP용으로만 유지). 첨부 업로드는 `pms-cli.py attach`(`pms-attach.sh`는 호환 유지).

## Skill Authoring Conventions

- **Language Rule**: 모든 `/greenlight` 스킬 출력은 한국어. 사용자 응답·생성 문서·Jira 코멘트 본문 모두. 예외: 코드/변수명/브랜치명/파일명/명령어는 영어. Jira 코멘트의 섹션 제목(##, ###)은 영어, 내용은 한국어.

- **글쓰기 규칙**: 사람이 읽는 출력의 문체·순서·용어 규칙은 `skills/_shared/writing.md`가 단일 출처다. `conventions.md`가 연결하며, 스킬에 문체 규칙을 다시 적지 않는다. `agents/greenlight-reviewer.md`만 해당 내용을 짧게 직접 적는다.

- **Markdown for Jira comments**: Jira 코멘트는 마크다운으로 작성.

- **Cache-First Fetch** (approach/test-write/impl/verify/done): 호출 직전 `.greenlight-context.json`의 `cachedIssue`를 먼저 확인.
  1. `cachedIssue.key === <TASK-ID>`이고 `fetchedAt`이 있으면 그 값 사용 → `pms-cli.py get` 호출 **생략**. 필드 목록은 따지지 않는다(`cachedIssue`는 항상 `get` 출력 전체).
  2. miss면 `pms-cli.py get <KEY> --fields subtasks,issuelinks > <파일>` 후 `context-update.py <KEY> - - <worktree ctx> --cache-issue <파일>`로 저장 (LLM이 JSON을 직접 편집하지 않는다).
  3. 강제 새로고침은 사용자가 `cachedIssue`를 수동 삭제.
  4. `cachedIssue`는 **worktree-local context에만** 기록한다 — `tasks[]`가 있는 aggregate 파일 최상위에는 절대 기록 금지 (스키마 오염; `context-update.py`가 발견 시 자동 제거).

- **공용 스크립트 lookup**: 워크트리 cwd에서는 플러그인 `scripts/`가 직접 보이지 않으므로 호출 직전 lookup으로 절대 경로를 결정한다. 단일 출처: `skills/_shared/script-lookup.md`. 각 스킬은 호출 직전 그 파일을 Read한 뒤 `SCRIPT_NAME` / `OUT_VAR`를 셋업하고 lookup 블록을 실행.
  - 첨부 업로드는 `pms-cli.py attach <KEY> <file> --artifact`(approach/verify — `<KEY>.<파일명>`으로 올리고 본인이 올린 같은 이름을 교체). `pms-attach.sh`는 호환 래퍼.
  - `context-update.py` (start/approach/test-write/impl/verify/pr/done): worktree-local + aggregate `.greenlight-context.json` 두 개의 `completedSteps`/`status`/`<step>At`/`cachedIssue` 갱신.
    호출: `python3 "$CTX_UPDATE_PY" <TASK-ID> <step> <status> <ctx-file> [<ctx-file>...]`.
    `status="-"`는 status/cachedIssue.status를 그대로 보존(Jira transition 없는 record-only 단계용). `--patch`로 `level`·`riskSignals`·`stackedOn`(aggregate에도 반영)과 `activeRole`·`planApproval` 등(worktree만)을 기록하고, 값이 `null`이면 키를 지운다. `--ledger`는 약속 장부(worktree만, id 병합·`D-NN` 자동 부여, 규약 `skills/_shared/ledger.md`, 회귀 테스트 `tests/test_context_update_ledger.py`). `--questions`는 사람에게 묻는 질문과 답(worktree만, `Q-NN` 자동 부여, 선택지 2~4개, 답 없는 질문 3건 상한, Jira 답은 `pms-cli.py answers pull`만 기록, 회귀 테스트 `tests/test_context_update_questions.py`). `verify`는 통과 수치·경고 목록(`verifyResult.warnings`)·커밋·push·검사 통과 기록이 맞고, `verification.md`에 코드 읽기만으로 충족이라 한 수용 조건이 없어야 기록된다(`tests/test_verify_record.py`). context 파일은 이 스크립트의 `file_lock`·`read_ctx`·`write_ctx`로만 쓴다(잠금과 교체 쓰기 — 직접 `open(…, "w")` 금지, 회귀 테스트 `tests/test_context_store.py`). 표준 호출 스니펫: `skills/_shared/context-update.md`.
  - `sdlc-gate.py` (start/approach/test-write/pr/done/loop): 산출물 승인(`check <KEY> <intent|spec|plan>`)과 PR 상태(`pr-state <KEY>`), 재오픈 여부(`prior-prs <KEY>`)를 GitHub·git 사실로 판정하고, 산출물의 코드 블록·버그 이슈의 `AC-01 [재현]`·미결 질문의 결정 기록(`lint --key <KEY> <파일>…`)을 커밋 전에 잡는다. 재오픈 이슈는 context `supersededPrs`의 이전 PR을 승인·머지 판정에서 빼고, `check`는 열린 PR의 승인만 인정하고, 승인자 표는 base 브랜치의 `AGENTS.md`에서 읽으며, spec 결정 기록과 질문의 답을 PR·Jira의 실제 코멘트와 대조한다. 산출물 lint는 `guard-task-commands.js`가 산출물 커밋마다 다시 실행한다. 승인을 LLM이 판단하지 않는다 — 스킬은 exit code와 JSON만 따른다. 승인 형식·판정 규칙은 스크립트 docstring, 설계는 `tasks/sdlc-alignment-design.md` §6.
  - `ensure-workflow-dir.py`(setup, auto 실패 시): 플러그인 설치 경로를 사용자 settings.json의 `permissions.additionalDirectories`에 등록. Workflow 도구가 `scriptPath`를 cwd·추가 디렉터리 안의 파일로 제한하므로 auto의 전제 조건이다.
  - `verify-checks.py` (verify Step 1.5): `AGENTS.md`의 검사 명령을 LLM 검증 전에 실행해 exit code로 판정한다(0 통과 / 1 실패 / 2 명령 없음 / 3 시간 초과 — 540초에 프로세스 트리를 끝낸다). 통과 결과는 작업 트리 내용 해시로 worktree git 디렉터리에 남겨 같은 내용이면 다시 돌리지 않는다. `--quick`은 값싼 검사(`AGENTS.md` "## 프로젝트 정보"의 `- 빠른 검사 명령:`, 없으면 `detect-lint.sh`가 찾은 포맷 도구를 바뀐 파일에만)로, verify가 전체 검사 전에 돌리고 `context-update.py`가 `impl` 기록 전에 돌려 실패하면 거부한다(`tests/test_impl_quick_check.py`). `--start`·`--wait`·`--cancel`은 전체 검사를 따로 띄워 verify가 수용 조건 판정과 같이 진행하게 한다(재검증은 직전 실패 항목을 먼저 보고 남은 것이 있으면 검사를 그만둔다). 언어별 지식은 넣지 않는다 — 명령은 전사 표준 ai-kit의 "## 검사"가 정한다. 회귀 테스트: `tests/test_verify_checks.py`.
  - `test-failure-check.py` (test-write Step 3): 새 테스트를 JUnit XML 보고서로 실행한 결과에서 실패·오류마다 단언 실패나 껍데기의 `not implemented` 표지가 있는지 판정한다(0 모두 올바른 이유 / 1 그 밖의 실패 / 2 보고서 없음·오래됨·실행된 테스트 없음 / 3 실패 0건). 단언 표지는 주요 러너 기본값에 `AGENTS.md` "## 프로젝트 정보"의 `- 단언 실패 표지:` 줄을 더한다. 통과하면 테스트 파일 내용 해시를 worktree git 디렉터리에 남기고, `guard-task-commands.js`가 test-writer의 테스트 커밋에서 대조한다. 회귀 테스트: `tests/test_test_failure_check.py`.
  - 그 외: `propagate-mcp-config.sh`(init), `append-review-log-wrapper.sh`(verify), `cleanup-worktree-mcp.py`(done), `auto.workflow.js`(auto — Workflow `scriptPath`로 실행, bash 호출 아님), `auto-claude.js`(Claude 무인 실행기 — `claude -p "/greenlight auto <KEY>"`를 무인 실행 설정으로 돌리고, 사람을 기다리며 멈추면 LLM 없이 재개 신호(`answers pull`, `sdlc-gate.py check`)만 확인하다가 이어서 실행한다. status별 행동은 `docs/run-log/README.md` "외부 실행기 계약", `--json`의 이벤트 형식은 같은 문서 "greenlight-auto --json", 회귀 테스트 `tests/auto-claude.test.js`), `auto-loop.py`(experimental — 부모 이슈의 하위작업을 `Blocks` 순서대로 `auto-claude.js --once --json`으로 실행하고, 검증을 통과하면 통합 브랜치 `feature/<부모>`에 fast-forward로 합친 뒤 최종 draft PR을 만든다. 하위작업 context의 `baseBranch`는 통합 브랜치, `landingBranch`는 기본 브랜치이고, 승인자 표·CODEOWNERS·머지 판정은 `landingBranch`를 쓴다. 설계 `tasks/sequential-subtasks-design.md`, 회귀 테스트 `tests/test_auto_loop.py`), `auto-codex.js`(Codex auto — 같은 `auto.workflow.js`를 로드해 `agent()`를 단계마다 `codex exec`로 대신하는 runner, 사용자가 터미널에서 실행), `auto-run.py`(auto 실행 전후 처리 `begin`·`end` — 잠금, Jira 답 반영과 Ready 판정, 질문 게시, 테스트 이견·결정 요청·검증 미통과로 끝난 결과·통과했지만 남은 경고(context `verifyResult.warnings`, 검증 한 번에 한 번만)를 질문으로 바꾸기(검증 미통과 질문에 "직접 본다"고 답하면 context `handedOver`가 남아 다음 실행이 `handed_over`로 끝난다. 구현 중 테스트 이견은 workflow가 먼저 test-write 세션에 판정시키고, 그 뒤에도 남은 것만 질문이 된다. 사람이 고치기로 한 이견은 context `pendingTestDispute`로 다시 도는 test-write에 넘기고, 그 뒤 커밋이 없으면 `context-update.py`가 `test-write` 기록을 거부한다 — `tests/test_test_dispute_record.py`), Jira 코멘트와 PR의 `FIX` 수정 요청 읽기와 답글(Jira 요청은 `pms-cli.py fixes pull`로 읽고 Jira에 답한 뒤 PR에도 기록한다), run-log. `sync-base`는 loop build가 구현 전에 base를 맞출 때 쓴다. Claude launcher와 Codex runner가 같이 쓴다. 회귀 테스트 `tests/test_auto_run.py`), `append-run-log.py`(실행 결과를 `docs/run-log/_index.jsonl`에 기록 — auto는 `auto-run.py`가, loop는 직접 부른다), `detect-lint.sh`(impl/verify/fix — 선언된 lint/format 도구 판정 1회 호출).
  - `clean-worktree.py`(clean): **worktree 삭제의 유일한 경로.** `git worktree remove`는 Windows에서 worktree 안의 junction/dir symlink를 따라 들어가 대상(메인 레포 `node_modules` → workspace 링크 → `packages/**`)까지 지운다 — `--force` 없이도, 실측 git 2.53 (2026-08-26). 스크립트는 링크를 먼저 끊고 0개 검증 후에만 git을 호출하며, 메인 레포 tracked 파일 소실을 사후 감지한다. 스킬·에이전트가 `git worktree remove`/재귀 삭제를 직접 실행하지 않도록 `hooks/scripts/guard-worktree-remove.js`(PreToolUse)가 Windows에서 Bash/PowerShell의 `git worktree remove`를 거부한다(macOS·Linux의 git은 링크를 따라가지 않으므로 허용). 회귀 테스트: `tests/test_clean_worktree_links.py`. dashboard `routes/cleanup.js`도 동일 순서.
  - `hooks/scripts/deny-log.js`: 모든 guard·phase-gate가 deny/warn/bypass 판정을 `record(input, {guard, rule})`로 `~/.claude/greenlight/guard-log.jsonl`에 남긴다(명령 본문 제외). 새 guard 규칙에는 고유 `rule` ID를 붙인다. 직접 실행하면 규칙별 건수. 회귀 테스트: `guards.test.js` L1·L2.
  - **auto 경유 시 lookup 생략**: auto launcher가 `scriptsDir`를 Workflow args로 넘기고 stage prompt가 절대 경로를 제시한다. 스킬 본문의 lookup 블록은 "prompt에 경로가 없을 때만" 실행 (호출 1회 ≈ 10초 — 의식 호출 최소화 원칙).

- **상태 전환 전 항상 이슈 상세 fetch** (`jira_get_transitions` → `jira_transition_issue`에 transitionId 전달).

- **Context 파일**: 활성 작업 컨텍스트는 `.greenlight-context.json`(gitignored). 브랜치 패턴 `feature/<TASK-ID>`, 워크트리 위치 `../<project>_worktree/<TASK-ID>`.

- **Epic 스코프 파일**: `.greenlight-epic.json`(gitignored, 메인 레포 루트 1곳만 정본 — worktree에 복제하지 않음). `/greenlight epic`이 쓰고 `create`만 읽는다. 규약 단일 출처는 `skills/_shared/epic-scope.md`. `init`/`report`의 JQL에는 영향을 주지 않는다.

- **요구사항 문서 ↔ 티켓 연결**: 요구사항 문서가 내용의 정본이고, 티켓 description의 `Requirements:` 출처 줄과 문서 노드의 `[<KEY>]` 표기로 양방향 연결한다. `create --from-requirements`가 쓰고 `approach`가 읽는다. 규약 단일 출처는 `skills/_shared/requirements-link.md` — 스킬 본문에 형식을 다시 적지 않는다.

- **Progress 추적**: 각 스킬은 완료 시 `.greenlight-context.json`의 `completedSteps`에 자기 단계를 추가(중복 방지). 유효 단계: `discover`, `create`, `init`, `start`, `approach`, `test-write`, `impl`, `verify`, `pr`, `done` (v0.70.0 — `test`/`review`/`merge`는 폐지. `pr`은 사람이 draft를 풀어 리뷰를 요청한 시점). `done`은 worktree-local에 기록하고 **aggregate에서는 항목을 제거**한다 (완료 태스크를 큐 파일에 누적하지 않음 — 이력은 run-log/review-log). 기존 누적분은 `context-update.py --prune-done <aggregate>`로 일괄 정리. Completion Summary의 Progress `✓`는 `completedSteps`에서 생성. (`plan`/`design`은 MAE-350에서 `approach`로 통합되어 제거됨; 기존 task의 stale 흔적은 마이그레이션 로직이 처리.)

- **SDLC 표준 정합 (v0.70.0)**: 전사 표준 `mzd-software-development-standard/00-ai-native-sdlc-process`를 따른다. 설계·결정: `tasks/sdlc-alignment-design.md`.
  - 등급은 start가 확정해 context `level` + Jira 라벨 `sdlc-L1|L2|L3`에 기록한다(단일 출처 `skills/_shared/sdlc-level.md`). 이후 단계는 issuetype으로 등급을 추정하지 않는다. create/discover의 분해 형태는 `single`/`story`/`tree`로 등급과 이름을 나눈다.
  - 산출물은 사용자 레포 `work/<KEY>/`(intent·spec·plan·evidence)에 커밋하고 Jira에는 사본을 첨부한다. 양식은 `templates/sdlc/`의 표준 사본 — 고치지 말고 표준이 바뀌면 통째로 교체한다.
  - 역할 분리: test-write(`test-writer`) / impl(`implementer`) / verify(`verifier`)는 서로 다른 세션이고, context `activeRole`을 `hooks/scripts/guard-test-files.js`가 읽어 쓰기를 막는다. 역할 표시가 없어도 test-write가 끝난 태스크에서는 테스트 파일 쓰기를 막는다(v0.87.0).
  - 에이전트는 승인하지 않는다: `APPROVE <artifact> <sha>` 줄은 jira-cli와 `guard-approval.js`가 거부한다(답 `ANSWER`·위임 `DELEGATE`·수정 요청 `FIX` 줄과 읽지 못한 본문 파일도 거부). 승인자가 작업을 실행하는 본인이면(`check` 출력 `mode: self` — 승인자 목록에 지금 gh 계정, 답 없는 질문 없음) 승인 코멘트 없이 통과하고, 사람의 판단은 approach Step 2.5 질문의 답으로 받는다(v0.86.0). draft 해제·머지는 사람. 로컬 병합 없음. PR 생성·본문 규약은 `skills/_shared/pr-body.md`.
  - 커밋은 단계가 만든 파일만 명시적으로 add한다. `git add -A`·`git commit -a`·`--no-verify`·`gh pr ready`·`gh pr merge`는 진행 중인 태스크의 worktree에서 `hooks/scripts/guard-task-commands.js`가 거부한다. `verify`가 기록된 뒤 `work/<KEY>/` 밖 파일을 올리는 커밋도 거부한다(v0.87.0) — 검증 뒤 수정은 `--remove-step verify` 후 fix 단계(auto `fixItems`)와 재검증으로 간다.

- **산출물(spec·plan 등)에 코드 스니펫 금지** (토큰 낭비).

- **harness 중립 (v0.71.0)**: 같은 원본을 Codex에도 설치한다(`tasks/harness-adapter-design.md`). 스킬은 첫 줄에서 `skills/_shared/conventions.md`(언어, TASK-ID 감지, Cache-First, harness 차이)를 읽는다. harness마다 다른 동작(질문 도구, scratchpad, 다음 단계 안내 문법, 작성 도구 기록, auto·loop 지원)은 그 표에만 쓰고 스킬을 harness별로 나누지 않는다. SKILL.md 본문의 `${CLAUDE_PLUGIN_ROOT}`는 Claude Code에서만 치환되므로 스크립트 경로는 `script-lookup.md`의 `PLUGIN_ROOT`로 찾는다. guard hook은 Codex 입력(`Bash`에 PowerShell 명령, 편집은 `apply_patch` 패치 본문)도 판정한다.

## JIRA_DEFAULT_PROJECT Scoping Rule

`JIRA_DEFAULT_PROJECT` 환경변수가 설정되어 있으면 **모든 JQL에 `project = <JIRA_DEFAULT_PROJECT>` 조건을 반드시 포함**. 스프린트/에픽 하위/관련 이슈 검색 등 예외 없음. init/report 등 JQL 쓰는 모든 스킬에 적용 (mcp-atlassian의 `JIRA_PROJECTS_FILTER`와 별개의 플러그인 자체 규칙).
