# Greenlight

[![Version](https://img.shields.io/badge/version-1.0.0-blue)](.claude-plugin/plugin.json)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Claude Code](https://img.shields.io/badge/Claude_Code-plugin-8A2BE2)](#)
[![PMS](https://img.shields.io/badge/PMS-Jira_%7C_Easy_Redmine-orange)](scripts/pms-cli.py)

**에이전트가 이슈를 끝까지 진행하고, 사람이 초록불을 켜야 다음으로 넘어갑니다.**

이슈 하나를 **등급 판정 → 명세·계획 → 승인 → 테스트 먼저 → 구현 → 검증 → PR**까지 Claude Code가 처리하고, 그 과정을 전부 이슈에 기록하는 플러그인입니다. Jira와 Easy Redmine(experimental)을 지원합니다. Codex CLI에도 같은 플러그인을 설치해 단계별로 쓸 수 있습니다(v0.71.0). 흐름은 전사 표준 [AI-native SDLC 프로세스](https://github.com/mzd-hseokkim/mzd-software-development-standard/tree/main/00-ai-native-sdlc-process)(v0.9.0b)를 따릅니다. 에이전트는 사람이 승인해야 하는 지점에서 멈추고, 이슈 여러 건을 돌리면 사람은 마지막에 **할 일 리포트**만 보고 결정합니다.

> **English TL;DR** — Greenlight is a Claude Code plugin that drives an issue (Jira or Easy Redmine) through the company AI-native SDLC: level (L1/L2/L3) → spec/plan in `work/<KEY>/` → human approval on the PR (`APPROVE plan <sha>`, checked by script; when the approver is the person running the task, answering the agent's questions replaces it) → failing tests first → implementation in a separate session that cannot edit tests → per-acceptance-criterion verification in a fresh session → draft PR ready for the owner to request review. No local merges; merging is the code owner's. Queue issues with `/greenlight init`, run `/greenlight loop` in passes around human gates. The same plugin also installs into Codex CLI (step commands, plus auto via `scripts/auto-codex.js`; loop and the dashboard are Claude Code only). The rest of this document is in Korean.

> **`jira-integration`을 쓰던 분**: v1.0.0에서 이름이 바뀌었습니다. 명령은 `/jira`, `/jira-task` 대신 `/greenlight`를 씁니다. `.jira-context.json`, `jira-cli.py` 등 파일과 스크립트의 옛 이름은 계속 동작하고 진행 중인 작업도 이어집니다. 플러그인도 [옛 이름 그대로 업데이트](#옛-이름)하면 됩니다.

> **기존 사용자(v0.69 이하)**: 단계 이름과 흐름이 바뀌었습니다. [v0.69 이하에서 올라올 때](#v069-이하에서-올라올-때)를 먼저 보세요.

---

## 목차

1. [5분 퀵스타트](#1-5분-퀵스타트)
2. [동작 원리 — 사람 게이트와 두 개의 루프](#2-동작-원리--사람-게이트와-두-개의-루프)
3. [이슈 연계 모델](#3-이슈-연계-모델)
4. [운영 규칙 — 꼭 알아야 할 것](#4-운영-규칙--꼭-알아야-할-것)
5. [명령어 레퍼런스](#5-명령어-레퍼런스)
6. [설정 레퍼런스](#6-설정-레퍼런스)
7. [파일과 산출물](#7-파일과-산출물)
8. [대시보드](#8-대시보드)
9. [트러블슈팅](#9-트러블슈팅)
10. [설계 문서와 개발](#10-설계-문서와-개발)

---

## 1. 5분 퀵스타트

### 준비물

| 항목 | 용도 |
|---|---|
| Claude Code 또는 Codex CLI | 플러그인 실행 환경 (Codex는 [Codex에서 쓰기](#codex에서-쓰기) 참고) |
| Python 3.10+ (`python3` 명령) | `pms-cli.py`(Jira·Easy Redmine REST, 표준 라이브러리만)와 공용 스크립트 실행. 스킬이 `python3`로 부르므로 `python3 --version`이 되는지 확인합니다. Windows에서 `python`이나 `py`만 되면 `python3`도 실행되게 PATH를 맞춥니다 |
| Git + GitHub 원격 저장소 | 브랜치·worktree·PR. 에이전트 코드는 PR로만 들어갑니다 |
| `gh` CLI (로그인) | draft PR 생성, 승인 확인, PR 상태 조회 |
| Jira Cloud 계정 + [API 토큰](https://id.atlassian.com/manage-profile/security/api-tokens), 또는 Easy Redmine 본인 계정의 API 접근키 | 이슈 조회·코멘트·상태 변경. 레포마다 둘 중 하나를 연결합니다 |

프로젝트 `AGENTS.md`에 표준의 "## 승인자" 표(`| 역할 | 담당 |`, 담당 칸에 `@GitHub계정`)가 있으면 승인 확인이 그 계정을 기준으로 합니다. 없으면 PR 작성자·CODEOWNERS 계정을 인정하고 경고를 남깁니다.

### 설치

```bash
claude plugin marketplace add mzd-hseokkim/greenlight
claude plugin install greenlight@greenlight
```

Codex에서 쓰려면 [Codex에서 쓰기](#codex에서-쓰기)를 보세요.

### 이슈 트래커 연결

프로젝트 루트에서 Claude Code를 열고:

```
/greenlight setup
```

마법사에서 Jira와 Easy Redmine 중 하나를 고릅니다.

- **Jira**: URL·이메일·API 토큰을 묻고 연결을 검증합니다. 이전에 MCP 서버(`mcp-atlassian`)로 쓰던 환경이면 기존 설정에서 자동으로 옮겨옵니다.
- **Easy Redmine(experimental)**: 주소를 묻고, API 키는 별도 터미널에서 직접 등록하도록 안내합니다. 이어서 기본 프로젝트와 유형·우선순위·상태 이름의 대응을 정합니다. 제한 사항은 [설정](#easy-redmine-experimental)에 있습니다.

접속 정보는 **이 워크스페이스의 `.greenlight-context.json`**에, API 키는 `.greenlight-credentials.json`에 저장되며 둘 다 git에서 자동으로 제외됩니다. 다른 워크스페이스와 공유되지 않습니다.

### 첫 실행 — 이슈 큐 돌리기

```
/greenlight init MAE-100        # 부모 이슈의 하위작업들을 큐로 잡고 worktree 생성
/greenlight loop                # 등급 확정 → PR 상태 반영 → L2·L3 명세·계획 → 구현·검증
```

`loop`가 끝나면 사람이 할 일이 네 칸으로 나옵니다:

```
🔁 Loop 완료 — prep → sync → plan → build
1. 등급 확정 대기
   MAE-104  결제 수단 추가 — /greenlight start MAE-104 또는 loop prep
2. plan 승인 대기
   MAE-102  https://github.com/…/pull/31 — 승인자 @lead: PR에 `APPROVE plan <SHA>`
3. draft 해제 대기 (리뷰 요청 준비됨)
   MAE-101  https://github.com/…/pull/30 — AC 4/4 충족. 확인 후 `gh pr ready 30`
4. 격리
   MAE-103  [gate-exhausted] AC-02 미충족 — 권장: verification.md 확인 후 수정
```

승인자가 PR에 승인 코멘트를 남기고 다시 `loop`를 돌리면 그 태스크가 구현으로 넘어갑니다. 리뷰 요청(draft 해제)과 머지는 사람이 하고, 머지된 PR은 다음 `loop`(sync)가 이슈를 완료로 옮깁니다.

하루 흐름, 질문에 답하는 기준, 멈췄을 때 할 일은 [자동 실행 가이드](docs/guides/auto-run-guide.html)에 한 장으로 정리했습니다.

이슈 하나만 처리하려면 그 이슈의 worktree에서 `/greenlight auto <KEY>`를 쓰고, 단계를 직접 밟고 싶으면 `start → approach → test-write → impl → verify`를 개별 명령으로 실행합니다.

---

## 2. 동작 원리 — 사람 게이트와 두 개의 루프

### 등급별 흐름

```
L1: start(등급 확정) → test-write* → impl → verify → [사람] draft 해제 → [코드 오너] 머지 → done
L2: start → approach(spec+plan) → [사람] 질문에 답하기(승인자가 다른 사람이면 plan 승인) → test-write → impl → verify → [사람] draft 해제 → [코드 오너] 머지 → done
L3: start → approach(intent) → [제품 책임자] → approach(spec) → [제품 책임자] → approach(plan) → [작업 담당자] → L2와 같음
* 동작이 바뀌지 않는 L1(오타·로그 한 줄)은 사유를 남기고 test-write 생략
```

| 단계 | 하는 일 | 세션 역할 |
|---|---|---|
| start | worktree, 담당자 지정, **등급 판정 → 사람 확정** (라벨 `sdlc-L1/L2/L3`). 재오픈된 이슈면 재오픈 모드 | — |
| approach | `work/<KEY>/`에 intent·spec·plan 작성 → 커밋 전 lint → 답이 필요한 질문은 선택지로 묻기(최대 3건) → draft PR → 승인 요청 → **정지** | — |
| test-write | plan 승인을 스크립트로 확인 → 수용 조건(AC)마다 테스트 → 올바른 이유로 실패하는지 확인 → 테스트만 커밋 | `test-writer` |
| impl | 테스트를 통과시키는 구현, 계획과 달라진 점 기록, 지속 지식을 공통 문서로 옮기기 | `implementer` (테스트 수정 불가) |
| verify | 빠른 검사(포맷 등)를 먼저 스크립트로 실행(실패하면 LLM 검증 생략)하고, `AGENTS.md` 검사 명령을 띄워 둔 채 새 컨텍스트에서 AC마다 충족/미충족/미확인 판정하고, 이슈 원문으로 **이슈 해결**을 따로 판정, `evidence/verification.md` | `verifier` (코드 수정 불가) |
| pr | PR 본문 재생성. 사람이 draft를 풀면 이슈를 "검토 중"으로 | — |
| done | GitHub에서 머지를 확인한 뒤에만 이슈를 "완료"로 | — |

### 단계 루프 (`auto`)

한 태스크를 **다음 사람 게이트까지** 진행합니다. L2·L3는 승인자가 다른 사람이고 승인 전이면 approach 뒤에서, 본인이 승인자거나 승인 뒤면 verify 통과("리뷰 요청 준비됨")에서 멈춥니다. 각 단계는 **새 sub-agent**로 실행되어 test-write·impl·verify가 서로 다른 컨텍스트에서 돕니다 (start: haiku / approach: opus / test-write: opus / impl: sonnet / verify: opus — L1은 test-write·verify도 sonnet).

- **검증 판정**: 검증 세션은 "증거를 열어보기 전엔 전부 미충족"(Default-FAIL)으로 판정합니다. AC별 판정 수와 Critical 건수가 구조화된 값으로 나오고, 게이트는 이 값을 코드로 판정합니다. 통과 = 미충족 0, 검사 통과, Critical 0, 이슈 해결이 "미해결" 아님.
- **이슈 해결 판정**: 수용 조건을 모두 충족해도 이슈가 고쳐졌다는 뜻은 아닙니다. 검증 세션이 이슈의 재현 절차·기대 동작과 대조해 해결/미해결/미확인/해당 없음을 따로 냅니다. 재현을 실제로 밟은 증거(e2e·실행 로그·캡처)가 있어야 "해결"이고, 외부 성질을 대역으로 꾸민 테스트는 증거가 아닙니다. "미확인"이면 결과가 "검증 통과 — 이슈 해결 미확인"으로 나오고, 완료 요약 첫 줄에 "이슈 재현은 사람이 확인해야 합니다"가 나옵니다.
- **fix 루프**: 미통과면 구현 역할의 수정 agent가 lint·typecheck·이 작업의 테스트만 도는 싼 센서 루프(최대 5회)로 수렴시킨 뒤 delta 재검증을 1회 돌립니다. 바깥 루프 상한은 2회. 미충족이 많아도 수정을 건너뛰지 않습니다. 수정 agent도 테스트는 못 고칩니다 — 검증이 빠졌다고 본 테스트는 테스트 작성 세션이 먼저 더하고, 수정 중에 테스트가 틀렸다는 보고가 나오면 구현 단계처럼 테스트 작성 세션이 먼저 판정합니다.
- **검증 미통과로 끝날 때**: 두 번 고쳐도 통과하지 못하거나, 수정이 lint·typecheck·테스트를 통과시키지 못하거나, 이슈가 "미해결"이면 말없이 끝내지 않고 남은 항목을 질문으로 올립니다. "한 번 더 고친다"고 답하면 남은 항목부터 다시 고치고(답에 덧붙인 글도 고칠 것에 들어갑니다), "직접 본다"고 답하면 자동 실행을 끝냅니다. 직접 고쳐 커밋한 뒤 다시 실행하면 처음부터 검증합니다.
- **경고가 남았을 때**: 검증을 통과했어도 경고(Warning)가 하나라도 있으면 목록과 함께 고칠지 묻고 답을 기다립니다. "고친다"고 답하면 경고를 고치고 재검증합니다. 일부만 고치려면 `ANSWER Q-05 1 메모: W2만`처럼 메모에 적습니다. "그대로 둔다"고 답하면 리뷰 요청 준비로 끝나고 같은 경고를 다시 묻지 않습니다. 재검증에서 새 경고가 나오면 다시 묻습니다.
- **답변 대기**: 어느 단계든 사람이 정해야 할 것을 만나면 실패로 끝내지 않고 질문을 남긴 뒤 멈춥니다. 대화 세션이면 그 자리에서 묻고 이어 가고, 답이 기록된 뒤 다시 실행하면 멈춘 단계부터 이어 갑니다. 답 없는 질문이 남아 있으면 sub-agent를 띄우기 전에 멈춥니다(Ready 확인). 계획을 바꾸자는 요청도 질문으로 올라옵니다. 구현 중에 테스트가 틀렸다는 보고가 나오면 사람에게 묻지 않고 테스트 작성 세션이 명세를 기준으로 정합니다. 틀렸으면 고쳐 커밋하고, 맞으면 이유를 붙여 구현으로 돌려보냅니다. 그 뒤에도 같은 보고가 올라올 때만 양쪽 의견과 함께 질문이 됩니다. "테스트를 고친다"고 답하면 다음 실행이 그 내용을 넘겨받아 test-write부터 다시 돌고, 테스트를 고친 커밋이 없으면 넘어가지 않습니다.
- **수정 요청**: 결과를 보고 고칠 것이 있으면 이슈 코멘트에 `FIX <고칠 것>`을 남깁니다. PR의 코드 줄이나 코멘트에 남겨도 됩니다. 다음 `loop`나 `auto`가 읽어 수정하고 재검증한 뒤 커밋 번호를 답글로 남깁니다. 이슈에서 받은 요청은 이슈에 답하고 PR에도 받은 요청과 결과를 기록합니다. 이슈에서는 작업 담당자와 승인자 표에 Jira·Easy Redmine 계정이 적힌 사람, PR에서는 작업 담당자, 승인자 표, CODEOWNERS에 적힌 개인 계정의 요청만 반영합니다(팀 계정 `@org/team`은 구성원을 확인하지 못해 제외). 처리한 코멘트는 다시 읽지 않으므로 더 고칠 것은 새 코멘트에 적습니다. 수용 조건과 어긋나는 요청은 바로 고치지 않고 질문으로 돌아옵니다. 실행한 세션에서 말해도 됩니다.
- **중복 실행 방지**: 같은 worktree에서 auto가 이미 돌고 있으면 새 실행은 바로 끝납니다. 중단된 실행의 잠금은 다음 실행이 회수합니다.
- **일시적 오류**: 이슈 트래커·GitHub 읽기가 실패하면 간격을 두고 다시 시도합니다. 사용량 한도처럼 그래도 안 되는 오류로 멈추면 결과에 다시 실행해도 된다고 표시합니다. 수정 횟수 상한(2회)은 중간에 끊긴 실행까지 합쳐 셉니다.
- **중단 조건**: 미충족 AC가 2건 이상이면서 30%를 넘거나 Critical ≥ 3이거나 이슈가 "미해결"이면 "스코프 누락"으로 보고 fix 루프에 들어가지 않습니다. 설계가 이슈와 어긋난 것은 구현 수정으로 메울 수 없습니다.

제어 흐름 전체는 프롬프트가 아니라 **Workflow 스크립트**(`scripts/auto.workflow.js`)가 결정론적으로 실행합니다. 잠금, 답 반영, 질문 게시, 실행 기록은 `scripts/auto-run.py`가 앞뒤에서 합니다.

### 태스크 루프 (`loop`)

큐를 **사람 게이트 단위 패스**로 돕니다. 인자 없이 부르면 prep → sync → refine → plan → build.

| 패스 | 대상 | 하는 일 |
|---|---|---|
| `prep` | 등급 없는 태스크 | 등급을 표로 제안하고 한 번에 확정 |
| `sync` | PR이 있는 태스크 | 머지됨 → done, 리뷰 요청됨 → 검토 중, stacked 브랜치 재정렬, base와 충돌하는 PR 격리 |
| `refine` | L2·L3 approach 전 | 실행 전 질문을 모아 한 번에 받기(세션) 또는 이슈 코멘트로 묻기 |
| `plan` | L2·L3 승인 전 | 산출물 작성 → 승인 대기. 승인자가 본인이면 이어지는 `build`가 구현 |
| `build` | L1 + 승인된 L2·L3 | test-write → impl → verify → 리뷰 요청 준비됨 |

- **독립 태스크**는 최신 `origin/<base>`에서 분기합니다. 이슈의 `is blocked by`로 큐의 다른 태스크에 의존하면 **그 태스크만** 앞 브랜치 위에 stacked PR로 쌓고, 앞 PR이 머지되면 sync가 `rebase --onto`로 base를 옮깁니다(rebase merge 기준).
- **격리**: 어떤 태스크가 게이트에 걸리거나 단계가 실패해도 그 태스크만 보류하고 계속합니다. 서로 다른 태스크가 같은 단계에서 연속 2건 실패하거나 인증·base 손상 같은 인프라 신호가 보일 때만 전체를 멈춥니다.

### 사람의 자리

| 지점 | 누가 | 근거 |
|---|---|---|
| 이슈 작성 / 큐 구성 | 사람 | 무엇을 할지는 사람이 정함 |
| 등급 확정 | 작업 담당자 | SD-COM-GAT-001·002 |
| intent·spec(L3) 승인 | 제품 책임자 | 3장 승인 지점 |
| plan 승인 | 작업 담당자 (위험 신호가 있으면 기술 책임자). 승인자가 작업을 실행하는 본인이면 질문의 답으로 갈음 | GAT-003·005 |
| draft 해제(리뷰 요청) | 작업 담당자 | ROL-005 |
| 머지 | 코드 오너 | ROL-003, AUT-005 |
| 격리 태스크 처리 | 사람 | 자동으로 못 메우는 종류의 문제 |

**승인은 PR 코멘트 한 줄**로 남깁니다: `APPROVE plan 3f1b7d5` (L3는 `APPROVE intent …`, `APPROVE spec …`). `scripts/sdlc-gate.py`가 작성자 계정이 승인자인지, 그 SHA 시점의 산출물이 지금(HEAD)과 같은지를 확인합니다. rebase로 SHA가 바뀌어도 내용이 같으면 승인은 유지됩니다. 승인 뒤 산출물을 고치면 다시 승인받아야 합니다. 에이전트는 이 형식의 글을 쓸 수 없습니다(pms-cli·hook이 거부).

**본인이 승인자일 때.** 승인자 목록에 지금 `gh` 계정이 있으면 승인 코멘트를 요구하지 않습니다. 자기 계획을 자기가 승인하는 한 줄은 판단을 담지 못하기 때문입니다. 대신 에이전트가 사람만 정할 수 있는 것을 질문으로 묻고, 답 없는 질문이 남아 있으면 구현으로 넘어가지 않습니다. 질문이 없으면 계획 요약만 보여 주고 이어서 진행합니다. 방향을 바꾸려면 그때 말하면 됩니다. 승인자가 다른 사람이면 지금처럼 승인 코멘트를 기다립니다. 무인 실행도 같습니다. 본인 계정으로 돌리는 것을 전제로 하므로, 에이전트 전용 계정으로 돌리면 그 계정이 자기 계획을 승인하게 됩니다.

**승인 요청에서 볼 것.** 승인 요청 코멘트는 바뀌는 동작, 에이전트가 정한 것, 위험을 담습니다. 버그 이슈면 "재현 결과"(이슈 재현 절차를 그대로 밟으면 화면에 무엇이 보이는지)가 더해집니다. 사람이 정해야 하는 것(실패했을 때의 동작, 범위 밖으로 빼는 기대 결과, 다른 자료로 대신 확인하는 경우)은 승인 요청에 적지 않고 질문으로 옵니다. 설계가 확인하지 않은 외부 가정(외부 사이트 화면, 실제 데이터)에 기대면 "위험"에 `미확인 가정 / 틀리면`으로 적힙니다. 에이전트가 볼 수 없는데 설계가 그 가정에 달렸으면 승인 대신 관찰을 요청하는 질문이 옵니다.

**질문에 답하기.** 수용 조건이나 계획이 답에 따라 달라지는데 저장소를 봐서는 알 수 없는 것은 에이전트가 정하지 않고 묻습니다. 질문은 최대 3건이고, 선택지와 각 선택의 결과가 붙으며 첫 선택지가 제안입니다. 답할 사람이 본인이면 그 세션에서 바로 묻고 이어서 진행합니다(`auto`도 같습니다). 다른 승인자가 답해야 하거나 무인 실행이면 이슈에 코멘트로 묻고 멈춥니다. 답도 이슈 코멘트로 받습니다. 받은 답은 spec "결정 사항"과 PR 코멘트 `## 결정 기록`에 남습니다.

**질문을 미리 받기 (`refine`).** `/greenlight refine`(또는 `loop`의 refine 패스)은 산출물을 쓰기 전에 여러 이슈의 질문을 모읍니다. 본인이 답할 질문은 한 번에 묻고, 다른 사람이 답할 질문은 이슈 코멘트 `## Questions Pending`으로 남깁니다. 답은 이슈 코멘트에 한 줄씩 씁니다: `ANSWER Q-01 2 메모: 팀 리뷰 요청은 빼 주세요`. 작업 담당자 본인(플러그인에 등록한 토큰·API 키의 주인)의 답은 따로 설정하지 않아도 반영됩니다. 다른 사람이 정해야 하는 작업(L3의 제품 결정, 위험 신호가 있는 작업)이 있을 때만 AGENTS.md "## 승인자" 표에 `@po-kim (jira: 5b10ac8d82e05b22cc7d4ef5)`처럼 그 사람의 Jira accountId를 함께 적습니다(Easy Redmine은 `(easyredmine: 42)`처럼 사용자 번호). accountId는 그 사람이 `pms-cli.py whoami`로 볼 수 있습니다. 이메일도 쓸 수 있지만 Jira 개인정보 설정에 따라 코멘트에 이메일이 나오지 않으면 답이 무시됩니다. 승인자 표는 base 브랜치의 것을 읽으므로 먼저 머지해야 적용됩니다. 질문한 산출물의 승인자가 아닌 사람의 답은 반영하지 않습니다. 질문에는 `blocking`(답이 올 때까지 진행하지 않음)·`defaultable`(틀려도 리뷰에서 고치기 쉬움) 분류가 붙고, 질문이 올라온 뒤 이슈 코멘트에 `DELEGATE defaultable` 한 줄을 남기면 그때까지 물은 `defaultable` 질문은 제안대로 진행합니다. 위험 신호가 있는 이슈에는 적용하지 않습니다. 위임으로 정한 답은 spec 결정 사항·승인 요청·PR 본문에 드러납니다.

---

## 3. 이슈 연계 모델

예시는 Jira 키(`MAE-123`)로 적었습니다. Easy Redmine에서는 `RM-1234`이고, 다른 점은 [명령별 이슈 변경](#명령별-이슈-변경) 아래에 있습니다.

### 이슈 하나 = 브랜치 + worktree + 컨텍스트 파일 + PR

| 이슈 | 로컬 / GitHub |
|---|---|
| 이슈 키 `MAE-123` | 브랜치 `feature/MAE-123`, PR 제목 `MAE-123 …` |
| 라벨 `sdlc-L2` | context `level`, PR 본문 "등급" |
| | worktree `../<프로젝트>_worktree/MAE-123/` |
| | 그 안의 `.greenlight-context.json` (진행 단계·등급·역할·캐시) |
| | 산출물 `work/MAE-123/` (저장소가 원본, 이슈 첨부는 사본) |

메인 레포의 `.greenlight-context.json`은 **큐 전체**(`tasks[]`)를 담는 aggregate이고, 각 worktree의 것은 그 태스크 하나의 상태입니다. 둘 다 gitignore 대상입니다.

이슈 타입별 처리 단위:
- **하위작업(Subtask) · 작업(Task) · 버그 · Story** → 1건 = 1 worktree = 1 PR. 등급(L1~L3)은 이 단위에만 붙습니다. `init <부모키>`는 부모의 미완료 하위작업을 전부 큐로 잡습니다.
- **Epic** → 등급을 붙이지 않고 직접 처리하지 않습니다. `approach`가 Epic에서 호출되면 자식 작업 순서만 보여 주고 끝납니다.

### 명령별 이슈 변경

코멘트 제목은 영어, 본문은 한국어입니다.

| 단계 | 상태 전이 | 라벨 | 코멘트 | 첨부 |
|---|---|---|---|---|
| `init` | — | — | Worktree Initialized | — |
| `start` | 할 일 → **진행 중** (+ 담당자를 나로) | `sdlc-Lx` | Start Work, SDLC Level (등급·위험 신호·확정자), 재오픈이면 Reopened (이전 PR·원인 분류) | — |
| `approach` | — | — | Approval Requested (산출물·커밋·PR) | `<KEY>.spec.md`, `<KEY>.plan.md` (L3는 intent) |
| `test-write` | — | — | Plan Approved (승인자·SHA, 스크립트가 읽은 그대로), Tests Written | — |
| `impl` | — | — | Implementation Complete | — |
| `verify` | — | — | Verification (AC 판정 요약·이슈 해결 판정·검증 주체 서명) | `<KEY>.verification.md` |
| `pr` | 진행 중 → **검토 중** (사람이 draft를 푼 뒤) | — | Review Requested | — |
| `done` | 검토 중 → **완료** (머지 확인 뒤) | — | Task Completed (머지 커밋 SHA) | — |

같은 산출물을 다시 올리면 본인이 올린 같은 이름의 첨부를 교체합니다. 상태명은 프로젝트의 워크플로를 따르고, 전이 전에는 항상 가능한 전이 목록을 조회합니다.

Easy Redmine에서 다른 점:
- 상태는 `setup`에서 대응시킨 이름(예: 진행중·검토중·완료)으로 바뀝니다.
- 태그를 저장하지 않는 서버에서는 `sdlc-Lx` 라벨 대신 `## SDLC Level` 코멘트의 등급을 읽습니다.
- 같은 이름의 첨부는 교체되지 않고 새 버전으로 쌓입니다.
- Epic·Story 유형이 없으면 `setup`에서 대응시킨 유형(예: 일감)으로 만듭니다.

**격리는 이슈를 건드리지 않습니다.** 격리는 로컬 워크플로 상태(`.greenlight-context.json`의 `deferred`)일 뿐입니다.

### 이슈를 만드는 길 / 가져오는 길

```
[만드는 길]  /greenlight epic set <EPIC>  →  /greenlight discover <주제>  →  /greenlight create --from-requirements <문서>
[가져오는 길]                                                              /greenlight init <부모키 | N | 자연어>
```

- `epic set`: 프로젝트에 Epic 스코프를 고정(`.greenlight-epic.json`). 이후 `create`가 만드는 이슈는 자동으로 그 Epic에 연결됩니다.
- `discover <주제>`: 코드베이스를 보고 질문하며 요구사항 문서(`docs/requirements/<주제>.requirements.md`)를 씁니다. 말미에 이슈 분해 형태(`single` 작업 1건 / `story` Story+하위작업 / `tree` Epic+Story+하위작업)를 제안합니다. 분해 형태는 작업 등급(L1~L3)과 별개입니다. 이슈는 아직 만들지 않습니다.
- `create`: 대화로 이슈를 만들거나, `--from-requirements`로 요구사항 문서의 분해안을 그대로 등록합니다. 등급은 정하지 않습니다(start에서 확정).
- `init`: 이미 있는 이슈를 가져옵니다. 부모 키를 주면 미완료 하위작업을 의존성(`is blocked by`) 분석 후 착수 가능한 것만 큐에 넣고, 숫자를 주면 나에게 할당된 고우선순위 N건을 잡습니다. worktree는 최신 `origin/<base>`에서 분기합니다.

### 여러 명이 나눠 쓸 때 — 설계자(A) / 구현자(B)

A가 `discover`·`create`로 요구사항과 티켓을 만들고 B가 `start`/`auto`로 구현하는 분업에서는, 티켓과 요구사항 문서가 **양방향으로 고정 연결**됩니다 (v0.64.0+).

| 방향 | 남는 곳 | 형태 |
|---|---|---|
| 티켓 → 문서 | `create --from-requirements`가 만든 모든 이슈의 description 마지막 줄 | `Requirements: docs/requirements/<주제>.requirements.md (Sub-task 2.1)` |
| 문서 → 티켓 | 요구사항 문서 `Proposed Issue Breakdown`의 각 노드 라인 끝 | `- Sub-task 2.1: … [MAE-14]` |

`approach`는 ① 프롬프트에 지정된 경로 → ② description의 `Requirements:` 줄 → ③ 문서 안의 `[<KEY>]` 역참조 → ④ 파일명 폴백 순으로 문서를 확정하고, 하위작업이면 자기 노드 범위만 읽습니다. 확정할 수 없으면 **추측하지 않고** 미결 질문으로 남깁니다. 요구사항 문서 내용은 spec에 복사하지 않고 링크합니다.

팀 규약으로 정해 둘 것:

- **A는 `create` 직후 요구사항 문서를 커밋·push합니다.** 문서가 B의 base 브랜치에 없으면 `approach`는 경고 후 문서 없이 진행합니다. `docs/requirements/`를 gitignore하고 있다면 해제하세요.
- description의 `Requirements:` 줄은 지우지 않습니다. 문서를 옮기면 이 줄도 고칩니다.
- `create`(대화형)로 만든 티켓이나 v0.64.0 이전 티켓에는 출처 줄이 없습니다 — 같은 형식으로 한 줄 추가하거나 `/greenlight approach <KEY> docs/requirements/<문서>`로 지정하세요.

### 현황 보기

- `/greenlight status` — 현재 디렉터리의 활성 태스크 + 이슈의 최신 상태
- `/greenlight report` — 나에게 할당된 이슈를 상태별로 분류한 리포트 (Scrum이면 활성 스프린트 기준)
- [대시보드](#8-대시보드) — 모든 worktree의 진행 단계·도구 호출·이슈 상태를 실시간 카드로

---

## 4. 운영 규칙 — 꼭 알아야 할 것

### worktree에서 실행한다

`start` 이후의 단계(`approach`/`test-write`/`impl`/`verify`/`auto`)는 **그 태스크의 worktree를 현재 디렉터리로** 실행합니다. `loop`는 태스크마다 worktree 진입·복귀를 알아서 처리하므로 메인 레포에서 실행하면 됩니다. `clean`/`done`은 메인 레포에서도 됩니다.

### 작업 등급 — L1 / L2 / L3

`start`가 표준의 판정 질문으로 등급을 제안하고 사람이 확정합니다. 애매하면 높은 등급으로 정합니다.

1. 제품 동작을 새로 정하거나 바꾸는가(새 기능, 요구사항 변경)? → **L3**
2. 위험 신호가 하나라도 있는가? → **L2** — ① DB 스키마·데이터 모델 ② 외부 API 계약 ③ 트랜잭션 경계·동시성·멱등성 ④ 인증·권한·개인정보 ⑤ ADR이 필요한 결정
3. 바뀌는 내용을 한 문장으로 설명할 수 있는가? → **L1**, 아니면 L2

| 등급 | 산출물 | 승인 |
|---|---|---|
| L1 | 없음 — PR 본문 "변경 내용"과 "검증" | 머지만 (코드 오너) |
| L2 | `spec.md` + `plan.md` + `evidence/verification.md` | plan(spec 포함) — 작업 담당자, 위험 신호가 있으면 기술 책임자 |
| L3 | L2 + `intent.md` | intent·spec — 제품 책임자, plan — L2와 같음 |

이슈 라벨에 `sdlc-Lx`가 이미 있으면 다시 묻지 않습니다. 작업 중 위험 신호를 새로 발견하면 멈추고 등급을 다시 확정합니다.

### 테스트 먼저, 세션 분리

- test-write가 실패 테스트를 **구현보다 먼저, 따로** 커밋합니다(`test(<KEY>): …`).
- impl 세션은 테스트 파일을 고칠 수 없고(`guard-test-files.js` hook), 억제 주석·분석 제외 설정도 넣지 않습니다.
- 검증이 끝난 뒤 코드를 더 고치면 검증 기록을 지우고 다시 검증해야 합니다(커밋 훅이 막습니다). 이슈나 PR에 `FIX <고칠 것>`을 남기거나 auto가 끝난 세션에서 고칠 것을 말하면 수정 sub-agent → 재검증으로 돌립니다.
- verify 세션은 새 컨텍스트에서 spec, diff, 이슈 원문만 보고 판정하며 코드를 고치지 않습니다.
- 현재 역할은 worktree `.greenlight-context.json`의 `activeRole`로 표시되고 hook이 읽습니다. 표준 03의 `AGENT_ROLE` 환경변수가 있으면 그쪽이 우선합니다.

커밋 단위: `docs(<KEY>)` spec·plan → `test(<KEY>)` → `feat|fix(<KEY>)` → `docs(<KEY>)` 지속 지식 옮기기 → `docs(<KEY>)` verification. 각 단계는 자기가 만든 파일만 add합니다.

### 게이트

| 게이트 | 기준 |
|---|---|
| 산출물 커밋 (L2·L3) | `sdlc-gate.py lint --key <KEY>` 통과 — 산출물을 올리는 `git commit`마다 훅이 실행한다. 코드 블록 없음. 버그 이슈면 spec "버그" 절의 현재 동작(재현 절차와 실제 결과)과 첫 수용 조건 `AC-01 [재현]: 이슈 재현 절차를 기본 설정 그대로 밟으면 <기대 동작>`. intent 미결 질문마다 spec "결정 사항"에 `결정: @<login>(<코멘트 URL>, 날짜)`. 이슈 캐시(`cachedIssue`)가 없으면 판정할 수 없어 막는다 |
| 구현 시작 (L2·L3) | `sdlc-gate.py check <KEY> plan` 통과 — 열린 PR, 승인자 계정, 승인 SHA 시점과 HEAD의 산출물 동일(본인이 승인자면 승인 코멘트 대신 답 없는 질문이 없을 것), spec 결정 기록의 코멘트 URL이 이 PR에서 그 계정이 남긴 코멘트 |
| 리뷰 요청 준비됨 | 미충족 AC 0, 검사 통과(또는 검사 없음), Critical 0, 이슈 "미해결" 아님. 미확인 AC·이슈 해결 미확인은 사유와 함께 허용 |
| fix 루프 진입 | 미충족 AC가 1건이거나 30% 이하, Critical < 3, 이슈 "미해결" 아님 (아니면 스코프 누락으로 즉시 중단) |
| fix 루프 상한 | 바깥 2회, 안쪽 센서 루프 5회 |
| done | PR이 GitHub에서 MERGED |

### 격리 종류와 대응

| `deferredKind` | 뜻 | 권장 조치 |
|---|---|---|
| `gate-exhausted` | 검증을 통과하지 못해 작업 담당자가 직접 보기로 함 | `work/<KEY>/evidence/verification.md` 확인 → worktree에서 수정 → `verify` |
| `stage-failed` | 어떤 단계가 실패 | 실패 단계부터 직접: `/greenlight <단계> <KEY>` |
| `gate-error` | 승인 확인 스크립트 오류 | AGENTS.md 승인자 표, `gh` 로그인 확인 |
| `restack-conflict` | stacked 브랜치 재정렬 충돌 | worktree에서 rebase 충돌 해결 후 `loop` 재실행 |
| `base-conflict` | 먼저 머지된 PR과 충돌해 머지 불가 | "충돌 해결해줘" — base 위로 rebase, 테스트 충돌은 테스트 작성 역할·코드 충돌은 구현 역할로 풀고 재검증 |
| `predecessor-deferred` | 앞 태스크가 격리됨 | 앞 태스크부터 해결 |
| `pr-closed` | PR이 머지 없이 닫힘 | 이슈 정리 또는 새 PR |

### 중단 후 재개

모든 단계는 `.greenlight-context.json`의 `completedSteps`에 기록됩니다. `auto`나 `loop`를 다시 실행하면 끝난 단계는 건너뛰고, 승인 대기였던 태스크는 승인부터 다시 확인합니다. 답변 대기였던 태스크는 답이 모였는지 먼저 보고 멈춘 단계부터 이어 갑니다. 어디서 왜 멈췄는지는 `docs/run-log/_index.jsonl`의 `stoppedAt`·`awaitingKind`·`questions`에 남습니다.

### 재오픈된 이슈

PR이 머지된 뒤 테스트에서 다시 열린 이슈는 `start`부터 다시 실행합니다(이전 worktree가 남아 있으면 먼저 `clean`). `start`가 같은 브랜치의 머지·닫힌 PR을 찾아 재오픈 모드로 들어갑니다.

- 지워진 원격 브랜치의 추적 참조를 정리합니다(`git fetch --prune`).
- 재오픈 코멘트를 읽어 원인을 분류합니다. 분류는 재현 미검증, 가정 오류, 범위 누락, 회귀, 환경 차이, 기타입니다. 결과는 이슈의 `Reopened` 코멘트에 남습니다.
- 이전 PR 번호를 context `supersededPrs`에 기록합니다. 승인 확인과 PR 상태 판정은 이 PR을 뺍니다. 그래서 옛 승인으로 단계를 건너뛰거나, `loop`가 옛 머지를 보고 이슈를 다시 완료로 옮기지 않습니다.
- `approach`는 이전 산출물을 승인된 것으로 보지 않고 처음부터 다시 씁니다. 새 판의 문제 절에 이전 수정이 실패한 이유가 들어갑니다. PR은 새 draft로 엽니다.
- 재검증 결과는 review-log에 원인과 함께 남습니다. `python3 scripts/analyze-review-log.py --input docs/review-log/_index.jsonl`이 "검증 통과 뒤 재오픈" 건수와 원인 분포를 보여 줍니다.

### v0.69 이하에서 올라올 때

v0.70에서 흐름이 전사 표준에 맞게 바뀌었고, v0.71에서 Codex 지원이 들어왔습니다.

| 예전 | 지금 |
|---|---|
| 등급을 issuetype으로 추정 | `start`가 L1·L2·L3를 제안하고 사람이 확정, 이슈 라벨 `sdlc-L1`~`L3`로 기록 |
| 산출물 `docs/approach/<KEY>.md` (gitignore) | `work/<KEY>/`(intent·spec·plan·evidence)를 커밋하고 이슈에도 첨부 |
| `auto`가 계획부터 구현까지 쉬지 않고 진행 | L2·L3는 `approach` 뒤 draft PR을 엶. 승인자가 다른 사람이면 PR에 `APPROVE plan <SHA>`가 달려야 구현으로 넘어가고, 본인이면 질문에 답한 뒤 이어서 진행 |
| `impl` → `test` | `test-write`(실패 테스트를 먼저 커밋) → `impl`(테스트 수정 불가, hook이 막음) |
| `review` | `verify` — 새 세션이 수용 조건마다 충족·미충족을 판정하고 `evidence/verification.md`를 남김 |
| `merge`(로컬 병합) | 폐지. 에이전트 코드는 PR로만 들어가고, draft 해제와 머지는 사람이 함 |
| `pr`이 PR을 만듦 | PR은 approach(L2·L3)나 impl(L1)이 draft로 만들고, `pr`은 사람이 draft를 푼 뒤 본문과 이슈 상태(검토 중)를 맞춤 |
| `done`이 완료 처리 | GitHub에서 머지를 확인한 뒤에만 완료로 옮김 |
| `loop`가 큐를 순서대로 처리 | 사람 게이트 단위 패스(prep·sync·plan·build), 의존 이슈는 stacked PR, 끝에 사람 할 일 리포트 |
| Claude Code 전용 | Codex CLI에서도 단계 명령과 auto 사용 가능 ([Codex에서 쓰기](#codex에서-쓰기)) |

새로 필요한 것: `gh` CLI 로그인, 프로젝트 `AGENTS.md`의 "## 승인자" 표(없으면 PR 작성자·CODEOWNERS를 인정하고 경고).

v0.69 이하에서 시작한 태스크(`docs/approach/` 산출물)는 옮기지 않습니다. 구버전 흐름으로 끝내거나 `start`부터 다시 하세요.

---

## 5. 명령어 레퍼런스

`/greenlight <action> [인자]`. TASK-ID는 생략하면 브랜치명(`feature/<KEY>`) → 디렉터리명 → 컨텍스트 파일 순으로 자동 감지합니다.

**이슈 만들기**

| 명령 | 설명 |
|---|---|
| `epic set <키\|이름>` / `show` / `clear` | 프로젝트 Epic 스코프 고정·조회·해제 |
| `discover <주제> [--lite] [--from <파일>]` | 요구사항 문서 + 이슈 분해 형태 제안 |
| `create [힌트]` / `create --from-requirements <문서>` | 이슈 생성 (하위작업·Blocks 링크·Epic 연결 자동) |

**큐와 자동 실행**

| 명령 | 설명 |
|---|---|
| `init [N \| 부모키 \| 자연어]` | 태스크 조회 + worktree 일괄 생성 (큐 구성) |
| `refine [KEY...] [--pull]` | 실행 전 질문 수확 — 여러 이슈의 질문을 한 번에 받고 이슈에 달린 답(`ANSWER Q-01 1`)을 반영 |
| `loop [prep\|refine\|plan\|build\|sync]` | 사람 게이트 단위 패스, 끝에 사람 할 일 리포트 |
| `auto <KEY>` | 한 태스크를 다음 사람 게이트까지 (worktree에서) |

**개별 단계**

| 명령 | 설명 |
|---|---|
| `start <KEY>` | 브랜치/worktree, 등급 확정, 진행 중 전이 |
| `approach <KEY>` | L2·L3 산출물 작성 → draft PR → 승인 요청 (`plan`/`design`은 별칭) |
| `test-write <KEY>` | 승인 확인 → AC별 실패 테스트 먼저 커밋 |
| `impl <KEY>` | 구현 + 지속 지식 옮기기 + lint 1회 (L1은 여기서 draft PR) |
| `verify <KEY>` | 새 컨텍스트에서 AC별 검증 → verification.md (`review`는 별칭) |
| `pr <KEY>` | PR 본문 재생성, 리뷰 요청되면 검토 중 전이 |
| `done <KEY>` | PR 머지 확인 → 완료 전이 |

`test`·`merge`는 v0.70.0에서 폐지되었습니다(각각 test-write·verify, PR 머지로 대체).

**조회와 정리**

| 명령 | 설명 |
|---|---|
| `status` | 활성 태스크 + 이슈 상태 |
| `report` | 할당 이슈 현황 리포트 |
| `clean [KEY ...] \| --all \| --list` | worktree·브랜치 정리 (메인 레포에서, dry-run 후 확인) |

**그 외**

| 명령 | 설명 |
|---|---|
| `/greenlight setup` | 이슈 트래커(Jira·Easy Redmine) 연결 마법사 |
| `/greenlight` | 연결 상태·도움말 |
| `/greenlight dashboard [start\|stop\|status\|setup]` (또는 `/dashboard`) | 대시보드 제어 |

---

## 6. 설정 레퍼런스

### Jira 자격증명 — 워크스페이스 단위

Easy Redmine을 연결했다면 [다음 절](#easy-redmine-experimental)을 보세요.

플러그인의 모든 이슈 조회·변경은 `scripts/pms-cli.py`(REST, 표준 라이브러리만)가 합니다. Jira 접속 정보는 **메인 레포 `.greenlight-context.json`의 `jira` 블록**, API 토큰은 같은 폴더의 `.greenlight-credentials.json`이 정본입니다. worktree에서도 이 파일들을 찾아 읽으므로 복제본이 생기지 않습니다.

```bash
python3 <plugin>/scripts/pms-cli.py config set https://your-domain.atlassian.net you@company.com <api-token> PROJ
python3 <plugin>/scripts/pms-cli.py config show      # 토큰은 마스킹되어 표시
```

| 필드 | 필수 | 설명 |
|---|---|---|
| `url` | ✓ | Jira Cloud URL (끝에 `/` 없이) |
| `username` | ✓ | Atlassian 계정 이메일 |
| `apiToken` | ✓ | API 토큰 — `.greenlight-credentials.json`에 따로 저장합니다. 에이전트가 읽는 context에 토큰을 두지 않기 위해서입니다 |
| `project` | | 기본 프로젝트 키. 설정하면 모든 JQL에 `project = …`가 자동 삽입되고 `create`가 프로젝트를 묻지 않음 |

조회 순서는 `jira` 블록 → 환경변수(`JIRA_URL`/`JIRA_USERNAME`/`JIRA_API_TOKEN`) → 레거시 MCP 설정 파일입니다. 블록이 없을 때 뒤의 둘에서 찾으면 자동으로 옮겨 적습니다.

v1.1.0 전에 설정했다면 토큰이 `jira` 블록 안에 있습니다. 그대로 동작하고, `/greenlight init`·`loop`·`setup`을 실행하면 `.greenlight-credentials.json`으로 옮깁니다. 바로 옮기려면 `pms-cli.py config split-key`를 실행합니다. 옮긴 뒤 v1.1.0보다 낮은 버전으로 되돌리면 그 버전에서 토큰을 다시 등록해야 합니다.

### Easy Redmine (experimental)

`/greenlight setup`에서 Easy Redmine을 고르면 `.greenlight-context.json`의 `pms`가 `easyredmine`이 되고, 그 레포에서는 Jira 자격증명을 쓰지 않습니다. 레포 하나에 PMS 하나만 연결합니다.

- 이슈 키는 `RM-1234`로 씁니다. 화면의 `#1234`와 같은 이슈입니다.
- 플러그인은 API 키 주인의 이름으로 코멘트를 쓰고 상태를 바꿉니다. 본인 계정의 키를 등록하세요.
- 다른 사람이 질문에 답해야 하면 `AGENTS.md` 승인자 표에 `@po-kim (easyredmine: 42)`처럼 사용자 번호를 적습니다. 비공개 메모로 쓴 답은 읽지 않습니다.
- 신형(Agile) 스프린트, 대시보드, JQL은 지원하지 않습니다. 태그를 저장하지 않는 서버에서는 작업 등급을 `## SDLC Level` 코멘트로 남깁니다.
- 볼 권한이 없는 하위작업이 있으면 하위작업 순차 실행(`greenlight-auto-loop`)이 멈추고 이슈 번호를 알립니다.

### Workflow 실행 디렉터리 (auto/loop 전제)

`auto`는 플러그인의 `scripts/auto.workflow.js`를 Workflow 도구로 실행합니다. Claude Code는 `scriptPath`로 **cwd 또는 추가된 워킹 디렉터리 안의 파일**만 허용하므로, 플러그인 설치 경로가 등록돼 있어야 합니다. `/greenlight setup`이 자동으로 등록하며, 수동으로는:

```bash
python3 <plugin>/scripts/ensure-workflow-dir.py    # ~/.claude/settings.json의 permissions.additionalDirectories에 1회 추가
```

버전 디렉터리의 부모(`…/cache/<marketplace>/greenlight`)를 등록하므로 플러그인을 업데이트해도 다시 할 필요가 없습니다. 등록은 **새 세션부터** 적용됩니다 — 지금 세션에서 바로 쓰려면 `/add-dir <출력된 dir>`.

### Workflow 도구 켜기 (Pro 요금제)

Claude Code는 Pro 요금제에서 Workflow 도구(dynamic workflows)를 기본으로 꺼 둡니다. 꺼져 있으면 `auto`·`loop`가 "Workflow 도구가 없어 auto 단계를 실행하지 못했다"며 멈춥니다. `/config`의 **Dynamic workflows**를 켜거나 `~/.claude/settings.json`에 아래 값을 넣고 새 세션을 엽니다.

```json
{ "enableWorkflows": true }
```

무인 실행기(`auto-claude.js`)는 0.99.3부터 스스로 켭니다. 켜도 도구가 없으면 `disableWorkflows` 설정, `CLAUDE_CODE_DISABLE_WORKFLOWS` 환경변수, 조직 정책 중 하나가 막고 있는지 확인합니다. 이 셋은 `enableWorkflows`보다 우선합니다.

### Codex에서 쓰기

같은 플러그인을 Codex CLI에도 설치할 수 있습니다. 단계 명령과 auto는 쓸 수 있고, loop·대시보드는 Claude Code 전용입니다.

```bash
codex plugin marketplace add https://github.com/mzd-hseokkim/greenlight
codex plugin add greenlight@greenlight
```

로컬 경로로 마켓플레이스를 추가하면 작업 트리를 통째로 복사하므로 gitignore된 `.greenlight-credentials.json`(API 토큰)까지 Codex 캐시에 들어갑니다. git 주소로 추가하세요.

**보호 hook 신뢰.** Codex는 플러그인 hook을 신뢰하기 전에는 실행하지 않습니다. 설치 후 Codex에서 `/hooks`를 열어 greenlight의 hook을 trust합니다. 그 전에는 승인 토큰 차단, 구현 세션의 테스트 수정 차단, worktree 직접 삭제 차단이 모두 꺼진 상태입니다.

**권한.** 단계마다 git commit·worktree·push와 이슈 트래커·GitHub 호출을 합니다. Codex 기본 샌드박스(workspace-write)는 `.git` 쓰기를 막고(쓰기 경로에 추가해도 막힘), 레포 밖 형제 worktree 쓰기와 네트워크도 막습니다. 둘 중 하나로 씁니다.

- 대화형으로 실행하고, git·gh·worktree 명령의 권한 상승 요청을 그때그때 승인한다.
- `codex --sandbox danger-full-access`로 실행한다. 보호 hook은 샌드박스와 별개로 계속 동작합니다.

Windows에서 `[windows] sandbox = "elevated"`가 초기 설정에 실패하면(`setup refresh had errors`) 셸과 파일 쓰기가 모두 거부됩니다. 이때는 Codex를 대화형으로 한 번 실행해 설정을 마치거나 `"unelevated"`로 바꿉니다.

**사용.** 단계 스킬을 직접 부릅니다. 예: `$greenlight-start MAE-101`. TASK-ID를 빼면 브랜치(`feature/<KEY>`)에서 찾습니다. 표준의 세션 분리를 지키려면 **test-write, impl, verify는 각각 새 Codex 세션**에서 실행합니다. verify는 같은 세션에서 구현했으면 검증하지 않고 새 세션을 요구합니다.

**auto.** Codex에는 Workflow 도구가 없어서 auto는 터미널에서 runner로 돌립니다. Codex 세션 안에서 바로 돌리지 않는 이유는 태스크 하나가 10분 안팎 걸려 세션의 셸 명령으로 돌리기엔 길기 때문입니다. `$greenlight-auto`를 부르면 실행할 명령을 경로까지 채워 알려주고 멈춥니다.

1. Codex 세션에서 `$greenlight-start MAE-101`로 등급을 확정합니다(auto는 등급을 묻지 않습니다).
2. 일반 터미널에서 worktree로 가서 runner를 실행합니다. 플러그인 경로는 `~/.codex/plugins/cache/greenlight/greenlight/<버전>`입니다.

```bash
cd ../<project>_worktree/MAE-101
node "<플러그인>/scripts/auto-codex.js" MAE-101 --bypass-hook-trust
```

3. 승인 대기(L2·L3)로 멈췄다면 승인자가 PR에 승인을 남긴 뒤 같은 명령을 다시 실행합니다. 끝난 단계는 건너뛰고 이어서 진행합니다. 중간에 실패했을 때도 원인을 고치고 다시 실행하면 됩니다.

Claude Code의 auto와 같은 스크립트(`auto.workflow.js`)로 같은 지점(승인 대기, 리뷰 요청 준비됨)에서 멈춥니다. 단계마다 새 `codex exec` 세션을 `danger-full-access`로 띄우고, Claude 모델 등급은 추론 강도로 옮깁니다(haiku→low, sonnet→medium, opus→high). 모델은 Codex 설정을 따르며 `--model <이름>`으로 바꿀 수 있습니다. 보호 hook을 trust하지 않았다면 `--bypass-hook-trust`를 붙여야 구현 단계의 테스트 수정 차단이 동작합니다(이 옵션은 활성화된 다른 hook도 함께 실행합니다). 한 단계가 90분을 넘으면 그 단계를 끝내고 멈춥니다(`--stage-timeout <분>`으로 조정). 단계별 Codex 로그는 시작할 때 출력되는 임시 디렉터리에 남습니다. 사용량은 본인 Codex 계정으로 잡히고, L1 한 건이 약 16만~18만 토큰입니다(mock 실측).

### headless 실행 (`claude -p`)

`auto`·`loop`를 `claude -p`로 돌릴 때는 `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`을 함께 설정합니다. `-p`는 턴이 끝난 뒤에도 백그라운드 작업을 기다리지만, Workflow처럼 셸이 아닌 작업은 마지막 턴 뒤 10분(기본 600000)이 지나면 멈춥니다. `auto`의 Workflow는 태스크 하나로도 10분을 넘기기 쉽고, 끊기면 그 단계의 context 기록이 남지 않습니다.

```bash
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude -p "/greenlight loop"
```

0은 상한 없이 기다린다는 뜻입니다. 프로세스 환경변수로 줘야 합니다 — `settings.json`의 `env`로 넣으면 이 값은 적용되지 않습니다(실측).

사람이 세션에 없는 실행이면 `GREENLIGHT_HEADLESS=1`도 줍니다. `auto`가 묻지 않고, 사람이 답할 질문은 이슈 코멘트로 남긴 뒤 끝납니다. 외부 실행기가 읽을 결과 필드와 재개 신호는 `docs/run-log/README.md` "외부 실행기 계약"에 있습니다.

```bash
GREENLIGHT_HEADLESS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude -p "/greenlight auto PROJ-123"
```

무인 실행에는 아래 설정을 함께 정합니다.

| 설정 | 내용 |
|---|---|
| 권한 | `-p`에는 권한 요청에 답할 사람이 없어서 허용되지 않은 도구 호출은 거부됩니다. `auto`는 Skill, Workflow, Agent, Bash, 파일 편집 도구를 씁니다. 프로젝트 `.claude/settings.json`의 `permissions.allow`나 `--allowedTools`로 허용하고 편집은 `--permission-mode acceptEdits`로 받습니다. 인터넷이 막힌 격리 환경이면 `--permission-mode bypassPermissions`를 쓸 수 있습니다. 보호 hook은 권한 모드와 별개로 동작합니다 |
| Workflow 도구 | Pro 요금제는 기본으로 꺼져 있습니다. 사용자 설정에서 켜지 않았으면 `--settings '{"enableWorkflows":true}'`를 붙입니다 |
| 비용 상한 | `--max-budget-usd <금액>`. 넘으면 실행이 끊기고, 다음 실행이 멈춘 단계부터 이어 갑니다 |
| 결과와 비용 | `--output-format json`으로 받은 결과의 `total_cost_usd`가 그 실행의 비용입니다. 단계 결과는 run-log 한 줄에서 읽습니다. run-log의 `costUsd`는 실행기가 넘겨줄 때만 채워집니다 |
| `--bare` | 쓰지 않습니다. 설치한 플러그인의 hook을 건너뛰므로 보호 hook과 단계 순서 확인이 동작하지 않습니다 |
| 재시도 | 같은 명령을 다시 부르는 쪽이 간격과 횟수를 정합니다. 기준은 `docs/run-log/README.md` "외부 실행기 계약"의 상태별 다음 행동입니다 |

```bash
GREENLIGHT_HEADLESS=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 \
  claude -p "/greenlight auto PROJ-123" \
  --permission-mode acceptEdits --allowedTools "Skill Workflow Agent Bash" \
  --max-budget-usd 20 --output-format json
```

**실행기 (`auto-claude.js`).** 위 설정과 다시 실행하기를 대신하는 실행기입니다. 메인 레포나 작업 worktree의 터미널에서 이슈 키만 줍니다.

```bash
node <plugin>/scripts/auto-claude.js PROJ-123
```

- 환경 변수, 권한 옵션, 비용 상한(기본 20달러, `--budget`)을 채워 `claude -p "/greenlight auto PROJ-123"`를 실행합니다.
- 질문이나 승인을 기다리며 멈추면 끝내지 않고 재개 신호만 확인합니다(기본 120초 간격, `--interval`). 이 확인에는 LLM을 쓰지 않습니다. 이슈에 답이 달리거나 PR에 승인이 달리면 이어서 실행합니다.
- 사용량 한도에 걸리면 한도가 풀리는 시각까지 기다렸다가, 네트워크·서버 오류면 간격을 늘려 가며 다시 실행합니다. 새 단계나 커밋 없이 비용만 든 실행이 이어지면 세 번까지만 다시 실행하고, 기다리는 시간은 `--wait-hours`를 넘지 않습니다. 그 밖의 중단은 원인을 보여 주고 끝납니다.
- 시작할 때 플러그인 이름과 버전, 작업과 등급, 다음에 할 단계, 끝난 단계, 브랜치, worktree, 실행 설정을 카드로 보여 줍니다. 플러그인을 업데이트한 뒤 새 버전으로 도는지 여기서 확인합니다.
- 실행 중에는 단계의 시작과 결과, 지금 하는 일(테스트 작성·구현·검증), 새 커밋을 그때그때 출력합니다. 5분 동안 변화가 없으면 진행 중이라고 알립니다.
- 실행마다 걸린 시간과 비용, 누적 비용을 출력합니다.
- 리뷰 요청 준비로 끝나면 수용 조건 수치(충족·미확인)와 그대로 두기로 한 Warning 건수, 검증 결과의 "직접 확인할 것"을 보여 줍니다. Warning이 남으면 끝내지 않고 이슈에 먼저 묻습니다. 통과로 끝났어도 이 목록은 리뷰를 요청하기 전에 봅니다.
- 리뷰 요청 준비까지 가면 끝납니다. 이슈나 PR에 `FIX`를 남긴 뒤에는 같은 명령을 다시 실행합니다. 검증을 통과하지 못하거나 경고가 남으면 질문으로 올라오고, 답하면 이어 갑니다.
- 12시간(`--wait-hours`) 동안 신호가 없으면 끝납니다. 터미널을 닫았을 때도 같은 명령으로 이어 갑니다. 상태는 context 파일과 이슈 트래커·GitHub에 있습니다.
- `--once`는 한 번만 실행하고 기다리지 않습니다.
- `--json`은 다른 프로그램이나 에이전트가 실행할 때 씁니다. 표준 출력에 JSON 이벤트만 한 줄에 하나씩 쓰고, 사람이 읽는 출력은 stderr로 보냅니다. 마지막 줄 `finished`의 `outcome`으로 결과를 판정합니다(`docs/run-log/README.md` "greenlight-auto --json"). 붙이지 않으면 텍스트로 나옵니다. 터미널에는 stdout과 stderr가 같이 보이므로, JSON만 보려면 `greenlight-auto PROJ-123 --json 2>/dev/null`(PowerShell은 `2>$null`), JSON을 파일로 남기려면 `greenlight-auto PROJ-123 --json > run.jsonl`로 실행합니다(PowerShell은 `[Console]::OutputEncoding = [Text.Encoding]::UTF8`을 먼저 실행하고 `| Out-File run.jsonl -Encoding utf8`).
- 등급은 미리 확정해 둡니다(`/greenlight start`). 질문은 `/greenlight refine`으로 미리 받아 두면 왕복이 줄어듭니다.

**`greenlight-auto` 명령 만들기.** 셸 프로필에 아래 함수를 두면 `greenlight-auto PROJ-123`으로 실행합니다. 함수는 설치된 플러그인 중 가장 높은 버전의 실행기를 찾아 부르므로, 플러그인을 업데이트해도 고칠 것이 없습니다. 옵션은 그대로 전달됩니다(`greenlight-auto PROJ-123 --once`).

Windows PowerShell — 프로필 파일(`notepad $PROFILE`로 열고, 없으면 `New-Item -ItemType File -Force $PROFILE`로 만듭니다)에 추가합니다.

```powershell
function greenlight-auto { node (Get-ChildItem "$HOME\.claude\plugins\cache\greenlight\greenlight\*\scripts\auto-claude.js" | Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1).FullName @args }
```

macOS zsh — `~/.zshrc`에 추가합니다.

```zsh
greenlight-auto() {
  local scripts=("$HOME"/.claude/plugins/cache/greenlight/greenlight/*/scripts/auto-claude.js(Nn))
  (( ${#scripts} )) || { echo "greenlight 플러그인을 찾지 못했습니다" >&2; return 1; }
  node "${scripts[-1]}" "$@"
}
```

추가한 뒤 터미널을 새로 열거나 프로필을 다시 읽습니다(PowerShell `. $PROFILE`, zsh `source ~/.zshrc`). `greenlight-auto`만 입력했을 때 사용법 오류가 나오면 준비된 것입니다.

**하위작업을 차례로 실행하기 (`greenlight-auto-loop`, experimental).** 부모 이슈의 하위작업을 `Blocks` 링크 순서대로 끝까지 실행합니다. 아직 시험 단계이므로 연습용 저장소에서 먼저 써 봅니다.

```bash
python3 <plugin>/scripts/auto-loop.py PROJ-100
```

1. 통합 브랜치 `feature/PROJ-100`을 기본 브랜치에서 만듭니다.
2. 하위작업을 하나씩 `greenlight-auto`와 같은 방법으로 실행합니다. 뒤 작업은 앞 작업이 합쳐진 코드에서 시작합니다.
3. 검증을 통과한 하위작업은 **사람의 리뷰 전에** 통합 브랜치에 합칩니다. 먼저 합쳐진 작업이 있으면 그 위로 옮겨 다시 검증합니다.
4. 모두 합쳐지면 기본 브랜치로 가는 draft PR을 만들고 끝납니다. 리뷰 요청과 머지는 사람이 합니다.
5. 머지한 뒤 같은 명령을 다시 실행하면 하위작업을 완료 상태로 옮깁니다. 부모 이슈의 상태는 바꾸지 않습니다.

- 시작하기 전에 하위작업마다 등급을 확정해 `sdlc-L*` 라벨과 `## SDLC Level` 코멘트를 남깁니다. 빠진 것이 있거나 의존이 순환하면 실행하지 않고 목록을 보여 줍니다.
- 답이나 승인을 기다리는 작업, 충돌하거나 실패한 작업이 있으면 거기에 의존하는 작업만 멈춥니다. 질문과 충돌은 그 하위작업의 이슈 코멘트로 남습니다.
- 리뷰에서 고칠 것이 나오면 같은 부모 아래에 하위작업을 추가하고 다시 실행합니다. 이미 합쳐진 하위작업에 남긴 `FIX`는 읽지 않습니다.
- 하위작업을 따로 먼저 배포해야 하면 쓰지 않습니다. 전부 끝나야 기본 브랜치로 나갑니다.
- 옵션은 `--once`, `--interval`, `--wait-hours`, `--budget`, `--permission-mode`, `--json`이 `greenlight-auto`와 같고, 명령 전체의 비용 상한 `--total-budget`이 더 있습니다.

`greenlight-auto-loop` 명령은 위와 같은 자리에 아래 함수를 더해 만듭니다.

```powershell
function greenlight-auto-loop { python3 (Get-ChildItem "$HOME\.claude\plugins\cache\greenlight\greenlight\*\scripts\auto-loop.py" | Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1).FullName @args }
```

```zsh
greenlight-auto-loop() {
  local scripts=("$HOME"/.claude/plugins/cache/greenlight/greenlight/*/scripts/auto-loop.py(Nn))
  (( ${#scripts} )) || { echo "greenlight 플러그인을 찾지 못했습니다" >&2; return 1; }
  python3 "${scripts[-1]}" "$@"
}
```

허용 도구 목록과 금액은 예시입니다. Workflow가 띄운 sub-agent에 같은 허용 목록이 적용되는지는 실제 실행으로 확인하지 않았습니다. 처음에는 연습용 저장소에서 한 건을 돌려 거부된 호출이 없는지 확인합니다.

### 옛 이름

슬래시 명령을 뺀 v1.0.0 전의 이름은 모두 계속 쓸 수 있습니다. `/jira`와 `/jira-task`는 v1.2.0부터 자동완성에서 빠졌고 직접 입력해도 실행되지 않습니다. "jira-task start PROJ-1 해줘"처럼 말로 부탁하면 됩니다.

| 지금 | 옛 이름 |
|---|---|
| `/greenlight …`, `/greenlight setup`, `/greenlight dashboard` | `/jira-task …`, `/jira setup`, `/jira dashboard` — v1.2.0부터 쓸 수 없습니다 |
| `$greenlight-<단계>` (Codex) | `$jira-task-<단계>` |
| `.greenlight-context.json`, `.greenlight-epic.json` | `.jira-context.json`, `.jira-epic.json` — 있으면 옮기지 않고 그대로 씁니다 |
| `pms-cli.py`, `context-update.py`, `pms-attach.sh` | `jira-cli.py`, `jira-context-update.py`, `jira-attach.sh` |
| `GREENLIGHT_HEADLESS`, `GREENLIGHT_GATE_BYPASS`, `GREENLIGHT_GUARD_LOG` | `JIRA_TASK_HEADLESS`, `JIRA_PHASE_GATE_BYPASS`, `JIRA_GUARD_LOG` |

**플러그인 업데이트.** `jira-integration`으로 설치했으면 하던 대로 업데이트합니다. 다시 설치하지 않아도 되고, 목록에는 계속 `jira-integration`으로 보이지만 내용은 `greenlight`와 같습니다.

```bash
claude plugin marketplace update jira-claude-code-integration
claude plugin update jira-integration@jira-claude-code-integration
```

- 저장소와 마켓플레이스 이름도 `jira-claude-code-integration`에서 `greenlight`로 바뀌었습니다. 이미 등록한 PC에서는 다시 등록하지 말고 위 명령을 그대로 씁니다. **새로 설치하는 PC**에서는 `@jira-claude-code-integration`을 쓸 수 없고 `@greenlight`를 씁니다. 팀 `settings.json`에 옛 마켓플레이스 이름을 적어 두었으면 `greenlight`로 고칩니다.
- **둘 중 하나만 설치합니다.** 둘 다 설치하면 hook이 두 번 실행될 수 있습니다. 새 이름으로 옮기려면 아래를 실행한 뒤 `/greenlight setup`을 다시 실행합니다(무인 실행용 폴더 등록이 설치 이름마다 다릅니다).
  ```bash
  claude plugin uninstall jira-integration@jira-claude-code-integration
  claude plugin marketplace remove jira-claude-code-integration
  claude plugin marketplace add mzd-hseokkim/greenlight
  claude plugin install greenlight@greenlight
  ```
- 셸 함수 `jira-auto`·`jira-auto-loop`는 `jira-integration` 설치 폴더를 찾으므로, 옛 이름으로 설치했으면 그대로 씁니다. 그 상태에서 위의 `greenlight-auto`·`greenlight-auto-loop`를 쓰려면 함수 안 경로의 `greenlight/greenlight/`를 `jira-claude-code-integration/jira-integration/`으로 바꿉니다(PowerShell은 `\`로 구분). `greenlight`로 설치했으면 새 함수를 쓰고, 옛 명령도 쓰려면 zsh에는 `jira-auto() { greenlight-auto "$@"; }`, PowerShell에는 `function jira-auto { greenlight-auto @args }`를 더합니다.

### 보호 hook (기본 활성)

| hook | 막는 것 |
|---|---|
| `guard-approval.js` | `gh pr review --approve`, gh·curl·jira-cli로 `APPROVE <artifact> <sha>` 글 쓰기(SHA 자리에 셸 변수를 넣은 것 포함). PR·이슈에 `ANSWER Q-NN …`, `DELEGATE defaultable`, `FIX …` 줄 쓰기. 본문 파일을 읽지 못하는 호출(파일을 먼저 만들고 변수 없이 실제 경로를 적는다) |
| `guard-test-files.js` | `activeRole=implementer`(역할 표시가 없어도 test-write가 끝난 태스크면 같음)의 테스트 파일 쓰기·삭제·이동, `verifier`의 `work/<KEY>/evidence/` 밖 쓰기·삭제. worktree의 하위 폴더에서 실행해도 같다. `.greenlight-context.json`이 깨져 있으면 저장소 안의 쓰기를 모두 막는다 |
| `guard-task-commands.js` | 진행 중인 태스크의 worktree에서 `git add -A`·`--all`·`-u`·`.`, `git commit -a`, `--no-verify`, `gh pr ready`, `gh pr merge`. `work/<KEY>/`의 intent·spec·plan을 올리는 커밋은 `sdlc-gate.py lint --key`를 통과해야 한다. `verify`가 기록된 뒤 `work/<KEY>/` 밖 파일을 올리는 커밋(검증 기록을 먼저 지워야 한다). test-write가 끝난 뒤 test-writer가 아닌 세션이 테스트 파일을 올리는 커밋. `.greenlight-context.json`이 깨져 있을 때의 커밋 |
| `guard-worktree-remove.js` | `git worktree remove` 직접 실행 (`clean-worktree.py`만 사용) |

에이전트가 같은 계정으로 GitHub API를 직접 부르는 경로까지 막지는 못합니다. 최종 강제는 CI와 리뷰 점검표입니다.

**판정 기록 (v0.90.0).** 보호 hook과 Phase Gate가 막거나(`deny`), L1이라 경고만 하거나(`warn`), 우회된(`bypass`) 판정은 `~/.claude/greenlight/guard-log.jsonl`에 한 줄씩 남습니다. 규칙 ID, 태스크, 역할, 마지막 단계, 등급, 세션 ID, 막힌 파일을 적고 명령 본문은 적지 않습니다. 스킬에 적힌 규칙 중 어느 것이 자주 깨지는지 보는 자료입니다.

```bash
node "<플러그인>/hooks/scripts/deny-log.js" --since 2026-12-01   # 규칙별 건수
```

기록 위치는 `GREENLIGHT_GUARD_LOG` 환경변수로 바꾸고, `GREENLIGHT_GUARD_LOG=off`면 기록하지 않습니다. 기록에 실패해도 판정은 그대로입니다.

### MCP 서버 (선택)

대화 중 `mcp__atlassian__*` 도구로 ad-hoc 질의를 하고 싶을 때만 `/greenlight setup --mcp`로 등록합니다. 플러그인 워크플로에는 필요 없습니다.

### Phase Gate

단계 순서를 훅으로 강제합니다 (v0.78.0부터 기본 활성). `approach`는 `start`, `test-write`는 `approach`와 `work/<KEY>/plan.md`, `impl`은 `test-write`, `verify`는 `impl`이 끝나 있어야 실행됩니다. L1은 차단 대신 경고만 합니다. 판정은 그 태스크의 worktree context로 하며, 메인 레포에서 실행하면 인자의 TASK-ID로 worktree를 찾습니다. 찾지 못하면 통과시킵니다. 우회: `GREENLIGHT_GATE_BYPASS=1`(1회) 또는 `.greenlight-context.json`의 `bypassGate: true`. 의존 그래프는 `hooks/scripts/phase-gate.config.json`.

---

## 7. 파일과 산출물

```
<프로젝트>/
├── AGENTS.md                   # 표준 절 (승인자 표, 검사 명령) — 프로젝트가 관리
├── .greenlight-context.json          # aggregate — 큐 전체 (gitignore)
├── .greenlight-credentials.json      # API 토큰 (git 제외)
├── .greenlight-epic.json             # Epic 스코프 (gitignore)
├── work/<KEY>/                 # 작업 산출물 (커밋 — 저장소가 원본)
│   ├── intent.md               # L3
│   ├── spec.md                 # L2·L3 — 수용 조건 AC-01…
│   ├── plan.md                 # L2·L3 — 바뀌는 파일, 작업 순서, 검증 방법, 결정 기록
│   └── evidence/verification.md
├── docs/
│   ├── requirements/<주제>.requirements.md   # discover 산출물
│   ├── policies/ glossary.md domain/ architecture/ decisions/   # 지속 지식 (impl이 옮김, 프로젝트가 도입한 경우)
│   ├── review-log/                           # 검증 판정 로그 (jsonl, 메인 레포 로컬 — gitignore)
│   └── run-log/                              # auto/loop 실행 로그 (jsonl, 메인 레포 로컬 — gitignore)
└── ../<프로젝트>_worktree/<KEY>/
    ├── .greenlight-context.json      # 태스크 하나의 상태 (gitignore)
    └── TASK-README.md          # 이슈 요약 (gitignore)
```

- 산출물 양식은 플러그인 `templates/sdlc/`의 표준 사본입니다. 프로젝트에 `.github/pull_request_template.md`가 있으면 PR 본문은 그것을 따릅니다.
- 머지된 `work/` 폴더는 고치지 않습니다. 이전 작업의 결정을 바꾸려면 새 작업으로 처리합니다.
- `review-log`와 `run-log`는 하니스 자체의 관측 데이터라 PR에 넣지 않고 메인 레포에만 쌓습니다(`init`이 `.gitignore`에 등록). 스키마는 각 디렉터리의 README 참고.
- hook 판정 기록은 프로젝트가 아닌 사용자 홈 `~/.claude/greenlight/guard-log.jsonl` 한 곳에 모든 프로젝트 것이 함께 쌓입니다(§6 보호 hook).

---

## 8. 대시보드

```
/greenlight dashboard          # 상태 확인 후 꺼져 있으면 설치+기동
```

Jira만 지원합니다. Easy Redmine을 연결한 레포에서는 이슈 상태가 나오지 않습니다.

`http://127.0.0.1:8765`에서 워크스페이스의 모든 worktree를 카드로 보여줍니다 — 이슈 상태 배지, 진행 단계(stepper: start → approach → test-write → impl → verify → pr → done), 도구 호출 수, 마지막 프롬프트/응답, 진행 중 도구, blocked/stale 배지, 이슈 간 `blocks` 링크 그래프. 플러그인 훅이 보내는 이벤트를 SSE로 받아 실시간 갱신됩니다. stale 카드는 🗑 버튼으로 worktree·브랜치를 정리할 수 있습니다.

수동 실행: `npm install && npm run dashboard:build && npm run dashboard` (포트 변경 `PORT=9000`, 브라우저 자동 열기 억제 `DASHBOARD_NO_OPEN=1`). 로그는 `logs/dashboard-server.log`. localhost 전용이며 인증이 없습니다.

훅은 `/greenlight dashboard`로 띄운 서버(PID 파일 `~/.claude/greenlight/dashboard.pid`)가 살아 있을 때만 이벤트를 보내고, 아니면 바로 종료합니다. 수동 실행 서버로 이벤트를 받으려면 `DASHBOARD_INGEST_URL=http://127.0.0.1:8765/ingest`를 설정하세요.

---

## 9. 트러블슈팅

| 증상 | 원인 / 조치 |
|---|---|
| `pms-cli: 자격증명을 찾지 못함` | `/greenlight setup` 또는 `pms-cli.py config set …`. 환경변수·레거시 MCP 설정이 있으면 자동으로 옮겨옵니다 |
| `401 Unauthorized` | 토큰·API 키 만료나 오타. `/greenlight setup`으로 재등록. Easy Redmine은 REST API가 꺼져 있어도 납니다 |
| approach가 "원격 저장소와 gh 로그인을 준비"하라며 멈춤 | 표준은 PR로만 반영합니다. `git remote add origin …`, `gh auth login` 후 재실행 |
| 승인했는데 test-write가 "승인 대기"로 멈춤 | `sdlc-gate.py check <KEY> plan` 출력의 `rejected` 사유 확인 — 승인자 표에 없는 계정, SHA 오타, 승인 뒤 spec·plan 수정(재승인 필요) |
| approach가 spec을 커밋하지 않고 lint 결과를 보여 줌 | `sdlc-gate.py lint --key` 규칙 위반. `bug-section`·`repro-ac`는 버그 이슈의 재현 절차가 spec에 없는 것, `open-questions`는 intent 미결 질문에 사람의 결정 기록이 없는 것 — 이 경우 에이전트가 질문을 합니다. 본인이 답할 질문은 세션에서, 다른 승인자가 답할 질문은 이슈 코멘트로 옵니다 |
| 재오픈된 이슈에서 approach가 이전 산출물로 넘어감 | start를 다시 실행하지 않아 `supersededPrs`가 없음. `/greenlight start <KEY>`로 재오픈 모드를 거칩니다 |
| 에이전트가 "테스트 파일을 고치지 않는다"며 거부됨 | 구현 세션의 정상 동작. 테스트가 틀렸으면 사유를 남기고 `/greenlight test-write <KEY>` |
| auto 실행 시 `scriptPath must be a script path this tool returned…` | 플러그인 경로가 워킹 디렉터리에 없음. `python3 <plugin>/scripts/ensure-workflow-dir.py` 후 세션 재시작(또는 `/add-dir <출력된 dir>`) |
| auto가 "cwd 불일치"로 중단 | worktree가 아닌 곳에서 실행. 해당 worktree로 이동해 재실행 (`loop`는 자동 처리) |
| worktree에서 자격증명을 못 찾음 | 메인 레포 `.greenlight-context.json`에 `jira`(Easy Redmine은 `easyredmine`) 블록이 있는지 `config show`로 확인 |
| 이슈 생성 시 "유효한 이슈 유형" 오류 | 프로젝트가 로컬라이즈된 타입명을 씀 (예: 한국어 프로젝트는 `작업`). `create`는 프로젝트 메타를 조회해 맞추지만 직접 호출 시 주의 |
| `approach`가 요구사항 문서를 못 찾음 | 문서가 base 브랜치에 커밋되지 않았거나 description에 `Requirements:` 줄이 없음. [여러 명이 나눠 쓸 때](#여러-명이-나눠-쓸-때--설계자a--구현자b) 참고 |
| 플러그인 업데이트가 반영 안 됨 | `claude plugin marketplace update greenlight` → `claude plugin update greenlight@greenlight`(v1.1.2 전에 설치했으면 [옛 이름](#옛-이름)의 명령) → 세션 재시작 |
| `loop`가 시작부터 전체 중단 | 시스템 실패 판정(인증/gh/base). 리포트의 판정 근거를 보고 원인 해결 후 재실행 |

---

## 10. 설계 문서와 개발

이 플러그인의 설계와 개선 이력은 `tasks/`에 있습니다:

- `tasks/sdlc-alignment-design.md` — 전사 SDLC 표준 정합(v0.70.0): 등급, 산출물, 승인 확인, 역할 분리, auto·loop 재설계
- `tasks/harness-adapter-design.md` — Codex 지원(v0.71.0): 원본 하나, harness 차이, 실측 결과
- `tasks/loop-engineering-roadmap.md` — 개선 로드맵 인덱스
- `tasks/auto-workflow-design.md` — auto의 Workflow 스크립트화
- `tasks/sensor-loop-design.md` — fix 루프의 센서 루프·delta 재검증
- `tasks/loop-quarantine-design.md` — loop 격리

플러그인을 수정할 때의 컨벤션은 `CLAUDE.md`를 참고하세요.

```bash
npm test                              # 전체 (hook·스크립트·대시보드, pytest 필요) — CI가 Windows·Ubuntu에서 같은 명령을 실행
npm run test:unit                     # hook 테스트 (phase-gate, guard), 버전 동기화
npm run test:py                       # 스크립트 단위 테스트 (sdlc-gate, pms-cli, context-update …)
npm run test:dashboard                # 대시보드 테스트
claude --plugin-dir .                 # 로컬 개발용 로드
```

## License

MIT
