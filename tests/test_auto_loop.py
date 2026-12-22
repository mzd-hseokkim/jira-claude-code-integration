"""auto-loop.py: 순서 계산, 통합 브랜치에 합치기, 대기·실패 처리, 최종 PR. git은 실제 저장소를 쓰고 Jira·GitHub·claude는 가짜다."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "auto-loop.py"
spec = importlib.util.spec_from_file_location("auto_loop", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

LEVEL = {"body": "h2. SDLC Level\n\n* 등급: L1\n* 위험 신호: 없음"}


def raw(key, blockers=(), level="L1", done=()):
    def status(k):
        return {"statusCategory": {"key": "done" if k in done else "new"}}
    return {"key": key, "fields": {"summary": f"{key} 요약", "status": status(key), "labels": [f"sdlc-{level}"] if level else [], "subtasks": [],
                                   "issuelinks": [{"type": {"name": "Blocks"}, "inwardIssue": {"key": b, "fields": {"status": status(b)}}} for b in blockers]}}


class PlanTest(unittest.TestCase):
    def plan(self, *issues):
        order, errors = m.plan([m.parse_issue(i) for i in issues])
        return [i["key"] for i in order], errors

    def test_order(self):
        self.assertEqual(self.plan(raw("K-3", ["K-1", "K-2"]), raw("K-2"), raw("K-1")), (["K-2", "K-1", "K-3"], []))
        self.assertEqual(self.plan(raw("K-2", ["K-9"], done=["K-9"])), (["K-2"], []))

    def test_errors(self):
        self.assertIn("순환", self.plan(raw("K-1", ["K-2"]), raw("K-2", ["K-1"]))[1][0])
        self.assertIn("밖의", self.plan(raw("K-1", ["X-1"]))[1][0])
        self.assertIn("등급", self.plan(raw("K-1", level=None))[1][0])

    def test_risk_signals(self):
        self.assertEqual(m.risk_signals([LEVEL]), [])
        self.assertEqual(m.risk_signals([LEVEL, {"body": "SDLC Level\n* 위험 신호: ① DB 스키마, ④ 인증"}]), [1, 4])
        self.assertIsNone(m.risk_signals([{"body": "SDLC Level\n* 위험 신호: 있음"}]))
        self.assertIsNone(m.risk_signals([]))

    def test_args(self):
        self.assertEqual(m.parse_args(["K-1", "--total-budget", "5"])[1]["total_budget"], 5)
        for bad in ([], ["K-1", "K-2"], ["K-1", "--nope"], ["K-1", "--budget"], ["k"]):
            with self.assertRaises(m.Stop) as e:
                m.parse_args(bad)
            self.assertEqual(e.exception.code, 2)


class FakeCli:
    JiraError = m.cli.JiraError

    def __init__(self, issues):
        self.issues, self.comments, self.moved, self.answered = issues, [], [], set()
        self.base = "https://jira"

    def load_credentials(self): return {}
    def Client(self, creds): return self
    def cmd_search(self, c, a, o): return self.issues
    def cmd_get(self, c, a, o): return {"key": a[0], "summary": f"{a[0]} 요약"}
    def _all_comments(self, c, key): return [LEVEL]
    def cmd_assign(self, c, a, o): pass
    def cmd_transitions(self, c, a, o): return [{"id": "1", "name": "진행 중", "to": "진행 중"}, {"id": "2", "name": "완료", "to": "완료"}]
    def cmd_comment(self, c, a, o): self.comments.append(tuple(a))

    def cmd_transition(self, c, a, o):
        self.moved.append((a[0], a[1]))
        return {"status": "ok"}

    def cmd_answers(self, c, a, o):
        if a[1] in self.answered:
            ctx = json.loads(Path(o["ctx"]).read_text(encoding="utf-8"))
            for q in ctx["questions"]:
                q["answer"] = {"choice": "A"}
            Path(o["ctx"]).write_text(json.dumps(ctx), encoding="utf-8")
        return {"all_answered": a[1] in self.answered, "open": [], "ignored": []}


class LoopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        top = Path(tmp.name).resolve()
        self.remote, self.repo, self.wts = top / "r.git", top / "app", top / "app_worktree"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.repo)], check=True, capture_output=True)
        self.git(self.repo, "config", "user.name", "t")
        self.git(self.repo, "config", "user.email", "t@t")
        self.write(self.repo, "AGENTS.md", "## 프로젝트 정보\n- 검사 명령: `true`\n", "base")
        self.git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)
        self.prs, self.runs, self.script = {}, [], {}

    def git(self, where, *a):
        return subprocess.run(["git", *a], cwd=where, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()

    def write(self, where, name, text, msg):
        (where / name).parent.mkdir(parents=True, exist_ok=True)
        (where / name).write_text(text, encoding="utf-8")
        self.git(where, "add", name)
        self.git(where, "commit", "-q", "-m", msg)

    def files(self, ref="feature/K-100"):
        return self.git(self.remote, "ls-tree", "-r", "--name-only", ref).split()

    def ctx(self, key):
        return json.loads((self.wts / key / ".jira-context.json").read_text(encoding="utf-8"))

    def fake_run(self, loop, key):
        """auto-claude.js 대신 커밋·PR·context를 만든다. script[key]는 실행마다 할 일(함수나 결과)의 목록이다."""
        self.runs.append(key)
        loop.cost += 1
        wt = self.wts / key
        todo = self.script.get(key) or []
        act = todo.pop(0) if todo else None
        if isinstance(act, dict):
            return act
        if act:
            act(wt)
        elif "verify" not in self.ctx(key)["completedSteps"] and not self.ctx(key).get("testWrite"):
            self.write(wt, f"{key}.txt", key, f"test({key}): 추가")
        self.git(wt, "push", "-q", "origin", f"HEAD:feature/{key}")
        ctx = self.ctx(key)
        ctx["completedSteps"] = ["start", "test-write", "impl", "verify"]
        ctx["testWrite"] = {"commit": self.git(wt, "rev-parse", "--short", "HEAD")}
        ctx["verifyResult"] = {"acTotal": 2, "acMet": 2, "acUnverified": 0}
        (wt / ".jira-context.json").write_text(json.dumps(ctx), encoding="utf-8")
        self.prs.setdefault(f"feature/{key}", {"number": len(self.prs) + 1, "url": f"https://gh/{key}", "state": "OPEN", "baseRefName": "feature/K-100"})
        return {"outcome": "done", "status": "completed", "totalCostUsd": 1}

    def gh(self, cmd, cwd=None):
        self.ghs.append(cmd)
        if cmd[:3] == ["gh", "pr", "create"]:
            self.body = Path(cmd[cmd.index("--body-file") + 1]).read_text(encoding="utf-8")
            self.prs["feature/K-100"] = {"number": 99, "url": "https://gh/final", "state": "OPEN", "baseRefName": "main"}
            return subprocess.CompletedProcess(cmd, 0, "https://gh/final\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def pr_state(self, key):
        pr = self.prs[f"feature/{key}"]
        return {"state": "draft", "fixRequests": pr.pop("fix", 0), "base": pr["baseRefName"], "number": pr["number"], "url": pr["url"]}

    def loop(self, issues, *argv):
        self.cli = getattr(self, "cli", None) or FakeCli(issues)
        self.cli.issues, self.ghs, out = issues, [], io.StringIO()
        runner = (lambda loop, key: self.fake_run(loop, key))
        # main이 켜는 JIRA_TASK_HEADLESS가 다른 테스트로 새지 않게 한다
        with mock.patch.dict(os.environ), mock.patch.object(m, "cli", self.cli), mock.patch.object(m.gate, "fetch_pr", lambda b, s=None: self.prs.get(b)), \
                mock.patch.object(m.gate, "pr_state", self.pr_state), mock.patch.object(m.gate, "prior_prs", lambda k: {"reopened": False}), \
                mock.patch.object(m.gate, "_run", self.gh), mock.patch.object(m.Loop, "run_task", runner), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = m.main(["K-100", "--json", "--interval", "0", *argv])
        self.events = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([e["type"] for e in self.events].count("finished"), 1)
        self.assertEqual(self.events[-1]["type"], "finished")
        return code, self.events[-1]

    def test_diamond_runs_in_order_and_opens_final_pr(self):
        issues = [raw("K-3", ["K-1", "K-2"]), raw("K-1"), raw("K-2")]
        seen = []
        self.script["K-3"] = [lambda wt: (seen.extend(p.name for p in wt.glob("K-*.txt")), self.write(wt, "K-3.txt", "3", "test(K-3)"))]
        code, end = self.loop(issues)
        self.assertEqual((code, end["outcome"], end["prUrl"]), (0, "done", "https://gh/final"))
        self.assertEqual(self.runs, ["K-1", "K-2", "K-3"])
        self.assertEqual(sorted(seen), ["K-1.txt", "K-2.txt"])   # 뒤 작업은 앞 작업의 코드 위에서 시작한다
        self.assertEqual(self.files(), ["AGENTS.md", "K-1.txt", "K-2.txt", "K-3.txt"])
        self.assertEqual((self.ctx("K-1")["baseBranch"], self.ctx("K-1")["landingBranch"]), ("feature/K-100", "main"))
        self.assertEqual(self.files("main"), ["AGENTS.md"])
        self.assertTrue(any("--draft" in c for c in self.ghs))
        self.assertLess(self.body.index("K-1 "), self.body.index("K-3 "))
        # 다시 실행해도 같은 일을 되풀이하지 않는다
        self.assertEqual(self.loop(issues)[0], 0)
        self.assertEqual((len(self.runs), self.ghs), (3, []))

    def test_waiting_task_does_not_block_independent_and_is_reverified(self):
        def ask(wt):
            self.write(wt, "K-1.txt", "1", "test(K-1): 추가")
            ctx = self.ctx("K-1")
            ctx.update(completedSteps=["start", "test-write"], testWrite={"commit": self.git(wt, "rev-parse", "--short", "HEAD")},
                       questions=[{"id": "Q-01", "text": "?", "commentUrl": "u"}])
            (wt / ".jira-context.json").write_text(json.dumps(ctx), encoding="utf-8")

        def first(loop, key, real=self.fake_run):
            if key == "K-1" and "K-1" not in self.runs:
                self.runs.append(key)
                ask(self.wts / key)
                return {"outcome": "waiting", "signal": "answers", "status": "awaiting_answers"}
            return real(loop, key)
        self.fake_run = first
        issues = [raw("K-1"), raw("K-2", ["K-1"]), raw("K-3")]
        code, end = self.loop(issues, "--once")
        self.assertEqual((code, end["outcome"], self.runs), (0, "waiting", ["K-1", "K-3"]))
        self.assertEqual({t["taskId"]: t["state"] for t in end["tasks"]}, {"K-1": "waiting", "K-2": "todo", "K-3": "integrated"})
        self.assertEqual(self.files(), ["AGENTS.md", "K-3.txt"])
        self.loop(issues, "--once")
        self.assertEqual(self.runs, ["K-1", "K-3"])   # 답이 없으면 실행기를 띄우지 않는다
        self.cli.answered.add("K-1")
        old = self.ctx("K-1")["testWrite"]["commit"]
        code, end = self.loop(issues)
        self.assertEqual((code, end["outcome"]), (0, "done"))
        self.assertEqual(self.runs, ["K-1", "K-3", "K-1", "K-1", "K-2"])   # 답 반영, K-3 위로 옮긴 뒤 재검증, 그다음 K-2
        self.assertIn("task_restacked", [e["type"] for e in self.events])
        self.assertNotEqual(self.ctx("K-1")["testWrite"]["commit"], old)
        self.assertEqual(self.files(), ["AGENTS.md", "K-1.txt", "K-2.txt", "K-3.txt"])

    def test_conflict_waits_for_human(self):
        issues = [raw("K-1"), raw("K-2")]

        def act(wt):
            self.write(wt, "same.txt", "2", "test(K-2)")
            other = self.wts / "K-100"   # 실행 중에 다른 커밋이 통합 브랜치에 들어왔다
            self.write(other, "same.txt", "1", "먼저 합쳐진 작업")
            self.git(other, "push", "-q", "origin", "HEAD:feature/K-100")
        self.script["K-2"] = [act]
        code, end = self.loop(issues, "--once")
        self.assertEqual((code, end["tasks"][1]["signal"]), (0, "conflict"))
        wt = self.wts / "K-2"
        self.assertEqual(self.git(wt, "branch", "--show-current"), "feature/K-2")
        self.assertEqual(sum("Merge Conflict" in c[1] for c in self.cli.comments), 1)
        self.loop(issues, "--once")
        self.assertEqual((self.runs, sum("Merge Conflict" in c[1] for c in self.cli.comments)), (["K-1", "K-2"], 1))
        subprocess.run(["git", "rebase", "origin/feature/K-100"], cwd=wt, capture_output=True)
        (wt / "same.txt").write_text("12", encoding="utf-8")
        self.git(wt, "add", "same.txt")
        self.git(wt, "-c", "core.editor=true", "rebase", "--continue")
        self.git(wt, "push", "-q", "--force", "origin", "HEAD:feature/K-2")
        self.assertEqual(self.loop(issues)[1]["outcome"], "done")
        self.assertEqual(self.runs, ["K-1", "K-2", "K-2"])   # 사람이 푼 코드도 다시 검증한다

    def test_failure_skips_dependents_and_repeated_failure_stops(self):
        bad = {"outcome": "needs_human", "status": "aborted", "failedStage": "impl", "reason": "x"}
        self.script = {"K-1": [bad]}
        code, end = self.loop([raw("K-1"), raw("K-2", ["K-1"]), raw("K-3")])
        self.assertEqual((code, end["outcome"], self.runs), (1, "needs_human", ["K-1", "K-3"]))
        self.script, self.runs = {"K-1": [bad], "K-4": [bad]}, []
        code, end = self.loop([raw("K-1"), raw("K-4"), raw("K-5")])
        self.assertEqual((code, self.runs), (1, ["K-1", "K-4"]))
        self.assertIn("연속", end["message"])

    def test_fix_request_reruns_before_merge(self):
        self.prs["feature/K-1"] = {"number": 1, "url": "u", "state": "OPEN", "baseRefName": "main", "fix": 1}
        self.assertEqual(self.loop([raw("K-1")])[0], 0)
        self.assertEqual(self.runs, ["K-1", "K-1"])
        self.assertIn(["gh", "pr", "edit", "1", "--base", "feature/K-100"], self.ghs)

    def test_total_budget(self):
        code, end = self.loop([raw("K-1"), raw("K-2")], "--total-budget", "1")
        self.assertEqual((code, end["outcome"], end["error"], self.runs), (0, "waiting", "total_budget", ["K-1"]))

    def test_base_moved_and_failing_check_still_opens_pr(self):
        def act(wt):
            self.write(wt, "AGENTS.md", "## 프로젝트 정보\n- 검사 명령: `false`\n", "test(K-1)")
            self.write(self.repo, "main.txt", "1", "그사이 main에 들어온 커밋")
            self.git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.script["K-1"] = [act]
        code, end = self.loop([raw("K-1")])
        self.assertEqual((code, end["outcome"]), (1, "needs_human"))
        self.assertIn("main.txt", self.files())
        self.assertIn("통과하지 못했다", self.body)
        self.assertIn("검사 명령을 바꾼다", self.body)

    def test_final_merge_completes_tasks_even_if_jira_closed_them(self):
        self.loop([raw("K-1"), raw("K-2")])
        # 하위작업 PR이 머지돼 Jira 자동화가 K-1을 먼저 닫았다
        issues = [raw("K-1", done=["K-1"]), raw("K-2")]
        self.assertEqual(self.loop(issues)[1]["prUrl"], "https://gh/final")
        self.prs["feature/K-100"].update(state="MERGED", mergedAt="2999-01-01T00:00:00Z", mergeCommit={"oid": "abc"})
        self.assertEqual(self.loop(issues)[0], 0)
        self.assertEqual([x for x in self.cli.moved if x[1] == "2"], [("K-2", "2")])
        self.assertIn("done", self.ctx("K-1")["completedSteps"])
        code, end = self.loop([raw("K-1", done=["K-1"]), raw("K-2", done=["K-2"]), raw("K-9")])
        self.assertEqual(code, 1)
        self.assertIn("K-9", end["message"])

    def test_refuses_parent_started_as_single_task(self):
        (self.wts / "K-100").mkdir(parents=True)
        (self.wts / "K-100" / ".jira-context.json").write_text('{"taskId":"K-100","completedSteps":["start"]}', encoding="utf-8")
        self.assertEqual(self.loop([raw("K-1")])[0], 2)
        self.assertEqual(self.runs, [])


class RunTaskTest(unittest.TestCase):
    def test_child_finished_becomes_task_finished(self):
        with tempfile.TemporaryDirectory() as d:
            js = Path(d) / "fake.js"
            js.write_text("console.log(JSON.stringify({type:'progress',taskId:'K-1',message:'m'}));"
                          "console.log(JSON.stringify({type:'finished',taskId:'K-1',outcome:'done',totalCostUsd:2}))", encoding="utf-8")
            _, opt = m.parse_args(["K-100", "--json"])
            loop, out = m.Loop("K-100", opt), io.StringIO()
            loop.wt = {"K-1": Path(d)}
            with mock.patch.object(m, "RUNNER", js), contextlib.redirect_stdout(out):
                r = loop.run_task("K-1")
        self.assertEqual((r["outcome"], loop.cost), ("done", 2))
        events = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([(e["type"], e["taskId"], e["parentId"]) for e in events], [("progress", "K-1", "K-100"), ("task_finished", "K-1", "K-100")])


if __name__ == "__main__":
    unittest.main()
