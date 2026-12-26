---
name: greenlight-verify
description: "Verifier session: judge each acceptance criterion with evidence in a fresh context, run the project's checks, write evidence/verification.md, and mark the PR ready for the owner's review request. Triggers: greenlight verify, verify task, review task; 검증, 코드 리뷰, 리뷰 해줘."
user-invocable: false
argument-hint: "<TASK-ID>"
allowed-tools:
  - Read
  - Write
  - Bash
  - Agent
---

# greenlight-verify: 수용 조건별 검증

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

## Overview

새 컨텍스트의 검증 세션(역할 `verifier`)이 수용 조건마다 충족 / 미충족 / 미확인을 근거와 함께 판정한다(SD-COM-VER-001·003). 미충족이 있으면 PR은 draft로 남고 리뷰를 요청하지 않는다(VER-002). 통과해도 draft는 사람이 푼다(ROL-005).

검증 세션 분기(Mode A 위임 / Mode B self / Delta)와 subagent prompt는 `Read skills/greenlight-verify/refs/verifier-mode.md`.

## Workflow

### Step 0: 진입 조건과 역할 표시

1. context `completedSteps`에 `impl`이 없으면 멈추고 `/greenlight impl <TASK-ID>`를 안내한다.
2. 역할 표시 (`CTX_UPDATE_PY`는 prompt에 경로가 없을 때만 `skills/_shared/script-lookup.md`로 찾는다):
   ```bash
   date +%s   # VERIFY_START — 출력값 기억 (review-log totalSec)
   python3 "$CTX_UPDATE_PY" <TASK-ID> - - "<worktree>/.greenlight-context.json" --patch '{"activeRole":"verifier"}'
   ```

### Step 1: 입력 준비 (main 세션)

- 등급: context `level`. base: context `stackedOn.branch` 또는 `baseBranch`.
- 수용 조건: L2·L3는 `work/<TASK-ID>/spec.md`. L1은 `cachedIssue`의 AC(없으면 PR 본문 "변경 내용"의 바뀌는 동작).
- test 커밋: context `testWrite.commit`(rebase 뒤라면 검증 세션이 커밋 메시지로 다시 찾는다), 생략 사유 `testWriteSkipped`. 껍데기 커밋: `testWrite.stubCommit`(없으면 "없음").
- 이슈 원문: `cachedIssue`의 summary·issuetype·description을 `<scratchpad>/<TASK-ID>.issue.md`에 그대로 쓴다(요약·편집하지 않는다). context `reopen`이 있으면 `reopen.cause`·`note`와, `pms-cli.py get <TASK-ID> --fields comment`에서 `reopen.since` 이후 코멘트 본문을 덧붙인다. 검증 세션이 이 파일로 "이슈 해결"을 판정한다.
- 약속 장부: context `ledger`의 항목마다 `id`·`source`·`criterion`(없으면 `text`) 한 줄. 구현 세션이 적은 `status`·`evidence`는 넘기지 않는다. 없으면 "없음".

### Step 1.5: 검사 실행 (스크립트 판정)

검사 통과 여부는 스크립트의 exit code로 정한다. 명령은 프로젝트 `AGENTS.md`가 정한다(표준 ai-kit의 "## 검사"). 세 번에 나눠 부른다 — 값싼 검사로 일찍 멈추고, 전체 검사는 띄워 둔 채 Step 2를 하고, Step 2가 끝나면 결과를 받는다. 출력(JSON 한 줄)은 파일로 받지 않고 그대로 읽는다.
```bash
python3 "<scripts>/verify-checks.py" "<worktree>" --quick; echo "exit=$?"                      # 1) 빠른 검사
python3 "<scripts>/verify-checks.py" "<worktree>" --require-clean --start; echo "exit=$?"   # 2) 전체 검사를 띄운다 (바로 돌아온다)
# … Step 2 …
python3 "<scripts>/verify-checks.py" "<worktree>" --wait; echo "exit=$?"                      # 3) 결과를 받는다. Bash timeout 600000 (스크립트가 540초에 스스로 끝낸다)
```
- 1)이 **exit 1**이면 2)와 Step 2를 하지 않는다. 아래 "exit 1 (`fail`) 코드 문제"로 처리한다. exit 0·2면 2)로.
- 2)의 `status`가 `started`면 Step 2로 간다. 그 밖(`dirty`, `none`, 같은 트리로 이미 통과한 `pass`)이면 그 출력이 검사 결과다 — 3)을 부르지 않고 아래대로 처리한다.
- Step 2가 끝나면 3)을 부르고 아래대로 처리한다. 3)이 **exit 1·3**이어도 Step 2의 판정은 버리지 않는다: 수용 조건별 판정과 Critical은 그대로 두고 `checksPassed false`, Critical에 "검사 실패: <요약>" 1건, `unmet`에 미충족 항목과 실패한 검사를 함께 넣는다(수정 agent가 한 번에 고친다). 실행 환경 문제면 아래 규칙대로 멈춘다.
- **재검증(`[verify-delta-mode]`)**: Step 2에서 미충족 수용 조건이나 Critical이 남았으면 3)을 부르지 않는다. `python3 "<scripts>/verify-checks.py" "<worktree>" --cancel`로 검사를 그만두고 `checksPassed null`, "실행한 검사"에 "재검증 항목이 남아 전체 검사를 끝내지 않음"을 적는다. 남은 것이 없을 때만 3)으로 간다.
- **exit 0** (`pass`): JSON의 `command`·`durationSec`을 검증 세션에 넘긴다. `cached: true`면 같은 작업 트리에서 이미 통과한 결과를 재사용한 것이다. `baseCommand`가 있으면 이 브랜치가 검사 명령을 바꾼 것이므로 "직접 확인할 것"에 "검사 명령 변경: <이전> → <지금>"을 넣는다.
- **exit 2** (`none`, 명령 없음): 검증 세션이 기존 방식으로 명령을 찾고, "직접 확인할 것"에 "AGENTS.md에 검사 명령 없음"을 넣는다. 완료 요약 맨 끝에 `⚠️ AGENTS.md에서 검사 명령을 찾지 못해 검증 세션이 명령을 추측해 실행했습니다. "## 프로젝트 정보"에 \`- 검사 명령: \`<명령>\`\` 한 줄을 추가하세요.`를 붙인다.
- **exit 3** (`timeout`): 검사가 540초 안에 끝나지 않아 스크립트가 프로세스를 끝낸 것이다. 실행 환경 문제와 같이 처리하되(검증 없음, 역할 표시만 지우고 멈춤), 안내는 "검사 명령(`command`)이 <durationSec>초 안에 끝나지 않았습니다. AGENTS.md `## 프로젝트 정보`에 verify용으로 범위를 줄인 `- 검사 명령: …`을 지정하세요(전체 검사는 CI에 둡니다)"로 한다. 같은 명령으로 다시 실행하라고 안내하지 않는다. auto wrapper면 result=failed, failureReason="검사 시간 초과: <command>".
- **exit 1, `status`가 `dirty`**: 커밋하지 않은 파일이 있다. PR에는 없는 코드라 검사를 돌리지 않았다. 파일을 지우거나 커밋하지 말고 아래 "코드 문제"로 처리한다. `unmet`에는 `outputTail`의 줄을 그대로 옮긴다.
- **exit 1** (`fail`): `outputTail`을 읽어 원인을 나눈다.
  - **실행 환경 문제**(Docker 미실행, JDK·런타임·bash 없음, 의존성 내려받기·네트워크 실패처럼 코드를 고쳐도 풀리지 않는 것. Bash 도구가 끊겨 `exit=` 줄이 없을 때도 여기에 넣는다): 검증이 일어나지 않았으므로 Step 3~5(review-log 포함)를 하지 않고 역할 표시만 지운 뒤(`--patch '{"activeRole":null}'`) 원인 한 줄과 명령을 알리고 멈춘다. "환경을 고친 뒤 `/greenlight verify <TASK-ID>`를 다시 실행하세요". auto wrapper면 result=failed, failureReason="검사 환경 문제: <원인>".
  - **코드 문제**: Step 2를 하지 않았으면(1)의 실패, `dirty`) 아래를 검증 결과로 삼아 Step 3부터 진행한다(결과: 검증 미통과). Step 2를 했으면 위 규칙대로 그 판정에 검사 실패를 더한다.
    - `verify-metrics`: acTotal=<AC 수>, acMet 0, acUnmet 0, acUnverified=<AC 수>, checksPassed false, criticalCount 1, warningCount 0, infoCount 0, issueResolved unverified. `verify-timings`: checksSec=`durationSec`, 나머지 null.
    - 수용 조건별 판정: 모두 "미확인 — 검사 실패로 판정하지 않음". 실행한 검사: 명령, exit code, 실패한 task·테스트 이름과 메시지(5줄 이내). 독립 검증 Critical 1건: "검사 실패: <요약>". 직접 확인할 것: "검사 실패 — 수용 조건 판정 전".
    - auto `unmet`: 실패한 task·테스트마다 한 줄씩 `검사 실패: <task·테스트 이름> — <메시지>` (수정 agent가 이것만 보고 고친다).
    - review-log findings: `[{"severity":"Critical","file":"<실패 위치 | 빈 값>","line":0,"category":"checks","message":"검사 실패: <요약>"}]`.
    - 서명 줄: `Checked by verify-checks.py (검사 실패로 LLM 검증 생략)`.

### Step 2: 검증 (Mode A / Mode B)

Step 1.5의 1)이 실패하지 않았고 2)가 `dirty`가 아닐 때 한다. `refs/verifier-mode.md`대로 분기한다. 결과(`verify-metrics` 블록 + 본문)가 검증의 단일 출처다 — main 세션이 판정을 고치거나 덧붙이지 않는다. subagent가 실패하면 재시도하거나 사용자에게 알린다(main 세션이 대신 검증하지 않는다).

### Step 3: 증거 저장

- **L2·L3**: 플러그인 `templates/sdlc/verification.md`를 Read해 `work/<TASK-ID>/evidence/verification.md`를 쓴다(표준 사본 표시·안내 주석은 지운다). "수용 조건별 판정" 표, "실행한 검사"(명령과 결과 요약), "독립 검증"(양식대로 목록 한 줄씩: `- [Critical|Warning] <파일:라인> — <요약>. 처리: <작업 담당자 판단 대기 | 수정함 | 후속 이슈>`)에 결과를 옮긴다. 검증 결과에 "약속 판정"이 있으면 "수용 조건별 판정" 표 바로 아래에 같은 형식의 표로 옮긴다. `verify-metrics`·`verify-timings` 블록은 파일 맨 위에 그대로 두고, 제목 바로 아래에 "결과", "이슈 해결", "직접 확인할 것"을 둔다. 화면 캡처 등은 같은 `evidence/`에 둔다.
  ```bash
  # 재검증(fix 루프, base 충돌 해결 뒤)이면 기존 verification.md를 새 결과로 덮어쓰고 새 커밋으로 남긴다
  git add work/<TASK-ID>/evidence/
  git commit -m "docs(<TASK-ID>): verification"
  git push
  ```
- **L1**: 파일을 만들지 않는다. 결과는 PR 본문 "검증"과 context `verifyResult`에 남긴다.

### Step 4: review-log 기록 (생략 금지, 실패만 비차단)

```bash
date +%s   # VERIFY_END
set +e
SUBAGENT_RESULT_JSON='{"result":"<검증 통과|검증 미통과 — 머리말의 이슈 해결 미확인 표시는 붙이지 않는다>","issueResolved":"<resolved|unresolved|unverified|n/a>","reopenCause":<context reopen.cause 문자열 | null>,"findings":[{"severity","file","line","category","message"}...],"timings":{"acSec":..,"checksSec":..,"qualitySec":..,"totalSec":<END-START>}}' \
  bash "<scripts>/append-review-log-wrapper.sh" "<TASK-ID>"
set -e
```
실패해도 계속한다. Delta 재검증이면 JSON에 `"deltaReview":true`.

### Step 5: PR·Jira 반영

1. `Read skills/_shared/pr-body.md` 후 PR 본문 "검증"을 갱신한다(L1은 검사 명령과 결과, L2·L3는 verification.md 링크와 AC 판정 요약). 다른 절에 "해당 단계 전"이 남아 있으면 같이 채운다.
2. Jira:
   ```bash
   python3 "<scripts>/pms-cli.py" attach <TASK-ID> work/<TASK-ID>/evidence/verification.md --artifact   # L2·L3
   python3 "<scripts>/pms-cli.py" comment <TASK-ID> @<scratchpad md>
   ```
   ```markdown
   ## Verification
   - 결과: 검증 통과 | 검증 통과 — 이슈 해결 미확인 | 검증 미통과
   - 이슈 해결: 해결 | 미해결 | 미확인 | 해당 없음 — <근거 한 줄>
   - 직접 확인할 것: <머지 판단에 영향이 큰 1~3건 | 없음>
   - 수용 조건: 충족 <n> / 미충족 <n> / 미확인 <n>
   - 검사: <명령> <통과 | 실패 n건>
   - 주요 findings: <Critical/Warning 1건 요약 | 없음>
   - PR: <URL> (draft)

   ---
   Verified by greenlight-reviewer <subagent | self-mode> (harness: <실행 중인 harness>, model: <정식 모델 ID>)
   ```
   끝의 서명 줄은 review-log 분석이 검증 주체를 식별하는 데 쓴다. Mode A는 `subagent`, Mode B(`[verify-self-mode]`)는 `self-mode`. Step 1.5에서 검사 실패로 끝났으면 그 단계의 서명 줄을 쓴다.

### Step 6: context와 완료 요약

검증 통과일 때만 `verify`를 기록한다. 어느 쪽이든 역할 표시는 지운다. "약속 판정"이 있으면 같은 호출에 `--ledger '[{"id":"D-01","status":"<followed|failed|unverified>","evidence":"<근거>","stage":"verify"}, …]'`를 붙인다. 사람이 정한 `decided`와 확인 대기인 `changed`는 바꾸지 않는다.

```bash
python3 "$CTX_UPDATE_PY" <TASK-ID> verify "-" \
    "<worktree>/.greenlight-context.json" "<repoRoot>/.greenlight-context.json" \
    --patch '{"activeRole":null,"verifyResult":{"result":"검증 통과","acMet":<n>,"acTotal":<n>,"acUnverified":<n>,"acUnmet":<n>,"criticalCount":<n>,"issueResolved":"<resolved|unresolved|unverified|n/a>","warnings":["<파일:라인> — <요약과 근거 한 줄>", …]}}'
# 미통과: step 자리에 "-"를 주고 같은 patch(result만 "검증 미통과")
```
`warnings`에는 Warning finding을 빠짐없이 넣는다(없으면 `[]`). auto는 이 목록으로 고칠지 사람에게 묻는다.
통과 기록은 스크립트가 수치, 커밋하지 않은 파일, push, 검사 통과 기록을 확인하고 어긋나면 거부한다(exit 2). push나 `warnings`가 빠진 것이면 채워서 다시 기록한다. 그 밖의 이유면 통과로 보고하지 않고 그 이유를 결과에 적는다(auto면 `unmet`).

**검증 통과:**
```
---
✅ **리뷰 요청 준비됨** — <TASK-ID>          ← 이슈 해결 미확인이면 "⚠️ **리뷰 요청 준비됨 — 이슈 해결 미확인**"

- 이슈 해결: <해결 | 해당 없음 | 미확인 — 이슈 재현 절차는 사람이 밟아 확인해야 합니다>
- 직접 확인할 것: <머지 판단에 영향이 큰 1~3건 | 없음>
- 수용 조건: <n>/<n> 충족 (미확인 <n> — 사유는 verification.md)
- 검사: <명령> 통과
- PR: <URL> (draft)

diff와 검증 결과를 직접 확인한 뒤 draft를 풀어 리뷰를 요청하세요: `gh pr ready <번호>`
머지는 코드 오너가 합니다. 머지된 뒤 `/greenlight done <TASK-ID>`(또는 `loop sync`)가 Jira를 완료로 옮깁니다.
더 고칠 것이 있으면 이 세션에서 고치지 말고 `/greenlight impl <TASK-ID>` → `/greenlight verify <TASK-ID>`로 다시 검증하세요 (auto로 왔으면 Jira 코멘트나 PR에 `FIX <고칠 것>`을 남기고 다시 실행하면 됩니다).

**Progress**: init → start → approach(L2·L3) → test-write → impl → **verify ✓** → pr → done
---
```

**검증 미통과:**
```
---
⚠️ **검증 미통과** — <TASK-ID>

- 미충족: AC-02 <요약> …
- Critical: <요약>
- 미충족 조건이 있어 PR을 draft로 둡니다

**Next**: `/greenlight impl <TASK-ID>`로 고친 뒤 `/greenlight verify <TASK-ID>`. 테스트가 틀렸다는 판단이면 사유를 남기고 `/greenlight test-write <TASK-ID>`.
---
```
