#!/usr/bin/env python3
"""verify-checks.py — 프로젝트 검사 명령을 LLM 리뷰 전에 실행하고 exit code로 판정한다 (v0.74.0+).

검사 통과 여부를 LLM이 판단하지 않게 하려는 스크립트다. 언어·프레임워크를 모른다 —
명령은 프로젝트 AGENTS.md가 정한다(전사 표준 ai-kit의 "## 검사" 절, 예: `./gradlew build`).

Usage (작업 worktree에서 실행):
    python3 verify-checks.py [<project-root>] [--timeout <초>] [--require-clean] [--quick | --start | --wait | --cancel]
    --timeout 기본 540초(호출하는 Bash 도구의 10분 제한보다 먼저 끝낸다). 0이면 제한 없음.
    --quick  값싼 검사만 돌린다(v0.97.0). 구현을 기록하기 전과 verify의 전체 검사 전에 쓴다. 명령은
        AGENTS.md "## 프로젝트 정보"의 `- 빠른 검사 명령: <명령>`. 없으면 detect-lint.sh가 찾은 포맷 도구를
        base 이후 바뀐 파일에만 돌린다(도구가 "포맷이 어긋남"(exit 1)으로 끝날 때만 실패로 본다). 기본 120초.
    --start / --wait / --cancel  전체 검사를 따로 띄우고(--start), 끝나기를 기다려 결과를 받고(--wait),
        그만둔다(--cancel) (v0.97.0). verify가 검사와 수용 조건 판정을 같이 진행할 때 쓴다. 띄운 검사가
        없거나 죽었으면 --wait가 그 자리에서 직접 돌린다.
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
    --start는 {status: started, pid} (이미 통과한 트리·dirty·명령 없음이면 위 형식 그대로), --cancel은 {status: cancelled}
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import greenlight_names as gln  # noqa: E402

TAIL_LINES = 80
DEFAULT_TIMEOUT = 540
CACHE_NAME = "verify-checks-cache.json"
RUN_NAME = "verify-checks-run.json"        # --start가 띄운 검사의 pid
RESULT_NAME = "verify-checks-result.json"  # 그 검사의 결과
QUICK_TIMEOUT = 120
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
    return [f for f in files if f not in gln.CONTEXT_NAMES and not f.startswith(LOG_DIRS)]


def _read_cache(path: Path) -> dict:
    try:
        hit = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return hit if isinstance(hit, dict) else {}


def _write_cache(path: Path, **fields) -> None:
    try:
        path.write_text(json.dumps({**_read_cache(path), **fields}), encoding="utf-8")
    except OSError:
        pass


RAN = ("테스트 실행", "명령 출력", "화면", "값 비교")   # 실행해서 얻은 근거 (agents/greenlight-reviewer.md의 확인 방법)


def read_only_met(text: str) -> list[str]:
    """verification.md의 수용 조건 표에서 실행한 근거 없이 코드 읽기만으로 충족이라 한 AC."""
    out = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0].startswith("AC-") and cells[1] == "충족" \
                and "코드 읽기" in cells[2] and not any(m in cells[2] for m in RAN):
            out.append(cells[0].split()[0])
    return out


def verify_record_errors(root: Path, key: str) -> list[str]:
    """verify를 기록해도 되는 저장소 상태인지 본다 → 어긋난 이유 목록 (context-update.py가 부른다)."""
    dirty = uncommitted(root)
    if dirty is None:
        return [f"git 상태를 확인할 수 없다: {root}"]
    errors = []
    evidence = root / "work" / key / "evidence" / "verification.md"
    read_only = read_only_met(evidence.read_text(encoding="utf-8")) if evidence.is_file() else []
    if read_only:
        errors.append(f"코드 읽기만으로 충족이라 판정했다: {', '.join(read_only)}. 실행한 근거를 더하거나 미확인으로 바꾼다")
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
        base = json.loads(gln.ctx(root).read_text(encoding="utf-8")).get("baseBranch") or "main"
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


_current: subprocess.Popen | None = None   # 지금 돌리는 명령 — 종료 신호를 받으면 같이 끝낸다


def _exec(bash: str, command: str, root: Path, timeout: int) -> tuple[int | None, str, bool, int]:
    """(exit code, 출력, 시간 초과 여부, 걸린 초). 시간 초과면 프로세스 트리를 끝낸다."""
    global _current
    start = time.monotonic()
    # 시간 초과 때 자식(pnpm·vitest·테스트 컨테이너 클라이언트)까지 끝내려고 새 프로세스 그룹으로 띄운다
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    # 출력은 파일로 받는다. 파이프면 시간 초과 뒤 남은 자식이 쥐고 있는 동안 읽지 못해 출력을 버리게 된다
    with tempfile.TemporaryFile() as log:
        p = _current = subprocess.Popen([bash, "-e", "-c", command], cwd=root, stdout=log, stderr=subprocess.STDOUT, **group)
        timed_out = False
        try:
            p.wait(timeout=timeout or None)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(p)
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
        _current = None
        log.seek(0)
        stdout = log.read().decode("utf-8", errors="replace")
    return (None if timed_out else p.returncode), stdout, timed_out, round(time.monotonic() - start)


def run(root: Path, timeout: int = DEFAULT_TIMEOUT, require_clean: bool = False, dry: bool = False) -> tuple[int, dict]:
    """dry면 명령을 돌리지 않는다 — 돌리지 않고 정해지는 결과(dirty·none·같은 트리 통과)만 내고, 돌려야 하면 (0, {})."""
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
    if dry:
        return 0, {}
    returncode, stdout, timed_out, duration = _exec(bash, command, root, timeout)
    if timed_out:
        status, code = "timeout", 3
    else:
        status, code = ("pass", 0) if returncode == 0 else ("fail", 1)
    out = {"status": status, "command": command, "source": source,
           "exitCode": returncode, "durationSec": duration, **changed}
    if code:
        lines = ANSI_RE.sub("", stdout or "").splitlines()
        if timed_out:
            lines.append(f"[verify-checks] {timeout}초 안에 끝나지 않아 프로세스 트리를 종료했다")
        out["outputTail"] = "\n".join(lines[-TAIL_LINES:])
    elif key:
        # 검사 중에 파일이 바뀌었으면 다음 실행의 키와 어긋나 자연히 다시 돈다
        _write_cache(key[1], tree=key[0], command=command, durationSec=duration)
    return code, out


# ---------------------------------------------------------------- 빠른 검사

FORMAT_EXTS = {"ruff": (".py", ".pyi")}   # 그 밖의 도구(prettier)는 모르는 파일을 스스로 건너뛴다
FORMAT_FLAGS = {"prettier": "--ignore-unknown"}


def find_quick(agents_md: str) -> str | None:
    m = re.search(r"^[ \t]*[-*][ \t]*빠른 검사 명령[^:\n]*:[ \t]*(.+)$", section(agents_md, "프로젝트 정보"), re.M)
    if not m:
        return None
    value = m.group(1).strip()
    code = re.search(r"`([^`\n]+)`", value)
    if value.startswith("("):
        return None
    return (code.group(1) if code else value).strip() or None


def changed_files(root: Path) -> list[str]:
    """base 이후 바뀐 파일(커밋·작업 트리·새 파일) 중 지금 있는 것."""
    try:
        base = json.loads(gln.ctx(root).read_text(encoding="utf-8")).get("baseBranch") or "main"
    except (OSError, ValueError):
        base = "main"
    fork = next((m for ref in (f"origin/{base}", base) if (m := _git(root, "merge-base", ref, "HEAD"))), None)
    if not fork:
        return []
    names = (_git(root, "-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", fork) or "").splitlines()
    names += (_git(root, "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return sorted({f for f in names if (root / f).is_file() and f not in gln.CONTEXT_NAMES})


def quick_commands(root: Path, bash: str) -> list[str]:
    """선언된 포맷 도구를 바뀐 파일에만 돌리는 명령들."""
    import shlex
    script = Path(__file__).resolve().parent / "detect-lint.sh"
    try:
        found = subprocess.run([bash, script.as_posix(), root.as_posix()], capture_output=True, text=True,
                               encoding="utf-8", errors="replace").stdout
    except OSError:
        return []
    files = changed_files(root)
    out = []
    for line in found.splitlines():
        kind, _, rest = line.partition(" ")
        name, _, prefix = rest.strip().partition(" ")
        mine = [f for f in files if f.endswith(FORMAT_EXTS.get(name, ("",)))]
        if kind != "FORMAT" or not prefix or not mine:
            continue
        for i in range(0, len(mine), 100):   # 명령 줄 길이 제한
            out.append(" ".join([prefix, FORMAT_FLAGS.get(name, ""), *map(shlex.quote, mine[i:i + 100])]))
    return out


def run_quick(root: Path, timeout: int = QUICK_TIMEOUT) -> tuple[int, dict]:
    agents = root / "AGENTS.md"
    declared = find_quick(agents.read_text(encoding="utf-8")) if agents.is_file() else None
    bash = shutil.which("bash")
    if not bash:
        return 2, {"status": "none", "command": None}
    commands = [declared] if declared else quick_commands(root, bash)
    if not commands:
        return 2, {"status": "none", "command": None}
    label = declared or "포맷 확인 (바뀐 파일)"
    key = tree_key(root)
    if key and (_read_cache(key[1]).get("quick") or {}) == {"tree": key[0], "command": label}:
        return 0, {"status": "pass", "command": label, "exitCode": 0, "durationSec": 0, "cached": True}
    start = time.monotonic()
    for command in commands:
        left = max(1, timeout - round(time.monotonic() - start))
        code, stdout, timed_out, _ = _exec(bash, command, root, left)
        # 선언한 명령은 0이 아니면 실패. 찾아낸 포맷 도구는 "어긋난 파일 있음"(1)만 실패로 본다 — 그 밖은 도구를 못 돌린 것
        if timed_out or (code != 0 and (declared or code == 1)):
            lines = ANSI_RE.sub("", stdout or "").splitlines()[-TAIL_LINES:]
            return 1, {"status": "timeout" if timed_out else "fail", "command": command if declared else command.split(" -- ")[0][:200],
                       "exitCode": code, "durationSec": round(time.monotonic() - start), "outputTail": "\n".join(lines)}
    if key:
        _write_cache(key[1], quick={"tree": key[0], "command": label})
    return 0, {"status": "pass", "command": label, "exitCode": 0, "durationSec": round(time.monotonic() - start)}


# ---------------------------------------------------------------- 따로 띄운 검사

def pid_alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes   # Windows의 os.kill(pid, 0)은 확인이 아니라 Ctrl+C를 보낸다
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.get_last_error() == 5
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259   # STILL_ACTIVE


def _state(root: Path) -> tuple[Path, Path] | None:
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    return (Path(git_dir) / RUN_NAME, Path(git_dir) / RESULT_NAME) if git_dir else None


def _running(run_file: Path) -> int | None:
    pid = _read_cache(run_file).get("pid")
    return pid if isinstance(pid, int) and pid_alive(pid) else None


def start(root: Path, timeout: int, require_clean: bool) -> tuple[int, dict]:
    """전체 검사를 따로 띄운다. 돌릴 것이 없으면(dirty·명령 없음·이미 통과한 트리) 그 결과를 바로 낸다."""
    state = _state(root)
    if not state:
        return run(root, timeout, require_clean)
    run_file, result_file = state
    pid = _running(run_file)
    if pid and timeout and time.time() - (_read_cache(run_file).get("at") or 0) > timeout + 120:
        cancel(root)   # 제한 시간을 넘기고도 남은 실행(절전 뒤 등)은 이어받지 않고 새로 띄운다
        pid = None
    if pid:
        return 0, {"status": "started", "pid": pid}
    code, out = run(root, timeout, require_clean, dry=True)
    if out:
        return code, out
    result_file.unlink(missing_ok=True)
    args = [sys.executable, str(Path(__file__).resolve()), str(root), "--timeout", str(timeout), "--result", str(result_file)]
    io = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:   # 부른 셸이 끝날 때 같이 끝나지 않게 한다
            p = subprocess.Popen(args, cwd=root, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **io)
        except OSError:
            p = subprocess.Popen(args, cwd=root, creationflags=flags, **io)
    else:
        p = subprocess.Popen(args, cwd=root, start_new_session=True, **io)
    run_file.write_text(json.dumps({"pid": p.pid, "at": time.time()}), encoding="utf-8")
    return 0, {"status": "started", "pid": p.pid}


def wait(root: Path, timeout: int, require_clean: bool) -> tuple[int, dict]:
    state = _state(root)
    if not state:
        return run(root, timeout, require_clean)
    run_file, result_file = state
    deadline = time.monotonic() + timeout + 60
    while time.monotonic() < deadline:
        alive = _running(run_file)
        if result_file.is_file():
            hit = _read_cache(result_file)
            if "code" in hit:
                run_file.unlink(missing_ok=True)
                result_file.unlink(missing_ok=True)
                return hit["code"], hit["out"]
        if not alive:   # 띄운 적이 없거나 결과 없이 죽었다
            run_file.unlink(missing_ok=True)
            return run(root, timeout, require_clean)
        time.sleep(2)
    cancel(root)
    return 3, {"status": "timeout", "command": None, "source": None, "exitCode": None, "durationSec": timeout,
               "outputTail": "[verify-checks] 따로 띄운 검사가 끝나지 않아 종료했다"}


def cancel(root: Path) -> tuple[int, dict]:
    state = _state(root)
    if state:
        pid = _running(state[0])
        if pid and os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
        elif pid:
            os.kill(pid, signal.SIGTERM)   # 받은 쪽이 자기가 띄운 명령까지 끝낸다 (main)
        for f in state:
            f.unlink(missing_ok=True)
    return 0, {"status": "cancelled"}


def main(argv: list[str]) -> int:
    if "--timeout" in argv:
        i = argv.index("--timeout")
        timeout = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    else:
        timeout = None
    result = None
    if "--result" in argv:   # --start가 띄운 실행 — 결과를 파일로도 남긴다
        i = argv.index("--result")
        result = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
        if os.name != "nt":
            signal.signal(signal.SIGTERM, lambda *_: (_current and _kill_tree(_current), os._exit(1)))
    flags = {a for a in argv if a.startswith("--")}
    argv = [a for a in argv if a not in flags]
    root = Path(argv[0] if argv else ".").resolve()
    clean = "--require-clean" in flags
    if "--quick" in flags:
        code, out = run_quick(root, timeout or QUICK_TIMEOUT)
    elif "--cancel" in flags:
        code, out = cancel(root)
    elif "--start" in flags:
        code, out = start(root, timeout or DEFAULT_TIMEOUT, clean)
    elif "--wait" in flags:
        code, out = wait(root, timeout or DEFAULT_TIMEOUT, clean)
    else:
        code, out = run(root, DEFAULT_TIMEOUT if timeout is None else timeout, clean)
    if result:
        tmp = result.with_suffix(".tmp")
        tmp.write_text(json.dumps({"code": code, "out": out}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, result)
    print(json.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.exit(main(sys.argv[1:]))
