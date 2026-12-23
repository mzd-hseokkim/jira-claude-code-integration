# Easy Redmine 연결

API 키는 대화에 받지 않는다. 사용자가 직접 등록하게 한다.

1. 주소를 묻는다(`https://pm.example.com`, 끝 `/` 없이).
2. 아래를 안내한다. 클립보드에는 키만 남아 있어야 하므로 순서를 지키게 한다.
   1. **별도 터미널**의 프로젝트 폴더에서 아래 명령을 실행한다. 키를 물으면 멈춰 있다.
      ```bash
      printf 'API key: '; read -rs K; printf '%s' "$K" | python3 "<scripts 절대 경로>/jira-cli.py" config set --pms easyredmine "<url>" -; unset K
      ```
   2. 웹의 본인 계정 → **내 계정(My account)** → **API 접근키**의 복사 버튼을 누르고, 터미널에 붙여 넣은 뒤 Enter. 키를 새로 만들면 그 키를 쓰던 프로그램이 멈추므로 이미 있는 키를 쓴다. 읽기 전용 키로는 코멘트와 상태 변경을 할 수 없다.
3. `whoami`로 본인 이름이 나오는지 확인한다. 401·403이면 키가 틀렸거나 관리자가 REST API를 켜지 않은 것이다.
4. `projects` 목록에서 기본 프로젝트를 고르게 하고 `config project <key>`로 기록한다. 하위 프로젝트의 이슈는 검색에 나오지 않으므로 실제 일감이 있는 프로젝트를 고른다.
5. `config options`로 이 인스턴스의 유형·우선순위·상태 이름을 받는다. 아래 이름마다 대응을 제안해 한 번에 확인받고 `config map '<json>'`으로 기록한다.
   - `trackers`: `Epic`, `Story`, `Task`, `Subtask`, `Bug`
   - `priorities`: `Highest`, `High`, `Medium`, `Low`, `Lowest`
   - `statuses`: `progress`(진행 중), `review`(검토 중), `done`(완료)
6. `find --mine --limit 1`이 오류 없이 끝나는지 본다.

알려 줄 것: 대시보드는 Jira만 지원한다. 다른 사람이 질문에 답하거나 승인해야 하면 `AGENTS.md` 승인자 표에 `@계정 (easyredmine: <사용자 번호>)`를 적는다(번호는 그 사람이 `whoami`로 본다).
