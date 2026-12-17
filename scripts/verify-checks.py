#!/usr/bin/env python3
"""verify-checks.py — 프로젝트 검사 명령을 LLM 리뷰 전에 실행하고 exit code로 판정한다 (v0.74.0+).

검사 통과 여부를 LLM이 판단하지 않게 하려는 스크립트다. 언어·프레임워크를 모른다 —
명령은 프로젝트 AGENTS.md가 정한다(전사 표준 ai-kit의 "## 검사" 절, 예: `./gradlew build`).

Usage (작업 worktree에서 실행):
    python3 verify-checks.py [<project-root>] [--timeout <초>]
    --timeout 기본 540초(호출하는 Bash 도구의 10분 제한보다 먼저 끝낸다). 0이면 제한 없음.
    --require-clean  커밋하지 않은 파일이 있으면 명령을 돌리지 않고 `dirty`로 끝낸다(v0.94.0, verify 단계용).
        작업 트리에서 통과해도 PR에는 그 파일이 없기 때문이다. 증거(work/*/evidence/)와 로그 폴더는 뺀다.

명령 출처 (앞의 것이 우선):
    1. AGENTS.md "## 프로젝트 정보"의 `- 검사 명령(위와 다를 때): <명령>` (괄호로 감싼 안내문이면 무시)
    2. AGENTS.md "## 검사" 절의 첫 코드 블록 (여러 줄이면 bash -e로 한 번에 실행)
    3. 코드 블록이 없으면 그 절에서 "`<명령>`을/를 실행" 또는 "`<명령>`이/가 통과" 문장의 첫 명령

결과 재사용: 통과하면 작업 트리 내용(커밋 안 한 변경·추적 안 된 파일 포함, .gitignore 제외)의
    tree 해시와 명령을 worktree의 git 디렉터리 `verify-checks-cache.json`에 남긴다. 다음 실행에서
    둘이 같으면 다시 돌리지 않고 그 결과를 낸다(`cached: true`). 통과만 남기고, 실패는 매번 다시 돌린다.

Output: JSON 한 줄
    {status: pass|fail|none|timeout|dirty, command, source, exitCode, durationSec, cached?, outputTail}
    baseCommand는 작업 브랜치가 검사 명령을 바꿨을 때만 base 브랜치의 명령(없었으면 null)을 담는다(v0.94.0).
    outputTail은 실패·시간 초과일 때만 출력 마지막 80줄.
Exit:   0 통과 / 1 실패(dirty 포함) / 2 명령 없음(AGENTS.md나 코드 블록이 없음) / 3 시간 초과(프로세스 트리를 끝냄)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TAIL_LINES = 80
DEFAULT_TIMEOUT = 540
CACHE_NAME = "verify-checks-cache.json"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def section(agents_md: str, title: str) -> str:
    # 다음 ## 제목에서 끝낸다. "# "는 코드 블록 안 셸 주석과 구분할 수 없어 끝으로 보지 않는다.
    m = re.search(rf"^##[ \t]+{title}[ \t]*$(.*?)(?=^##[ \t]|\Z)", agents_md, re.M | re.S)
    return m.group(1) if m else ""


def find_command(agents_md: str) -> tuple[str, str] | None:
    """(명령, 출처) 또는 None."""
    info = section(agents_md, "프로젝트 정보")
    m = re.search(r"^[ \t]*[-*][ \t]*검사 명령[^:\n]*:[ \t]*(.+)$", info, re.M)
    if m:
        value = m.group(1).strip()
        code = re.search(r"`([^`\n]+)`", value)
        if code and not value.startswith("("):
            value = code.group(1).strip()
        if value and not (value.startswith("(") and value.endswith(")")):
            return value, "AGENTS.md 프로젝트 정보"
    checks = section(agents_md, "검사")
    m = re.search(r"^```[^\n]*\n(.*?)^```", checks, re.M | re.S)
    if m:
        lines = [x for x in m.group(1).splitlines() if x.strip() and not x.lstrip().startswith("#")]
        if lines:
            return "\n".join(lines), "AGENTS.md 검사"
    m = re.search(r"`([^`\n]+)`(?:[을를][ \t]*실행|[이가][ \t]*통과)", checks)
    if m:
        return m.group(1).strip(), "AGENTS.md 검사"
    return None


def _git(root: Path, *args: str, env: dict | None = None) -> str | None:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    except OSError:
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def tree_key(root: Path) -> tuple[str, Path] | None:
    """(작업 트리 내용의 tree 해시, 캐시 파일 경로). git 저장소가 아니면 None.

    실제 index는 건드리지 않는다 — 복사본 index에 `add -A`를 하고 write-tree한다."""
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    if not git_dir:
        return None
    index = Path(git_dir) / "index"
    fd, tmp = tempfile.mkstemp(prefix="verify-checks-index-")
    os.close(fd)
    try:
        if index.is_file():
            shutil.copyfile(index, tmp)
        else:
            os.unlink(tmp)
        env = {**os.environ, "GIT_INDEX_FILE": tmp}
        if _git(root, "add", "-A", "--", ":/", env=env) is None:
            return None
        tree = _git(root, "write-tree", env=env)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return (tree, Path(git_dir) / CACHE_NAME) if tree else None


# 검증 중에 생기거나 PR에 올리지 않는 파일 (메인 레포에서 worktree 없이 작업하면 로그가 같은 트리에 생긴다)
LOG_DIRS = ("docs/run-log/", "docs/review-log/")
EVIDENCE_RE = re.compile(r"^work/[^/]+/evidence/")


def uncommitted(root: Path) -> list[str] | None:
    """커밋하지 않은 파일(추적 안 된 파일 포함, .gitignore·로그 제외). git을 쓸 수 없으면 None."""
    changed = _git(root, "-c", "core.quotepath=off", "diff", "--name-only", "HEAD")
    new = _git(root, "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard")
    if changed is None or new is None:
        return None
    files = sorted({*changed.splitlines(), *new.splitlines()})
    return [f for f in files if f != ".jira-context.json" and not f.startswith(LOG_DIRS)]


def _read_cache(path: Path) -> dict:
    try:
        hit = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return hit if isinstance(hit, dict) else {}


def verify_record_errors(root: Path, key: str) -> list[str]:
    """verify를 기록해도 되는 저장소 상태인지 본다 → 어긋난 이유 목록 (jira-context-update.py가 부른다)."""
    dirty = uncommitted(root)
    if dirty is None:
        return [f"git 상태를 확인할 수 없다: {root}"]
    errors = []
    if dirty:
        errors.append(f"커밋하지 않은 파일: {', '.join(dirty[:5])}")
    branch = _git(root, "branch", "--show-current")
    if branch and _git(root, "remote", "get-url", "origin"):
        if _git(root, "rev-parse", "HEAD") != _git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}"):
            errors.append(f"HEAD가 origin/{branch}와 다르다. push한 뒤 기록한다")
    agents = root / "AGENTS.md"
    found = find_command(agents.read_text(encoding="utf-8")) if agents.is_file() else None
    if found:
        now = tree_key(root)
        hit = _read_cache(now[1]) if now else {}
        changed = None
        if now and hit.get("tree") and hit.get("command") == found[0]:
            changed = _git(root, "-c", "core.quotepath=off", "diff", "--name-only", hit["tree"], now[0])
        # 검사 뒤에 이 작업의 증거(work/<KEY>/)만 더해졌으면 같은 코드로 본다
        if changed is None or any(not f.startswith((f"work/{key}/", *LOG_DIRS)) for f in changed.splitlines()):
            errors.append(f"지금 코드로 검사 명령({found[0].splitlines()[0]})을 통과한 기록이 없다. verify-checks.py를 다시 실행한다")
    return errors


def base_command(root: Path, command: str) -> dict:
    """작업 브랜치가 검사 명령을 바꿨으면 {"baseCommand": 원래 명령 | None}. 같거나 base를 모르면 {}."""
    try:
        base = json.loads((root / ".jira-context.json").read_text(encoding="utf-8")).get("baseBranch") or "main"
    except (OSError, ValueError):
        return {}
    for ref in (f"origin/{base}", base):
        if _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
            found = find_command(_git(root, "show", f"{ref}:AGENTS.md") or "")
            before = found[0] if found else None
            return {} if before == command else {"baseCommand": before}
    return {}


def _kill_tree(p: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run(root: Path, timeout: int = DEFAULT_TIMEOUT, require_clean: bool = False) -> tuple[int, dict]:
    if require_clean:
        dirty = [f for f in uncommitted(root) or [] if not EVIDENCE_RE.match(f)]
        if dirty:
            return 1, {"status": "dirty", "command": None, "source": None, "exitCode": None, "durationSec": 0,
                       "outputTail": "\n".join(f"커밋하지 않은 파일: {f}" for f in dirty[:TAIL_LINES])}
    agents = root / "AGENTS.md"
    found = find_command(agents.read_text(encoding="utf-8")) if agents.is_file() else None
    if not found:
        return 2, {"status": "none", "command": None, "source": None}
    command, source = found
    changed = base_command(root, command)
    key = tree_key(root)
    if key:
        hit = _read_cache(key[1])
        if hit.get("tree") == key[0] and hit.get("command") == command:
            return 0, {"status": "pass", "command": command, "source": source, "exitCode": 0,
                       "durationSec": hit.get("durationSec"), "cached": True, **changed}
    # Windows에서 리스트 인자 "bash"는 PATH보다 System32(WSL bash)를 먼저 찾는다 — PATH의 git-bash를 쓴다
    bash = shutil.which("bash")
    if not bash:
        return 1, {"status": "fail", "command": command, "source": source, "exitCode": None,
                   "durationSec": 0, "outputTail": "bash를 찾을 수 없다 (실행 환경 문제)"}
    start = time.monotonic()
    # 시간 초과 때 자식(pnpm·vitest·테스트 컨테이너 클라이언트)까지 끝내려고 새 프로세스 그룹으로 띄운다
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen([bash, "-e", "-c", command], cwd=root, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **group)
    timed_out = False
    try:
        stdout, _ = p.communicate(timeout=timeout or None)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(p)
        try:
            stdout, _ = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            stdout = ""
    duration = round(time.monotonic() - start)
    if timed_out:
        status, code = "timeout", 3
    else:
        status, code = ("pass", 0) if p.returncode == 0 else ("fail", 1)
    out = {"status": status, "command": command, "source": source,
           "exitCode": None if timed_out else p.returncode, "durationSec": duration, **changed}
    if code:
        lines = ANSI_RE.sub("", stdout or "").splitlines()
        if timed_out:
            lines.append(f"[verify-checks] {timeout}초 안에 끝나지 않아 프로세스 트리를 종료했다")
        out["outputTail"] = "\n".join(lines[-TAIL_LINES:])
    elif key:
        try:  # 검사 중에 파일이 바뀌었으면 다음 실행의 키와 어긋나 자연히 다시 돈다
            key[1].write_text(json.dumps({"tree": key[0], "command": command, "durationSec": duration}),
                              encoding="utf-8")
        except OSError:
            pass
    return code, out


def main(argv: list[str]) -> int:
    timeout = DEFAULT_TIMEOUT
    if "--timeout" in argv:
        i = argv.index("--timeout")
        timeout = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    require_clean = "--require-clean" in argv
    argv = [a for a in argv if a != "--require-clean"]
    code, out = run(Path(argv[0] if argv else ".").resolve(), timeout, require_clean)
    print(json.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.exit(main(sys.argv[1:]))
