"""context 파일의 동시 쓰기·교체 쓰기와 Jira·GitHub 호출의 재시도."""
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


upd, cli, gate = load("context-update"), load("pms-cli"), load("sdlc-gate")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.ctx = self.root / ".greenlight-context.json"

    def run_cli(self, *a):
        return subprocess.run([sys.executable, str(SCRIPTS / "context-update.py"), *a], capture_output=True, text=True, encoding="utf-8")

    def test_concurrent_writes_lose_nothing(self):
        n = 24
        self.ctx.write_text(json.dumps({"tasks": [{"taskId": f"K-{i}", "completedSteps": []} for i in range(n)]}), encoding="utf-8")
        with ThreadPoolExecutor(8) as ex:
            codes = list(ex.map(lambda i: self.run_cli(f"K-{i}", "start", "-", str(self.ctx)).returncode, range(n)))
        self.assertEqual(set(codes), {0})
        tasks = json.loads(self.ctx.read_text(encoding="utf-8"))["tasks"]
        self.assertEqual([t["taskId"] for t in tasks if t["completedSteps"] != ["start"]], [])

    def test_reader_never_sees_half_written_file(self):
        self.ctx.write_text("{}", encoding="utf-8")
        stop = False

        def read():
            seen = 0
            while not stop:
                upd.read_ctx(str(self.ctx))
                seen += 1
            return seen
        with ThreadPoolExecutor(1) as ex:
            reading = ex.submit(read)
            try:
                for i in range(40):
                    upd.write_ctx(str(self.ctx), {"n": i, "pad": "x" * 200000})
            finally:
                stop = True
            self.assertGreater(reading.result(), 0)

    def test_broken_file_is_kept(self):
        self.ctx.write_text('{"tasks": [', encoding="utf-8")
        p = self.run_cli("K-1", "start", "-", str(self.ctx))
        self.assertEqual(p.returncode, 2)
        self.assertIn("덮어쓰지 않았다", p.stderr)
        with self.assertRaises(SystemExit):
            cli._write_jira_block(str(self.ctx), {"url": "u"})
        self.assertEqual(self.ctx.read_text(encoding="utf-8"), '{"tasks": [')

    def test_work_tree_stays_clean(self):
        self.ctx.write_text("{}", encoding="utf-8")
        self.assertEqual(self.run_cli("K-1", "start", "-", str(self.ctx)).returncode, 0)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name != ".git"], [".greenlight-context.json"])

    def test_worktree_lock_is_in_its_own_git_dir(self):
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=self.root, check=True)
        wt = self.root / "wt"
        subprocess.run([*git, "worktree", "add", "-q", str(wt)], cwd=self.root, check=True, capture_output=True)
        self.assertIn("worktrees", Path(upd.lock_file(str(wt / ".greenlight-context.json"))).parts)

    def test_jira_block_keeps_queue(self):
        self.ctx.write_text('{"tasks": [{"taskId": "K-1"}]}', encoding="utf-8")
        cli._write_jira_block(str(self.ctx), {"url": "u"})
        self.assertEqual(json.loads(self.ctx.read_text(encoding="utf-8")), {"tasks": [{"taskId": "K-1"}], "jira": {"url": "u"}})


def http_error(code, headers=None):
    return urllib.error.HTTPError("http://x", code, "x", headers or {}, io.BytesIO(b""))


class Response(io.BytesIO):
    def __enter__(self):
        return self


class RetryTest(unittest.TestCase):
    def call(self, method, *results):
        client = cli.Client({"JIRA_URL": "http://x", "JIRA_USERNAME": "u", "JIRA_API_TOKEN": "t"})
        with mock.patch.object(cli.urllib.request, "urlopen", side_effect=list(results)) as m, mock.patch.object(cli.time, "sleep") as sleep:
            try:
                out = client.request(method, "/p", body={} if method == "POST" else None)
            except (cli.JiraError, SystemExit) as e:
                out = e
        return out, m.call_count, [c.args[0] for c in sleep.call_args_list]

    def test_read_recovers(self):
        for bad in (http_error(503), urllib.error.URLError("dns"), TimeoutError("read"), ConnectionResetError()):
            self.assertEqual(self.call("GET", bad, Response(b'{"a":1}'))[:2], ({"a": 1}, 2))

    def test_read_gives_up(self):
        out, calls, _ = self.call("GET", *[http_error(502) for _ in range(5)])
        self.assertEqual((out.code, calls), (502, 3))

    def test_write_is_sent_once(self):
        for bad in (http_error(503), TimeoutError("read")):
            self.assertEqual(self.call("POST", bad, Response(b"{}"))[1], 1)

    def test_rate_limit_waits_as_told(self):
        out, calls, slept = self.call("POST", http_error(429, {"Retry-After": "7"}), Response(b'{"id":"1"}'))
        self.assertEqual((out, calls, slept), ({"id": "1"}, 2, [7]))

    def test_client_error_is_not_retried(self):
        self.assertEqual(self.call("GET", http_error(404))[1], 1)

    def test_gh(self):
        def p(code, err=""):
            return subprocess.CompletedProcess([], code, '{"ok":1}', err)
        for results, calls in (([p(1, "HTTP 502: Bad Gateway"), p(0)], 2), ([p(1, "HTTP 404: Not Found")], 1)):
            with mock.patch.object(gate, "_run", side_effect=results) as run, mock.patch.object(gate.time, "sleep"):
                gate._gh(["pr", "list"])
                self.assertEqual(run.call_count, calls)


if __name__ == "__main__":
    unittest.main()
