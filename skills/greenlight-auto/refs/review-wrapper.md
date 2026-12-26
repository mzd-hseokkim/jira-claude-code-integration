# Verify Wrapper 설계 근거

> greenlight-auto의 verify 단계 wrapper 설계와 검증 미통과 처리에 대한 배경 설명.

## Wrapper subagent_type을 `general-purpose`로 두는 이유

verify wrapper를 `greenlight:greenlight-reviewer`로 두면 inner verifier와 2단 nesting이 생겨 부팅이 두 번 든다. wrapper는 `general-purpose`로 두고 `[verify-self-mode]` 마커로 `greenlight-verify` Skill이 wrapper 안에서 `agents/greenlight-reviewer.md`의 절차를 직접 수행하게 한다. wrapper 자체가 test-write·impl과 분리된 새 컨텍스트이므로 검증 세션 분리(SD-COM-VER-003)는 충족된다.

## 검증 미통과 처리

검증을 통과하지 못하면 미충족이 몇 건이든 수정으로 넘긴다(v0.99.0). 무인 실행에서 수정을 건너뛰고 끝내면 사람이 알아챌 때까지 작업이 서 있다.

- plan·spec이 적어 둔 테스트가 없다는 항목(`missingTests`)은 수정 세션이 쓸 수 없으므로 테스트 작성 세션이 먼저 더한다. 수정 중 올라온 테스트 이견도 구현 단계처럼 테스트 작성 세션이 먼저 판정한다.
- 수정은 최대 2회다. 그 뒤에도 미통과이거나 수정이 검사로 수렴하지 않으면 `auto-run.py`가 남은 항목을 질문으로 올린다("한 번 더 고친다 / 직접 본다"). 통과했지만 경고가 남아도 질문으로 올린다("고친다 / 그대로 둔다").
- `issueResolved: unresolved`(설계가 이슈 기대 동작과 어긋남)는 구현 수정으로 메울 수 없어 수정 없이 바로 같은 질문이 된다.

분기 판정은 `scripts/auto.workflow.js`가 JS로 한다. 신호는 verify sub-agent가 schema 강제 StructuredOutput으로 반환하는 `metrics`에서 읽으므로 파싱 실패 경로가 없다. `verification.md` 맨 위 `<!-- verify-metrics -->` 블록은 사람·대시보드용 기록이다.

구버전(v0.69 이하)은 approach Implementation Plan 매칭률 70%를 썼다. 판정 단위가 수용 조건으로 바뀌면서 매칭률은 폐지했다.
