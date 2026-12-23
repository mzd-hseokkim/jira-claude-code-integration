# Issue Key Mode: Step 1-B Detailed Procedure

Step 0에서 이슈 키를 추출한 후 이 절차를 따른다.

## 1-B-1. 부모 이슈 조회

```bash
python3 "<scripts>/jira-cli.py" get <ISSUE-KEY>
```

출력의 `issuetype`·`summary`를 확인하여 사용자에게 표시.

## 1-B-2. 하위작업 조회

```bash
python3 "<scripts>/jira-cli.py" find --parent <ISSUE-KEY> --open --limit 50
```

하위작업이 없으면 사용자에게 알리고 종료.

## 1-B-3. 의존성 분석 및 착수 가능 작업 선별

`python3 "<scripts>/jira-cli.py" children <ISSUE-KEY>`를 1회 실행해 하위작업마다 `blockers[{key, done}]`를 본다:

- 볼 권한이 없는 하위작업이 있다는 오류면(Easy Redmine) 그 이슈들을 사용자에게 알리고, 1-B-2의 하위작업마다 `get <KEY> --fields issuelinks`로 `is blocked by`를 본다
- `done`이 `false`인 블로커가 있으면 해당 작업은 **blocked**로 분류
- 블로커가 없거나 모든 블로커가 완료된 작업만 **착수 가능**으로 선별

결과를 사용자에게 표시:

```
📋 <ISSUE-KEY>: <부모 이슈 요약>

하위작업 <전체 N>건 중 착수 가능 <M>건:

| # | Key | Summary | Priority | Status | Blocked By |
|---|-----|---------|----------|--------|------------|
| 1 | PROJ-201 | 로그인 API 구현 | High | To Do | - |
| 2 | PROJ-202 | UI 컴포넌트 작성 | High | To Do | - |
| - | PROJ-203 | 통합 테스트 | Medium | To Do | PROJ-201, PROJ-202 (미완료) |
```

착수 가능한 작업이 없으면 사용자에게 알리고 종료.
착수 가능한 작업 목록을 Step 2로 전달. → Step 2로 진행.
