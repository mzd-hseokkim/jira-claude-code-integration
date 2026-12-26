---
name: greenlight-refine
description: "Harvest the questions only a human can answer for L2/L3 issues before execution — reads the issue, attachments and requirement docs, records questions, asks them in one batch (session) or as a Jira comment, and pulls Jira answers. Writes no artifacts. Triggers: greenlight refine; 사전 질문, 질문 미리 받기, 실행 전 질문."
user-invocable: false
argument-hint: "[TASK-ID...] [--pull]"
allowed-tools:
  - Read
  - Bash
  - Glob
  - Grep
  - Agent
  - AskUserQuestion
---

# greenlight-refine: 실행 전 질문 수확

**공용 규약**: `skills/_shared/conventions.md`를 먼저 Read한다 — 언어, TASK-ID 감지, harness 차이 (한국어 출력, Jira 코멘트 제목은 영어).

## Overview

approach가 산출물을 쓰기 전에 고르던 질문(approach Step 1~2.5-1)만 떼어 실행 전에 돈다. 여러 이슈의 질문을 모아 한 번에 받으면 auto가 approach에서 답을 기다리며 멈추지 않는다. 산출물·커밋·push·PR은 만들지 않는다. 이슈마다 자기 worktree context와 자기 Jira 이슈에만 쓰므로 병렬로 돌려도 된다.

| 대상 | 조건 |
|---|---|
| 인자로 준 이슈 | worktree가 있고 등급이 L2·L3 |
| 인자 없음 | aggregate 큐에서 L2·L3이고 `approach`가 기록되지 않았고 worktree context에 `refinedAt`도 `questions`도 없는 태스크 |

`--pull`이면 새 질문을 뽑지 않고 Step 4(Jira 답 반영)만 한다.

auto는 답 없는 질문이 남은 이슈를 실행하지 않는다(`auto-run.py begin`). 답이 다 모이면 approach는 같은 것을 다시 묻지 않고 답을 spec "결정 사항"에 옮긴다. 산출물을 쓰다가 새로 드러난 것만 더 묻는다.

## Step 1: 대상과 스크립트

1. 대상 이슈마다 worktree context(`<worktreePath>/.greenlight-context.json`)를 Read해 `level`·`completedSteps`·`questions`·`refinedAt`을 본다. 등급이 없으면 빼고 "등급 확정 대기"로 알린다(`/greenlight start` 또는 `loop prep`). L1은 뺀다.
2. `skills/_shared/script-lookup.md`의 Batch Lookup으로 `pms-cli.py context-update.py`를 해석한다.
3. 답할 곳(`via`)을 이슈마다 정한다. 답할 사람은 approach Step 5-2의 승인자다(L3 intent·spec은 제품 책임자, 그 밖은 작업 담당자 — 위험 신호가 있으면 기술 책임자). 그 사람이 지금 gh 계정(`gh api user -q .login`)이고 대화 세션이면 `session`, 아니면 `jira`. 무인 실행(`GREENLIGHT_HEADLESS=1`)이면 모두 `jira`로 하고 `AskUserQuestion`을 부르지 않는다.

## Step 2: 질문 고르기 (이슈마다, 병렬)

대상이 2건 이상이면 이슈마다 sub-agent(Agent 도구, general-purpose)로 나눠 동시에 돌린다(최대 4개씩). 프롬프트에 KEY, worktree 경로, 스크립트 절대 경로, `via`를 주고, 결과로 기록한 질문 id 목록만 받는다. 1건이면 직접 한다.

1. approach Step 1(Cache-First Fetch), Step 1.5(첨부), Step 2(요구사항 문서와 공통 문서)를 그대로 한다 — `skills/greenlight-approach/SKILL.md`를 Read한다. 산출물은 쓰지 않는다.
2. approach Step 2.5-1 "고르기" 기준으로 질문을 고른다. 이슈당 최대 6건(실행을 막지 않는 사전 질문이라 상한이 넉넉하다). 요구사항 문서에 미결로 올라 있는 질문(P1/P2/[CONFLICT])은 빠짐없이 옮긴다. 없으면 0건이다 — 질문을 만들어 내지 않는다.
3. 질문마다 `class`·`classReason`을 붙인다(`skills/_shared/question-class.md`).
4. 기록한다. 질문이 0건이면 `--questions`를 빼고 `refinedAt`만 남긴다. 이 기록이 있어야 다음 loop가 같은 이슈를 다시 읽지 않는다.
   ```bash
   python3 "$CTX_UPDATE_PY" <KEY> - - "<worktree>/.greenlight-context.json" --patch '{"refinedAt":true}' --questions '[{"artifact":"<intent|spec|plan>","origin":"refine","class":"<blocking|defaultable>","classReason":"<한 줄>","text":"<질문>","via":"<session|jira>","options":[{"label":"<선택지>","effect":"<고르면 달라지는 것>"}]}]'
   ```

## Step 3: 묻기

**`session` 질문**: 모든 이슈의 질문을 모아 `AskUserQuestion`으로 묻는다(호출당 4문항, 질문 앞에 `[<KEY>]`, 끝에 `(<class>)`, 첫 선택지가 제안). 답마다 기록한다:
```bash
python3 "$CTX_UPDATE_PY" <KEY> - - "<worktree>/.greenlight-context.json" --questions '{"id":"<Q-NN>","answer":{"choice":"<고른 선택지>","note":"<덧붙인 말>","source":"session"}}'
```
사용자가 "다른 사람이 답해야 한다"고 하면 그 질문의 `via`를 `jira`로 바꾸고 아래로 넘긴다.

**`jira` 질문**: 이슈마다 아래 명령으로 올린다. 질문 목록, 답하는 형식, 답할 사람이 든 코멘트 `## Questions Pending` 하나를 남기고 URL을 질문에 기록한다. 이미 올린 질문은 건너뛴다.
```bash
python3 "$PMS_CLI_PY" answers ask <KEY> --ctx "<worktree>/.greenlight-context.json"
```

## Step 4: Jira 답 반영

`jira` 질문이 있는 이슈마다:
```bash
python3 "$PMS_CLI_PY" answers pull <KEY> --ctx "<worktree>/.greenlight-context.json"
```
출력 `all_answered`·`open`·`applied`·`delegated`·`ignored`를 그대로 요약에 옮긴다. 작업 담당자 본인의 답은 승인자 표 없이 반영된다. 다른 사람의 답이 `ignored`에 "승인자 표에 Jira 계정이 적힌 사람도 아니다"로 남았으면, AGENTS.md "## 승인자" 표의 그 사람 계정 옆에 `(jira: <accountId>)`를 적어 base 브랜치에 머지하라고 안내한다.

## Step 5: 요약

```
🧭 Refine — <N>개 이슈
| KEY | 등급 | 질문 | 답 | 답할 곳 | 상태 |
|---|---|---|---|---|---|
| <KEY> | L2 | 4 (blocking 2) | 4 | 세션 | ✅ Ready |
| <KEY> | L3 | 5 (blocking 3) | 1 | Jira @po-kim | ⏸ 답변 대기 |
| <KEY> | L2 | 0 | — | — | ✅ Ready |

Ready 이슈는 `/greenlight auto <KEY>`(또는 `loop`)로 시작하면 approach가 답을 spec에 반영합니다.
Jira 답이 달리면 `/greenlight refine --pull`로 반영합니다(auto도 시작할 때 반영합니다).
```
