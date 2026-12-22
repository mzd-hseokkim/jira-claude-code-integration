"""tests/test_verify_checks.py — verify-checks.py 단위 테스트 (임시 디렉터리에 AGENTS.md를 두고 실행)

실행: python -m unittest tests.test_verify_checks
"""

import importlib.util
import json
import os
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("verify_checks", REPO_ROOT / "scripts" / "verify-checks.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)  # type: ignore[union-attr]

# 전사 표준 java-spring ai-kit AGENTS.md와 같은 모양
KIT = """# AGENTS

## 검사

```bash
{cmd}
```

- 컴파일, Checkstyle, 테스트(ArchUnit 포함)를 모두 실행한다.

## 프로젝트 정보

- 검사 명령(위와 다를 때): {override}

## 프로젝트 예외
"""

# 전사 표준 SDLC 템플릿 AGENTS.md — 코드 블록 없이 안내문만 있다
SDLC_TEMPLATE = """# AGENTS

## 검사

<빌드·테스트·린트·구조 검사를 한 번에 돌리는 명령. CI의 필수 검사와 같은 명령>

## 프로젝트 예외
"""


class FindCommandTest(unittest.TestCase):
    def test_code_block(self):
        md = KIT.format(cmd="./gradlew build", override="(프로젝트에서 채움)")
        self.assertEqual(m.find_command(md), ("./gradlew build", "AGENTS.md 검사"))

    def test_override_wins(self):
        md = KIT.format(cmd="./gradlew build", override="`./gradlew check -x integrationTest`")
        self.assertEqual(m.find_command(md), ("./gradlew check -x integrationTest", "AGENTS.md 프로젝트 정보"))

    def test_override_with_trailing_note(self):
        md = KIT.format(cmd="./gradlew build", override="`./gradlew check` (통합 테스트 제외)")
        self.assertEqual(m.find_command(md)[0], "./gradlew check")

    def test_multiline_block_drops_comments(self):
        md = KIT.format(cmd="# 포맷\nnpm run lint\nnpm test", override="(프로젝트에서 채움)")
        self.assertEqual(m.find_command(md)[0], "npm run lint\nnpm test")

    def test_prose_command(self):
        md = "## 검사\n\n프로젝트 루트에서 `pnpm check`를 실행한다. 포맷은 `pnpm format`으로 고친다.\n"
        self.assertEqual(m.find_command(md), ("pnpm check", "AGENTS.md 검사"))

    def test_prose_must_pass(self):
        md = "## 검사\n\n저장소 루트에서 `pnpm check`가 통과해야 한다. 정본은 `package.json`이다.\n"
        self.assertEqual(m.find_command(md), ("pnpm check", "AGENTS.md 검사"))

    def test_override_example_placeholder_ignored(self):
        md = KIT.format(cmd="pnpm check", override="(예: `pnpm check` 대신 쓰는 명령)")
        self.assertEqual(m.find_command(md)[0], "pnpm check")

    def test_placeholder_only(self):
        self.assertIsNone(m.find_command(SDLC_TEMPLATE))


class RunTest(unittest.TestCase):
    def run_with(self, agents_md, timeout=m.DEFAULT_TIMEOUT):
        with tempfile.TemporaryDirectory() as d:
            if agents_md is not None:
                (Path(d) / "AGENTS.md").write_text(agents_md, encoding="utf-8")
            return m.run(Path(d), timeout)

    def test_timeout_kills_and_reports(self):
        code, out = self.run_with(KIT.format(cmd="echo started\nsleep 30", override="(프로젝트에서 채움)"), timeout=2)
        self.assertEqual((code, out["status"], out["exitCode"]), (3, "timeout", None))
        self.assertLess(out["durationSec"], 20)
        self.assertIn("started", out["outputTail"])

    def test_pass(self):
        code, out = self.run_with(KIT.format(cmd="true", override="(프로젝트에서 채움)"))
        self.assertEqual((code, out["status"], out["exitCode"]), (0, "pass", 0))
        self.assertNotIn("outputTail", out)

    def test_fail_stops_at_first_failing_line(self):
        code, out = self.run_with(KIT.format(cmd="echo first\nfalse\necho never", override="(프로젝트에서 채움)"))
        self.assertEqual((code, out["status"]), (1, "fail"))
        self.assertIn("first", out["outputTail"])
        self.assertNotIn("never", out["outputTail"])

    def test_tail_is_limited_and_includes_stderr(self):
        cmd = "for i in $(seq 1 200); do echo line$i; done; echo boom >&2; exit 3"
        code, out = self.run_with(KIT.format(cmd=cmd, override="(프로젝트에서 채움)"))
        self.assertEqual((code, out["exitCode"]), (1, 3))
        tail = out["outputTail"].splitlines()
        self.assertEqual(len(tail), m.TAIL_LINES)
        self.assertEqual(tail[-1], "boom")

    def test_no_agents_md(self):
        self.assertEqual(self.run_with(None), (2, {"status": "none", "command": None, "source": None}))


class CacheTest(unittest.TestCase):
    """같은 작업 트리 내용이면 통과 결과를 재사용하고, 내용이 바뀌거나 실패면 다시 돈다."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = Path(self._d.name)
        git = lambda *a: subprocess.run(["git", *a], cwd=self.root, check=True, capture_output=True)
        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
        # 실행할 때마다 runs 파일에 한 줄 — .gitignore로 트리 해시에서 뺀다
        (self.root / ".gitignore").write_text("runs\n", encoding="utf-8")
        self.write_agents("echo x >> runs")

    def tearDown(self):
        self._d.cleanup()

    def write_agents(self, cmd):
        (self.root / "AGENTS.md").write_text(KIT.format(cmd=cmd, override="(프로젝트에서 채움)"), encoding="utf-8")

    def runs(self):
        f = self.root / "runs"
        return len(f.read_text().splitlines()) if f.exists() else 0

    def test_same_tree_reuses_pass(self):
        self.assertEqual(m.run(self.root)[0], 0)
        code, out = m.run(self.root)
        self.assertEqual((code, out.get("cached"), self.runs()), (0, True, 1))

    def test_uncommitted_change_reruns(self):
        m.run(self.root)
        (self.root / "a.txt").write_text("changed", encoding="utf-8")
        code, out = m.run(self.root)
        self.assertEqual((code, out.get("cached"), self.runs()), (0, None, 2))

    def test_commit_of_same_content_still_hits(self):
        (self.root / "a.txt").write_text("v1", encoding="utf-8")
        m.run(self.root)
        git = lambda *a: subprocess.run(["git", *a], cwd=self.root, check=True, capture_output=True)
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c")
        self.assertTrue(m.run(self.root)[1].get("cached"))

    def test_failure_is_not_cached(self):
        self.write_agents("echo x >> runs\nfalse")
        m.run(self.root)
        self.assertEqual(m.run(self.root)[0], 1)
        self.assertEqual(self.runs(), 2)


class BackgroundTest(CacheTest):
    """전체 검사를 따로 띄우고 결과를 받는다. 띄운 것이 없어도 --wait는 결과를 낸다."""

    def tearDown(self):
        # Windows: 취소한 실행의 자식(bash·sleep 30)이 폴더를 cwd로 잡고 있는 동안은 지울 수 없다
        deadline = time.monotonic() + 40
        while True:
            try:
                return self._d.cleanup()
            except PermissionError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.5)

    def test_start_then_wait_returns_the_result_and_caches_it(self):
        code, out = m.start(self.root, 60, False)
        self.assertEqual((code, out["status"]), (0, "started"))
        code, out = m.wait(self.root, 60, False)
        self.assertEqual((code, out["status"], self.runs()), (0, "pass", 1))
        self.assertEqual(m.start(self.root, 60, False)[1].get("cached"), True)   # 같은 트리는 다시 띄우지 않는다
        self.assertEqual(self.runs(), 1)

    def test_failure_comes_back_through_wait(self):
        self.write_agents("echo boom; exit 3")
        m.start(self.root, 60, False)
        code, out = m.wait(self.root, 60, False)
        self.assertEqual((code, out["status"]), (1, "fail"))
        self.assertIn("boom", out["outputTail"])

    def test_start_does_not_adopt_a_run_older_than_the_timeout(self):
        self.write_agents("sleep 30; echo x >> runs")
        old = m.start(self.root, 60, False)[1]["pid"]
        run_file = m._state(self.root)[0]
        run_file.write_text(json.dumps({"pid": old, "at": time.time() - 3600}), encoding="utf-8")   # 절전 뒤처럼 오래된 실행
        new = m.start(self.root, 60, False)[1]["pid"]
        self.assertNotEqual(new, old)
        m.cancel(self.root)
        for _ in range(50):   # 임시 폴더를 지우기 전에 띄운 실행이 끝나기를 기다린다
            for pid in (old, new):
                if os.name != "nt":
                    try:
                        os.waitpid(pid, os.WNOHANG)
                    except ChildProcessError:
                        pass
            if not m.pid_alive(old) and not m.pid_alive(new):
                break
            time.sleep(0.1)
        self.assertFalse(m.pid_alive(old))

    def test_wait_without_start_runs_it(self):
        self.assertEqual(m.wait(self.root, 60, False)[1]["status"], "pass")
        self.assertEqual(self.runs(), 1)

    def test_dirty_tree_is_reported_at_start(self):
        (self.root / "new.txt").write_text("x", encoding="utf-8")
        code, out = m.start(self.root, 60, True)
        self.assertEqual((code, out["status"], self.runs()), (1, "dirty", 0))

    def test_cancel_stops_the_run(self):
        self.write_agents("sleep 30; echo x >> runs")
        pid = m.start(self.root, 60, False)[1]["pid"]
        self.assertEqual(m.cancel(self.root)[1]["status"], "cancelled")
        for _ in range(50):
            if os.name != "nt":   # 이 테스트가 부모라, 거두지 않으면 끝난 프로세스가 살아 있는 것으로 보인다
                try:
                    os.waitpid(pid, os.WNOHANG)
                except ChildProcessError:
                    pass
            if not m.pid_alive(pid):
                break
            __import__("time").sleep(0.1)
        self.assertFalse(m.pid_alive(pid))
        self.assertEqual(self.runs(), 0)


class QuickTest(CacheTest):
    """빠른 검사: 선언한 명령, 없으면 찾아낸 포맷 도구를 바뀐 파일에만."""

    def quick_agents(self, cmd):
        (self.root / "AGENTS.md").write_text(f"# A\n\n## 프로젝트 정보\n\n- 빠른 검사 명령: `{cmd}`\n", encoding="utf-8")

    def test_declared_command_decides(self):
        self.quick_agents("echo bad format; exit 2")
        code, out = m.run_quick(self.root)
        self.assertEqual((code, out["status"]), (1, "fail"))
        self.assertIn("bad format", out["outputTail"])
        self.quick_agents("echo x >> runs")
        self.assertEqual(m.run_quick(self.root)[0], 0)
        self.assertEqual(m.run_quick(self.root)[1].get("cached"), True)
        self.assertEqual(self.runs(), 1)

    def test_nothing_declared_is_none(self):
        self.assertEqual(m.run_quick(self.root)[1]["status"], "none")

    def test_detected_formatter_runs_on_changed_files_only(self):
        git = lambda *a: subprocess.run(["git", *a], cwd=self.root, check=True, capture_output=True)
        (self.root / "old.py").write_text("x", encoding="utf-8")
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
        git("branch", "-M", "main")
        git("checkout", "-q", "-b", "feature/T-1")
        (self.root / "new.py").write_text("x", encoding="utf-8")
        (self.root / "note.md").write_text("x", encoding="utf-8")
        self.assertEqual(m.changed_files(self.root), ["new.py", "note.md"])
        # ruff를 선언한 프로젝트. 가짜 ruff가 받은 인자를 남기고 "어긋남"(1)으로 끝난다
        (self.root / "ruff.toml").write_text("", encoding="utf-8")
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "ruff").write_text('#!/usr/bin/env bash\necho "$@" >> "$(dirname "$0")/../runs"\nexit ${RUFF_EXIT:-1}\n', encoding="utf-8", newline="\n")
        (self.root / ".gitignore").write_text("runs\nbin\n", encoding="utf-8")
        env = {"PATH": f"{bin_dir.as_posix()}{__import__('os').pathsep}{__import__('os').environ['PATH']}"}
        with unittest.mock.patch.dict("os.environ", env):
            subprocess.run(["bash", "-c", "chmod +x bin/ruff"], cwd=self.root)
            code, out = m.run_quick(self.root)
            self.assertEqual((code, out["status"]), (1, "fail"))
            self.assertEqual((self.root / "runs").read_text().strip(), "format --check new.py")
            with unittest.mock.patch.dict("os.environ", {"RUFF_EXIT": "2"}):   # 도구를 못 돌린 것은 판정하지 않는다
                self.assertEqual(m.run_quick(self.root)[0], 0)

if __name__ == "__main__":
    unittest.main()
