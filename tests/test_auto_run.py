"""auto-run.py: 실행 잠금, Ready 판정, 질문 게시, 이견·결정을 질문으로 바꾸기, 수정 요청 보존."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "auto-run.py"
spec = importlib.util.spec_from_file_location("auto_run", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

OPTS = [{"label": "A"}, {"label": "B"}]


class FakeGate:
    """dev만 답할 수 있다. 산출물이 spec이면 po만."""
    @staticmethod
    def current_login():
        return "dev"

    @staticmethod
    def base_agents(root, ctx):
        return "", []

    @staticmethod
    def answerers(ctx, agents_md):
        return lambda q: {"po"} if q.get("artifact") == "spec" else {"dev"}


class FakeCli:
    def __init__(self, answers=None, fail=False):
        self.calls, self.answers, self.fail = [], answers or {}, fail

    def load_credentials(self):
        if self.fail:
            raise SystemExit("자격증명 없음")
        return {}

    def Client(self, creds):
        return None

    def cmd_answers(self, c, a, opt):
        sub, key = a
        self.calls.append((sub, opt.get("all")))
        ctx = json.loads(Path(opt["ctx"]).read_text(encoding="utf-8"))
        todo = m.open_questions(ctx)
        if sub == "ask":
            todo = [q for q in todo if not q.get("commentUrl") and (opt.get("all") or q.get("via") == "jira")]
            entries = [{"id": q["id"], "via": "jira", "commentUrl": "https://j/c1"} for q in todo]
        else:
            entries = [{"id": q["id"], "answer": {"choice": self.answers[q["id"]], "source": "jira", "by": "dev", "url": "https://j/c2"}}
                       for q in todo if q["id"] in self.answers]
        if entries:
            m.upd.update_context(opt["ctx"], key, "-", "-", m.upd._now_utc_iso(), questions=entries)
        return {"ignored": []}


class AutoRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.ctx_file = self.root / ".jira-context.json"
        self.write()
        self.cli = FakeCli()
        real = m._load
        env = {k: v for k, v in os.environ.items() if k not in ("JIRA_TASK_HEADLESS", "CLAUDE_PID")}
        for p in (mock.patch.object(m, "_load", lambda n: {"sdlc-gate.py": FakeGate, "jira-cli.py": self.cli}.get(n) or real(n)),
                  mock.patch.dict(os.environ, env, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def write(self, **ctx):
        self.ctx_file.write_text(json.dumps({"taskId": "K-1", "repoRoot": str(self.root), "worktreePath": str(self.root), "level": "L2",
                                             "completedSteps": ["start", "approach", "test-write"], **ctx}), encoding="utf-8")

    def ctx(self):
        return json.loads(self.ctx_file.read_text(encoding="utf-8"))

    def begin(self, no_ask=False, fix=(), pid=None, force=False):
        return m.begin("K-1", self.ctx_file, {"no_ask": no_ask, "fix": list(fix), "pid": pid, "force": force})

    def end(self, token, **result):
        return m.end("K-1", self.ctx_file, token, json.dumps({"completedSteps": [], **result}))

    def logs(self):
        f = self.root / "docs" / "run-log" / "_index.jsonl"
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []

    def question(self, **q):
        return {"id": "Q-01", "artifact": "impl", "text": "?", "options": OPTS, "askedAt": "2026-12-18T00:00:00Z", **q}

    # ---- 잠금

    def test_second_run_is_refused_until_end(self):
        first = self.begin(pid=os.getpid())
        self.assertTrue(first["ready"])
        second = self.begin(pid=os.getpid())
        self.assertEqual((second["ready"], second["result"]["status"], second["sameSession"]), (False, "already_running", True))
        out = self.end(first["token"], status="completed")
        self.assertEqual(out["notes"], [])
        self.assertTrue(self.begin()["ready"])

    def test_end_of_another_run_keeps_the_lock(self):
        self.begin(pid=os.getpid())
        self.assertIn("풀지 않았다", self.end("other", status="completed")["notes"][0])
        self.assertFalse(self.begin(pid=os.getpid())["ready"])

    def test_lock_of_a_dead_process_is_reclaimed(self):
        p = subprocess.Popen([sys.executable, "-c", ""])
        p.wait()
        self.assertTrue(self.begin(pid=p.pid)["ready"])
        self.assertTrue(self.begin()["ready"])

    def test_lock_without_pid_expires_only_when_idle(self):
        self.begin()
        lock = m.lock_path(self.root)
        old = time.time() - m.STALE_SEC - 60
        os.utime(lock, (old, old))
        self.assertFalse(self.begin()["ready"])   # context가 최근에 바뀌었다
        os.utime(self.ctx_file, (old, old))
        self.assertTrue(self.begin()["ready"])

    def test_force_takes_over(self):
        self.begin(pid=os.getpid())
        self.assertTrue(self.begin(pid=os.getpid(), force=True)["ready"])

    def test_concurrent_begin_has_one_winner(self):
        def go(_):
            p = subprocess.run([sys.executable, str(SCRIPT), "begin", "K-1", "--no-ask", "--pid", str(os.getpid())],
                               cwd=self.root, capture_output=True, text=True, encoding="utf-8")
            return json.loads(p.stdout)["ready"]
        for stale in (False, True):
            if stale:   # 죽은 실행의 잠금을 여럿이 동시에 회수해도 하나만 이긴다
                p = subprocess.Popen([sys.executable, "-c", ""])
                p.wait()
                m.lock_path(self.root).write_text(json.dumps({"token": "dead", "pid": p.pid}), encoding="utf-8")
            with ThreadPoolExecutor(8) as ex:
                self.assertEqual(sum(ex.map(go, range(8))), 1)

    # ---- Ready 판정

    def test_session_question_is_asked_without_holding_the_lock(self):
        self.write(questions=[self.question()])
        out = self.begin()
        self.assertEqual([q["id"] for q in out["ask"]], ["Q-01"])
        self.assertEqual((self.logs(), self.cli.calls), ([], []))
        self.assertFalse(m.lock_path(self.root).exists())

    def test_no_ask_stops_with_run_log(self):
        self.write(questions=[self.question()])
        out = self.begin(no_ask=True)
        self.assertEqual((out["result"]["status"], out["result"]["stage"]), ("awaiting_answers", "impl"))
        self.assertEqual([(x["status"], x["stoppedAt"]) for x in self.logs()], [("awaiting_answers", "impl")])
        self.assertEqual(self.cli.calls, [])   # loop가 모아 묻는다

    def test_headless_posts_every_question(self):
        self.write(questions=[self.question()])
        with mock.patch.dict(os.environ, {"JIRA_TASK_HEADLESS": "1"}):
            out = self.begin()
        self.assertEqual(out["open"][0]["commentUrl"], "https://j/c1")
        self.assertEqual(self.cli.calls, [("ask", True)])

    def test_question_for_someone_else_goes_to_jira(self):
        self.write(questions=[self.question(artifact="spec")])
        out = self.begin()
        self.assertNotIn("ask", out)
        self.assertEqual((out["result"]["stage"], out["open"][0]["commentUrl"]), ("approach", "https://j/c1"))

    def test_jira_answer_makes_it_ready(self):
        self.write(questions=[self.question(via="jira", commentUrl="https://j/c1")])
        self.assertFalse(self.begin()["ready"])
        self.cli.answers = {"Q-01": "B"}
        self.assertTrue(self.begin()["ready"])

    def test_jira_failure_is_reported_not_fatal(self):
        self.cli.fail = True
        self.write(questions=[self.question(via="jira")])
        out = self.begin(no_ask=True)
        self.assertEqual(out["result"]["status"], "awaiting_answers")
        self.assertIn("자격증명 없음", out["notes"][0])

    def test_level(self):
        self.write(level=None, cachedIssue={"labels": ["sdlc-L3"]})
        self.assertEqual(self.begin(force=True)["args"]["level"], "L3")
        self.write(level=None)
        self.assertEqual(self.begin(force=True)["result"]["status"], "level_unconfirmed")

    def test_wrong_directory_is_an_error(self):
        self.write(worktreePath=str(self.root / "elsewhere"))
        with self.assertRaises(m.RunError):
            self.begin()
        self.assertFalse(m.lock_path(self.root).exists())

    # ---- 이견·결정 → 질문 → 이어 가기

    def answer(self, choice):
        qid = m.open_questions(self.ctx())[0]["id"]
        m.upd.update_context(str(self.ctx_file), "K-1", "-", "-", m.upd._now_utc_iso(), questions=[{"id": qid, "answer": {"choice": choice}}])

    def test_dispute_accepted_restarts_from_test_write(self):
        for stage, steps in (("impl", ["start", "approach", "test-write"]), ("verify-fix", ["start", "approach", "test-write", "impl"])):
            self.write(completedSteps=steps)
            out = self.end(self.begin()["token"], status="test_dispute", stage=stage, testDispute="a.test.ts가 spec과 반대다")
            self.assertEqual((out["result"]["status"], out["result"]["stage"]), ("awaiting_answers", stage))
            self.assertIn("a.test.ts가 spec과 반대다", out["open"][0]["text"])
            self.answer("테스트를 고친다")
            self.assertEqual(self.begin()["args"]["completedSteps"], ["start", "approach"])
            self.assertTrue(self.ctx()["questions"][0]["appliedAt"])
            # 반영은 한 번만 한다 — 다시 쓴 테스트를 또 지우지 않는다
            c = self.ctx()
            self.ctx_file.write_text(json.dumps({**c, "completedSteps": steps}), encoding="utf-8")
            self.assertEqual(self.begin(force=True)["args"]["completedSteps"], steps)
            m.lock_path(self.root).unlink()

    def test_dispute_rejected_keeps_steps(self):
        self.end(self.begin()["token"], status="test_dispute", stage="impl", testDispute="x")
        self.answer("테스트가 맞다")
        self.assertIn("test-write", self.begin()["args"]["completedSteps"])

    def test_decision_updates_ledger(self):
        for choice, status in (("바꾼다", "decided"), ("원래대로 한다", "open")):
            self.write(ledger=[{"id": "D-02", "status": "changed", "text": "Redis"}])
            out = self.end(self.begin()["token"], status="awaiting_decision", stage="impl", decision="D-02 Redis → DB, 이유")
            self.assertEqual(out["result"]["decision"], "D-02 Redis → DB, 이유")
            self.answer(choice)
            token = self.begin()["token"]
            self.assertEqual(self.ctx()["ledger"][0]["status"], status)
            self.end(token, status="completed")

    def test_dispute_is_posted_to_jira_when_headless(self):
        with mock.patch.dict(os.environ, {"JIRA_TASK_HEADLESS": "1"}):
            out = self.end(self.begin()["token"], status="test_dispute", stage="impl", testDispute="x")
        self.assertEqual(out["open"][0]["commentUrl"], "https://j/c1")

    # ---- 수정 요청과 마무리

    def test_fix_request_survives_an_interrupted_run(self):
        self.write(completedSteps=["start", "approach", "test-write", "impl", "verify"])
        first = self.begin(fix=["a.ts:1 — 문구"])
        self.assertEqual(first["args"]["fixItems"], ["a.ts:1 — 문구"])
        self.end(first["token"], status="aborted")
        self.assertEqual(self.begin(force=True)["args"]["fixItems"], ["a.ts:1 — 문구"])
        self.assertEqual(self.begin(force=True, fix=["b.ts:2"])["args"]["fixItems"], ["a.ts:1 — 문구", "b.ts:2"])

    def test_unreadable_result_is_aborted_and_releases(self):
        token = self.begin(pid=os.getpid())["token"]
        for text in ("", "null", "{}"):
            self.assertEqual(m.end("K-1", self.ctx_file, token, text)["result"]["status"], "aborted")
        self.assertFalse(m.lock_path(self.root).exists())

    def test_approve_line_uses_artifact_commit(self):
        f = self.root / "work" / "K-1" / "plan.md"
        f.parent.mkdir(parents=True)
        f.write_text("x", encoding="utf-8")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "add", "work"], cwd=self.root, check=True)
        subprocess.run([*git, "commit", "-qm", "plan"], cwd=self.root, check=True)
        sha = m._git(self.root, "log", "-1", "--format=%h")
        out = self.end(self.begin()["token"], status="awaiting_approval", stage="approach", artifact="spec·plan")
        self.assertEqual(out["approveLine"], f"APPROVE plan {sha}")
        self.assertEqual(self.logs()[-1]["awaitingKind"], None)

    def test_context_fields(self):
        def upd(*a):
            return m.upd.main(["x", "K-1", "-", "-", str(self.ctx_file), *a])
        self.assertEqual(upd("--patch", '{"refinedAt":true}'), 0)
        self.assertRegex(self.ctx()["refinedAt"], r"^\d{4}-.*Z$")


if __name__ == "__main__":
    unittest.main()
