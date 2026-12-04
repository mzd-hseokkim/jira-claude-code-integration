# 이슈 해결 게이트 개선 계획 (CLAR-706 재오픈 후속)

근거: `docs/reports/clar-706-reopen-analysis.md`. 브랜치 `improve/issue-resolution-gates`, 단계마다 커밋·버전 bump.

## 리포트와 달리 정한 것

- P6 승인 게이트는 "열린 PR만 본다"로 고치지 않는다. `done`·`loop sync`는 머지된 PR을 찾아야 한다. 재오픈 때 start가 옛 PR 번호를 context `supersededPrs`에 기록하고, `fetch_pr`는 그 PR을 빼고 고른다(열린 PR 우선, 없으면 최신). 재오픈 직후 `loop sync`가 옛 머지 PR을 보고 이슈를 다시 Done으로 닫던 문제도 같이 막힌다.
- 재오픈 감지는 Jira changelog가 아니라 GitHub 사실(같은 브랜치의 머지·닫힌 PR)로 한다. `sdlc-gate.py prior-prs`.
- 버그 절은 표준 spec 양식에 이미 있다. 템플릿은 고치지 않고 lint로 강제한다.
- 재현 조건 필수 범위: issuetype `버그`/`Bug`. 의미 판단("재현 절차에 없는 사전 조건을 붙였는가")은 lint가 아니라 승인 요청 "재현 결과" 줄과 검증자가 맡는다.
- 외부 가정 관찰(P3)은 에이전트가 할 수 없으면 사람에게 묻는 질문(5-a)으로 처리한다.

## 단계

1. **재오픈 (0.80.0)** — `sdlc-gate.py`: `fetch_pr` 선택 규칙, `prior-prs` 명령. start Step 0.5 재오픈 모드(`supersededPrs`·`reopen` 기록, `git fetch --prune`, `## Reopened` 코멘트와 원인 분류). approach: 재오픈이면 intent부터 다시 쓰고 문제 절에 1차 실패 원인. `jira-context-update.py` 오염 키에 추가. 테스트.
2. **lint (0.81.0)** — `lint --key <KEY>`: 버그 이슈면 spec "버그" 절과 재현 수용 조건(AC-01, 표시 `[재현]`) 필수. intent 미결 질문이 있는데 spec 결정 사항이 비었거나 형식이 틀리면 실패. approach Step 4가 `--key`로 호출. 테스트.
3. **검증 (0.82.0)** — verify·reviewer: 이슈 원문(재현·기대 동작, 재오픈 코멘트) 입력, "이슈 해결" 판정 분리(해결/미해결/미확인), 머리말 규칙, `issueResolved` 메트릭. review-log에 `issueResolved`·`reopened`, `analyze-review-log.py` 집계. auto 완료 요약 첫 줄(P7).
4. **승인 요청 (0.83.0)** — approach: 승인 요청에 "재현 결과" 줄, 기대 결과↔AC 대응 누락은 "결정할 것" 맨 앞, 외부 가정 관찰 또는 5-a 질문. test-write: 미확인 가정을 꾸민 테스트 표시.

## 확인

- 재오픈 직후(머지된 PR만, `supersededPrs` 기록) `check <KEY> intent` → PR 없음(exit 2), `pr-state` → `none`.
- CLAR-706 1차 spec 형태(버그 절 없음, 결정 사항 없음, intent 미결 질문 3건)를 lint에 넣으면 exit 1.
