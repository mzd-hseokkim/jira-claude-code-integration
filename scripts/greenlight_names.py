"""플러그인 이름이 jira-integration에서 greenlight로 바뀌었다(v1.0.0). 옛 이름의 파일과 환경 변수는 계속 쓴다.

옛 파일이 있으면 옮기지 않고 그 파일을 읽고 쓴다 — 옛 버전과 같이 쓰거나 되돌려도 작업 기록이 갈라지지 않게.
JS 쪽 같은 코드: names.js
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

CONTEXT = ".greenlight-context.json"
OLD_CONTEXT = ".jira-context.json"
CONTEXT_NAMES = (CONTEXT, OLD_CONTEXT)
CREDENTIALS = ".greenlight-credentials.json"   # API 키만 둔다. 에이전트가 읽는 context에서 분리했다 (v1.1.0)


def resolve(path: str) -> str:
    """context 경로의 이름을 실제로 있는 쪽으로 바꾼다. 둘 다 있거나 둘 다 없으면 받은 그대로."""
    head, name = os.path.split(str(path))
    if name in CONTEXT_NAMES and not os.path.exists(path):
        other = os.path.join(head, CONTEXT_NAMES[1 - CONTEXT_NAMES.index(name)])
        if os.path.exists(other):
            return other
    return str(path)


def ctx(folder) -> Path:
    """폴더의 context 경로. 새 이름, 옛 이름, (없으면) 새 이름 순."""
    return Path(resolve(os.path.join(str(folder), CONTEXT)))


def headless() -> bool:
    return "1" in (os.environ.get("GREENLIGHT_HEADLESS"), os.environ.get("JIRA_TASK_HEADLESS"))


HEADLESS_ENV = {"GREENLIGHT_HEADLESS": "1", "JIRA_TASK_HEADLESS": "1"}


def keep_untracked(path: str) -> None:
    """context·키 파일이 git에 올라가지 않게 한다. 옛 이름만 .gitignore에 있는 저장소가 많다.

    저장소의 .gitignore는 고치지 않고 이 컴퓨터의 info/exclude(모든 worktree가 같이 쓴다)에 적는다.
    """
    folder, name = os.path.split(os.path.abspath(path))
    git = lambda *a: subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    try:
        if git("check-ignore", "-q", name).returncode != 1:   # 0: 이미 무시, 128: git 밖
            return
        common = git("rev-parse", "--git-common-dir").stdout.strip()
        if not common:
            return
        info = os.path.join(folder, common, "info")
        os.makedirs(info, exist_ok=True)
        with open(os.path.join(info, "exclude"), "a", encoding="utf-8") as f:
            f.write(f"\n{name}\n")
    except (OSError, subprocess.SubprocessError):
        pass
