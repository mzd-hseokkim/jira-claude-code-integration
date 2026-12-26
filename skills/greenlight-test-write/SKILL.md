---
name: greenlight-test-write
description: "Test-writer session: confirm plan approval (L2/L3), write tests per acceptance criterion, check they fail for the right reason, and commit them before implementation. Triggers: greenlight test-write, write tests first; 테스트 먼저, 실패 테스트 작성."
user-invocable: false
argument-hint: "<TASK-ID>"
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
---

# greenlight-test-write: 실패 테스트 먼저 커밋

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

## Overview

테스트 작성 세션(역할 `test-writer`)이 수용 조건마다 테스트를 쓰고, 구현 전 코드에서 **올바른 이유로 실패**하는지 확인한 뒤 테스트만 따로 커밋한다(TA-COM-AGT-001·002). 테스트가 참조할 운영 코드 심볼이 없으면 인터페이스 껍데기를 먼저 따로 커밋해 빌드가 깨지지 않게 한다. 구현 세션은 이 테스트를 고칠 수 없다(`guard-test-files.js`).

**비목표**: 운영 코드 구현(껍데기 외), 전체 스위트 실행(verify), 승인 판단.

## Workflow

### Step 0: 진입 조건과 역할 표시

1. context `level`이 없으면 멈추고 `/greenlight start <TASK-ID>`를 안내한다.
2. **L2·L3 — 승인 확인** (스크립트 판정만 믿는다):
   ```bash
   python3 "<scripts>/sdlc-gate.py" check <TASK-ID> plan
   ```
   - exit 1: 멈춘다. 출력의 `rejected`(사유)·`allowed`(승인자)·`openQuestions`(답 없는 질문)·`howto`를 그대로 보여 준다. 운영 코드도 테스트도 쓰지 않는다(SD-COM-GAT-004).
   - exit 2: 오류 메시지를 보여 주고 멈춘다. 통과로 처리하지 않는다.
   - exit 0: 출력의 `approver`·`sha`·`url`을 context `planApproval`로 기록하고(Step 5 patch), Jira에 1회 남긴다:
     ```markdown
     ## Plan Approved
     - 승인자: @<approver> / 대상 커밋: <sha> / 기록: <url>
     ```
     출력 `mode`가 `self`(승인자가 작업을 실행하는 본인)면 승인자 줄을 `- 승인: 본인 @<approver> / 대상 커밋: <sha>`로 쓴다. `warnings`가 있으면 코멘트에 함께 적는다. PR 본문의 "산출물 승인 기록"도 갱신한다(`skills/_shared/pr-body.md`).
   - context에 `planApproval`이 이미 있으면 재실행이므로 다시 확인하지 않는다.
3. 역할 표시 (`CTX_UPDATE_PY`는 prompt에 경로가 없을 때만 `skills/_shared/script-lookup.md`로 찾는다):
   ```bash
   python3 "$CTX_UPDATE_PY" <TASK-ID> - - "<worktree>/.greenlight-context.json" --patch '{"activeRole":"test-writer"}'
   ```

4. **테스트 이견으로 다시 온 경우**: 실행 지시에 이견이 적혀 있거나 context `pendingTestDispute.items`가 있으면 거기 적힌 테스트만 고치거나 지워 커밋한다(커밋이 없으면 `test-write`가 기록되지 않는다). 나머지 테스트와 구현 코드는 건드리지 않고, 커밋하지 않은 운영 코드가 있어도 되돌리거나 커밋하지 않는다.
   - 근거는 `testExpectationChanges`의 `reason`에 질문 id와 답(Jira 답이면 URL)을 함께 적는다.
   - 구현이 이미 있어 고친 테스트가 통과하면 Step 3에서 `--guards-only`를 붙인다.
   - Step 5의 `testWrite.tests`에는 기존 목록을 모두 남긴다.

5. **중단된 실행 이어 가기**: context에 `testWrite`가 없는데 `git log --format=%h --grep='^test(<TASK-ID>)' origin/<base>..HEAD`에 커밋이 있으면 테스트를 새로 쓰지 않는다. 커밋이 수용 조건을 모두 다루는지만 보고, 빠진 것이 있으면 더 쓴다. 그다음 Step 3의 판정과 Step 5의 기록을 한다(L2·L3는 push도).

### Step 1: 테스트 대상 정리

- **L2·L3**: `work/<TASK-ID>/spec.md`의 수용 조건과 `plan.md`의 "검증 방법" 표. 표에 테스트 이름·위치가 있으면 따른다.
- **L1**: 이슈 description·AC와 사용자 지시. 바뀌는 동작을 한 문장으로 적어 둔다.
- **L1 생략 조건**: 동작이 바뀌지 않는 변경(오타, 로그 문구, 주석, 이름 바꾸기)이면 테스트를 쓰지 않는다. 사유 1줄을 context `testWriteSkipped`로 남기고 Step 5로 간다. 사유는 impl이 PR 본문 "검증"에 옮긴다.
- 기존 테스트를 Glob/Grep으로 확인한다(이슈 키, 기능 키워드, `*.test.*`·`*.spec.*`·`tests/`·`__tests__/`). 이미 있는 테스트는 보존하고 빠진 AC만 쓴다.
- 테스트 도구가 프로젝트에 없으면 멈추고 알린다. 도구 도입은 이 작업의 범위가 아니다 — 사용자가 정한다.

### Step 2: 테스트 쓰기

- 프로젝트의 테스트 표준을 따른다(`skills/_shared/conventions.md` "프로젝트 표준" — 테스트 파일이 들어갈 폴더의 `AGENTS.md`가 가리키는 테스트 지침 포함). 표준이 없으면 같은 폴더의 기존 테스트에서 프레임워크·위치·이름 규칙을 따른다. 테스트 이름이나 설명에 AC 번호를 넣는다(예: `AC-02 PAID 주문은 관리자만 취소한다`).
- AC가 다른 기능과 같은 조건·결과를 요구하면(예: 「목록과 같은 조건」) 조건을 골라 쓰지 않는다. 그 조건 타입의 필드를 코드에서 뽑아 필드마다 테스트를 쓰고, 뺀 필드는 이유를 Step 5 코멘트의 AC별 줄에 적는다.
- 버그 수정은 두 종류를 쓴다: 지금 코드에서 실패하는 재현 테스트(기대 동작), 지금도 통과해야 하는 회귀 방지 테스트("바뀌면 안 되는 동작"). `AC-01 [재현]` 테스트의 입력은 이슈 재현 절차의 값과 기본 설정을 그대로 쓴다.
- 저장소 밖의 성질(외부 사이트 화면, 실제 데이터)을 대역으로 꾸민 테스트에는 그 가정을 주석으로 적는다 — `가정: <내용> (관찰: spec 참조 절 | 미확인)`. 검증 세션은 이런 테스트를 이슈 해결의 증거로 치지 않는다.
- E2E가 계획에 있으면 Playwright 등 프로젝트 도구로 쓴다.
- **운영 코드는 구현하지 않는다.** 테스트가 참조하는 함수·클래스·모듈이 아직 없으면 **인터페이스 껍데기**만 만든다 — 테스트가 컴파일·import되고 실패가 단언에서 나게 하기 위해서다.
  - 시그니처는 L2·L3면 plan(바뀌는 파일·인터페이스)을 따르고, L1이면 테스트가 쓰는 만큼만 만든다.
  - 본문은 미구현 예외를 던지는 한 줄뿐이다. 예외 이름이나 메시지에 `not implemented`가 들어가야 Step 3 판정이 알아본다(`throw new Error('not implemented')`, `raise NotImplementedError`, `throw new UnsupportedOperationException("not implemented")` 등). 로직, 상수, 기본값 반환(`return null`, `return 0`, 빈 목록)은 넣지 않는다 — 테스트를 우연히 통과시킬 수 있다.
  - 새 파일·새 심볼만 추가한다. 기존 코드와 기존 시그니처는 바꾸지 않는다. 기존 시그니처를 바꿔야 하면 껍데기로 만들지 않고 보고에 적는다(impl 몫).
  - 껍데기 파일 목록을 기록해 둔다(Step 5 `testWrite.stubs`).
- 기존 테스트의 기대값을 바꿔야 하면 값마다 근거를 남긴다 — context `testExpectationChanges: [{test, before, after, reason}]`(TA-COM-AGT-003). 근거가 spec·정책에 없으면 바꾸지 말고 멈춰서 묻는다.

### Step 3: 실패 확인

새로 쓰거나 고친 테스트만 골라 JUnit XML 보고서를 내게 실행한다(전체 스위트는 verify가 돈다. 예: vitest `--reporter=junit --outputFile=<파일>`, pytest `--junitxml=<파일>`, Gradle·Maven은 기본으로 남는 test-results XML). 실패 원인은 스크립트가 판정한다:
```bash
python3 "<scripts>/test-failure-check.py" <보고서…> --tests <테스트 파일…>
```
exit 1이면 `bad`의 실패를 아래 표대로 고치고 다시 돌린다. exit 2면 보고서를 다시 만든다. exit 3이면 실패한 테스트가 없는 것이다. 새 동작의 테스트가 실행됐는지 확인하고, 이번에 쓴 것이 회귀 방지 테스트뿐이면 `--guards-only`를 붙인다. exit 0이어야 테스트를 커밋할 수 있다 — `guard-task-commands.js`가 커밋 때 파일 내용을 판정 기록과 대조한다. 프로젝트 고유의 단언 표지는 `AGENTS.md` "## 프로젝트 정보"의 `- 단언 실패 표지:` 줄이 정한다.

| 결과 | 판단 |
|---|---|
| 단언(assertion)이 기대값과 달라 실패 | 올바른 실패 |
| 껍데기의 미구현 예외로 실패 | 올바른 실패 |
| 아직 없는 심볼 때문에 컴파일·import 실패 | 껍데기가 빠졌다. 껍데기를 추가한다(오타·잘못된 import 경로면 테스트를 고친다) |
| 문법 오류, 픽스처·환경 문제 | 테스트를 고친다 |
| 재현 테스트가 지금 통과 | 테스트가 틀렸거나 이미 구현됨. 원인을 확인하고, 이미 충족이면 그 AC를 보고에 적는다 |
| 회귀 방지 테스트가 실패 | 테스트를 고친다(지금 동작을 지키는 테스트여야 한다) |

결과를 AC별로 정리한다: `AC-01 실패(올바른 이유) / AC-03 회귀 방지 통과 / …`.

context `ledger`에 테스트 작성과 관련된 `open` 항목(테스트 위치·범위 지시 등)이 있으면 대조해 상태를 기록한다(`skills/_shared/ledger.md` "대조"). plan의 "검증 방법"과 다르게 써야 하면 바꾸기다.

### Step 3.5: Lint·타입체크 (커밋 전 필수)

구현 세션은 테스트 파일을 고칠 수 없으므로, 여기서 오류를 남기면 impl·verify가 막힌다. 테스트 쓰기와 실패 확인이 끝난 뒤 커밋 전에 한 번 돌린다.

1. 명령은 `skills/_shared/conventions.md` "Lint"로 정하고 lint와 format을 새로 쓰거나 고친 테스트 파일과 껍데기 파일에만 실행한다. 프로젝트가 타입체크·컴파일을 선언했으면 그것도 1회 돌린다 — 껍데기가 있으므로 통과해야 한다.
2. 오류와 경고는 테스트 파일·껍데기에서 고친다. 억제 주석은 프로젝트 규칙이 허용할 때만 그 규칙대로 쓴다.
3. 고쳤으면 1회 다시 돌리고, Step 3의 테스트와 판정 스크립트도 1회 다시 돌려 판정이 그대로인지 확인한다(테스트 파일이 바뀌면 이전 판정 기록으로는 커밋할 수 없다).
4. 출력 전체로 판정한다(잘라 보지 않는다). 오류·경고가 남으면 커밋하지 말고 멈춰서 보고한다.

### Step 4: 커밋과 push

껍데기가 있으면 먼저 따로 커밋하고, 그다음 테스트 파일만 커밋한다. 파일은 명시적으로 add한다.

```bash
git add <껍데기 파일...>
git commit -m "chore(<TASK-ID>): 인터페이스 껍데기"
git add <테스트 파일...>
git commit -m "test(<TASK-ID>): AC-01…AC-0n 테스트 (실패 <n>, 회귀 방지 <m>)"
```

pre-commit 훅이 커밋을 막으면 출력 전체를 읽는다:
- 원인이 이번에 쓴 테스트·껍데기 파일의 lint·format·타입 오류면 고치고, Step 3 테스트와 판정 스크립트를 1회 다시 돌린 뒤 커밋을 1회 다시 시도한다.
- 그 밖의 원인이거나 재시도도 막히면 `AGENTS.md`가 정한 방법을 따르고, 없으면 `--no-verify` 없이 멈춰서 훅 출력의 요점을 보고한다.

L2·L3는 PR이 이미 있으므로 `git push`한다. L1은 push하지 않는다(impl 끝에서 push하고 PR을 연다).

### Step 5: Jira와 context

Jira 코멘트(생략이면 사유만):
```markdown
## Tests Written
- 커밋: <SHA> (test), <SHA> (껍데기 <n>개 파일 — 없으면 "껍데기 없음")
- AC별: AC-01 실패(올바른 이유), AC-02 실패, AC-03 회귀 방지 통과
- 기대값 변경: 없음 | <n>건 (PR 본문에 근거)
- Lint·타입체크: <도구> 통과 | 선언된 도구 없음
```

```bash
python3 "$CTX_UPDATE_PY" <TASK-ID> test-write "-" \
    "<worktree>/.greenlight-context.json" "<repoRoot>/.greenlight-context.json" \
    --patch '{"activeRole":null,"planApproval":{"approver":"<login>","sha":"<sha>","url":"<url>"},"testWrite":{"commit":"<SHA>","tests":["<파일>"],"stubCommit":"<SHA>","stubs":["<파일>"],"failing":<n>,"guards":<m>,"lint":{"tool":"<도구명|none>","errors":0}}}'
```
`failing`은 올바른 이유로 실패한 테스트 수, `guards`는 지금도 통과해야 하는 회귀 방지 테스트 수. `stubCommit`·`stubs`는 껍데기를 만들었을 때만 넣는다. `planApproval`은 이번에 확인했을 때만(L1·재실행은 키를 빼고), `testWriteSkipped`·`testExpectationChanges`는 해당할 때만 넣는다.

```
---
✅ **Tests Written** — <TASK-ID>

- 테스트 커밋: <SHA> — 실패 <n>건(올바른 이유), 회귀 방지 <n>건
- 껍데기: <n>개 파일 <SHA> | 없음
- Lint·타입체크: <도구> 통과 | 선언된 도구 없음
- (L2·L3) 승인: @<approver> <sha>

**Progress**: init → start → approach(L2·L3) → **test-write ✓** → impl → verify → pr → done

**Next**: `/greenlight impl <TASK-ID>` — 새 세션에서 구현합니다(구현 세션은 테스트를 고칠 수 없습니다)
---
```
