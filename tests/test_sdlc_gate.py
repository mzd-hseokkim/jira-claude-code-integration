"""tests/test_sdlc_gate.py — sdlc-gate.py 단위 테스트 (git은 임시 저장소, gh는 mock)

실행: python -m unittest tests.test_sdlc_gate
"""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sdlc_gate", REPO_ROOT / "scripts" / "sdlc-gate.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)  # type: ignore[union-attr]
m.current_login = lambda: ""  # 테스트는 실제 gh 계정을 읽지 않는다 (본인 승인 케이스만 mock으로 지정)

AGENTS = """# AGENTS

## 승인자

| 역할 | 담당 |
|---|---|
| 제품 책임자 | @po-kim |
| 기술 책임자 | @tech-lee, @arch-park |
| 릴리스 담당 | @ |

## 검사
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def pr(comments, author="dev-choi", draft=True, state="OPEN"):
    return {"number": 7, "url": "https://gh/pr/7", "state": state, "isDraft": draft,
            "author": {"login": author}, "headRefName": "feature/K-1", "baseRefName": "main",
            "mergeCommit": None,
            "comments": [{"author": {"login": a}, "body": b, "createdAt": f"2026-10-16T0{i}:00:00Z"}
                         for i, (a, b) in enumerate(comments)],
            "reviews": []}


class FixRequestTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(m.parse_fixes("확인했습니다\nFIX 빈 목록 안내가 없다\n문구는 기획서대로\n\n감사합니다\n- **FIX**: 버튼 색"),
                         ["빈 목록 안내가 없다 문구는 기획서대로", "버튼 색"])
        for body in ("> FIX 인용", "`FIX 예시`를 쓰세요", "```\nFIX 코드\n```", "FIXED 했습니다", "fix(K-1): 커밋", "FIX", None):
            self.assertEqual(m.parse_fixes(body), [], body)

    def run_requests(self, ctx=None, extra=()):
        view = {"number": 7, "author": {"login": "dev"}, "reviews": [], "comments": [
            {"author": {"login": a}, "body": b, "createdAt": str(i), "url": f"https://gh/pull/7#issuecomment-{i}"}
            for i, (a, b) in enumerate([("dev", "FIX 하나\nFIX 둘"), ("stranger", "FIX 남의 요청"), ("dev", "좋습니다"), *extra], 1)]}
        api = {"comments": [{"id": 50, "body": "FIX 줄", "path": "a.ts", "line": 3, "url": "https://gh/pull/7#discussion_r50", "author": "Owner", "replyTo": 40}],
               "reviews": [{"id": 60, "body": "FIX 리뷰", "path": None, "line": None, "url": "https://gh/pull/7#pullrequestreview-60", "author": "po-kim", "replyTo": None}]}
        with mock.patch.object(m, "_pr_api", lambda n, what: api[what]), mock.patch.object(m, "current_login", lambda: "dev"), \
                mock.patch.object(m, "base_agents", lambda r, c: (AGENTS, [])), mock.patch.object(m, "base_codeowners", lambda r, c: ["owner"]):
            return m.fix_requests(".", ctx or {}, view)

    def test_collects_from_authorized_people_only(self):
        todo, ignored = self.run_requests()
        self.assertEqual({f["id"]: f["items"] for f in todo}, {"r50": ["a.ts:3 — 줄"], "v60": ["리뷰"], "c1": ["하나", "둘"]})
        self.assertEqual(next(f["thread"] for f in todo if f["id"] == "r50"), 40)
        self.assertEqual([i["author"] for i in ignored], ["stranger"])

    def test_done_requests_are_skipped_by_context_or_reply(self):
        todo, _ = self.run_requests({"prFixes": [{"id": "c1", "doneAt": "t"}, {"id": "v60"}]},
                                    [("dev", "수정했습니다\n\n요청: https://gh/pull/7#discussion_r50\n" + m.FIX_DONE)])
        self.assertEqual([f["id"] for f in todo], ["v60"])

    def test_codeowners_come_from_base(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q", "-b", "main")
            (Path(d) / "CODEOWNERS").write_text("* @real @org/team\n", encoding="utf-8")
            git(d, "add", ".")
            git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
            (Path(d) / "CODEOWNERS").write_text("* @attacker\n", encoding="utf-8")
            self.assertEqual(m.base_codeowners(d, {}), ["real"])

    def test_reply_goes_to_the_thread(self):
        ok = subprocess.CompletedProcess([], 0, "", "")
        for thread, path in ((40, "pulls/7/comments/40/replies"), (None, "issues/7/comments")):
            with mock.patch.object(m, "_run", return_value=ok) as run:
                m.reply_fix(7, {"url": "u", "thread": thread}, "수정했습니다")
                self.assertIn(f"repos/{{owner}}/{{repo}}/{path}", run.call_args[0][0])


class TokenTest(unittest.TestCase):
    def test_detects_token_lines(self):
        self.assertTrue(m.contains_approval_token("좋습니다\nAPPROVE plan 3f1b7d5"))
        self.assertTrue(m.contains_approval_token("> `approve spec abcdef0`"))

    def test_ignores_prose_and_placeholder(self):
        self.assertFalse(m.contains_approval_token("plan을 APPROVE plan 형식으로 승인해 주세요"))
        self.assertFalse(m.contains_approval_token("APPROVED"))
        self.assertFalse(m.contains_approval_token("다음 한 줄을 남겨 주세요:\nAPPROVE plan <SHA>\n(SHA = 3f1b7d5)"))

    def test_parse_requires_sha(self):
        self.assertEqual(m.parse_approvals("APPROVE plan\nAPPROVE Spec ABCDEF0"), [("spec", "abcdef0")])


class LintTest(unittest.TestCase):
    def _lint(self, *bodies):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, body in enumerate(bodies):
                f = Path(d, f"a{i}.md")
                f.write_text(body, encoding="utf-8")
                paths.append(str(f))
            return m.lint(paths)

    def test_prose_and_inline_code_pass(self):
        code, out = self._lint("# plan\n\n- `OrderService.cancel()`에 환불 분기를 넣는다\n- 인라인 ``a`b``도 된다\n")
        self.assertEqual((code, out), (0, {"ok": True}))

    def test_fenced_block_fails_with_opening_line_only(self):
        code, out = self._lint("ok\n", "# plan\n\n```ts\nconst a = 1\n```\n\n끝\n")
        self.assertEqual(code, 1)
        self.assertEqual([f["line"] for f in out["findings"]], [3])
        self.assertTrue(out["findings"][0]["file"].endswith("a1.md"))

    def test_fence_inside_list_quote_and_tilde(self):
        code, out = self._lint("1. 순서\n   ```\n   x\n   ```\n> ~~~\n> y\n> ~~~\n- ```sql\n  select 1\n  ```\n")
        self.assertEqual(code, 1)
        self.assertEqual([f["line"] for f in out["findings"]], [2, 5, 8])

    def test_missing_file_is_error(self):
        with self.assertRaises(m.GateError):
            m.lint(["no/such/plan.md"])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "plan.md")
            f.write_text("```\nx\n```\n", encoding="utf-8")
            with mock.patch("builtins.print"):
                self.assertEqual(m.main(["lint", str(f)]), 1)
                self.assertEqual(m.main(["lint", str(Path(d, "none.md"))]), 2)


class LandingBranchTest(unittest.TestCase):
    def test_approvers_come_from_landing_branch(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q", "-b", "main")
            git(d, "config", "user.name", "t")
            git(d, "config", "user.email", "t@t")
            for branch, who in (("main", "lead"), ("feature/K-0", "attacker")):
                if branch != "main":
                    git(d, "checkout", "-q", "-b", branch)
                for name in ("AGENTS.md", "CODEOWNERS"):
                    (Path(d) / name).write_text(f"* @{who}\n", encoding="utf-8")
                git(d, "add", "AGENTS.md", "CODEOWNERS")
                git(d, "commit", "-q", "-m", who)
            ctx = {"baseBranch": "feature/K-0", "landingBranch": "main"}
            self.assertIn("lead", m.base_agents(d, ctx)[0])
            self.assertEqual(m.base_codeowners(d, ctx), ["lead"])


class TableTest(unittest.TestCase):
    def test_parse_table(self):
        t = m.parse_approver_table(AGENTS)
        self.assertEqual(t, {"제품 책임자": ["po-kim"], "기술 책임자": ["tech-lee", "arch-park"]})

    def test_missing_table(self):
        self.assertEqual(m.parse_approver_table("# x\n## 검사\n"), {})

    def test_jira_identity_alongside_login(self):
        md = "## 승인자\n\n| 역할 | 계정 |\n|---|---|\n| 제품 책임자 | @po-kim (jira: po.kim@corp.com) |\n| 기술 책임자 | @tech-lee |\n"
        self.assertEqual(m.parse_approver_table(md), {"제품 책임자": ["po-kim"], "기술 책임자": ["tech-lee"]})
        self.assertEqual(m.parse_approver_jira(md), [{"role": "제품 책임자", "login": "po-kim", "jira": "po.kim@corp.com"}])

    def test_codeowners_skips_teams(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".github").mkdir()
            (Path(d) / ".github" / "CODEOWNERS").write_text("* @owner-a @org/team  # @not-me\n", encoding="utf-8")
            self.assertEqual(m.parse_codeowners(Path(d)), ["owner-a"])


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.cwd = os.getcwd()
        git(self.d, "init", "-q", "-b", "main")
        git(self.d, "config", "user.email", "t@t")
        git(self.d, "config", "user.name", "t")
        Path(self.d, "AGENTS.md").write_text(AGENTS, encoding="utf-8")
        Path(self.d, ".greenlight-context.json").write_text(json.dumps({"branch": "feature/K-1", "level": "L2"}), encoding="utf-8")
        w = Path(self.d, "work", "K-1")
        w.mkdir(parents=True)
        (w / "spec.md").write_text("spec v1", encoding="utf-8")
        (w / "plan.md").write_text("plan v1", encoding="utf-8")
        git(self.d, "add", "AGENTS.md", "work")
        git(self.d, "commit", "-qm", "docs(K-1): spec·plan")
        self.sha = git(self.d, "rev-parse", "--short=7", "HEAD")
        os.chdir(self.d)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def run_check(self, comments, artifact="plan", level=None, risk=None, author="dev-choi", me=""):
        with mock.patch.object(m, "fetch_pr", return_value=pr(comments, author=author)), \
                mock.patch.object(m, "current_login", return_value=me):
            return m.check("K-1", artifact, level, risk)

    def set_questions(self, questions):
        Path(self.d, ".greenlight-context.json").write_text(
            json.dumps({"branch": "feature/K-1", "level": "L2", "questions": questions}), encoding="utf-8")

    def test_self_approver_passes_without_comment(self):
        code, out = self.run_check([], me="dev-choi")
        self.assertEqual(code, 0, out)
        self.assertEqual((out["mode"], out["approver"], out["sha"]), ("self", "dev-choi", self.sha))

    def test_self_approver_blocked_by_unanswered_question(self):
        self.set_questions([{"id": "Q-01", "text": "?", "answer": {"choice": "A"}}, {"id": "Q-02", "text": "?"}])
        code, out = self.run_check([], me="dev-choi")
        self.assertEqual(code, 1)
        self.assertEqual(out["openQuestions"], ["Q-02"])
        self.set_questions([{"id": "Q-01", "text": "?", "answer": {"choice": "A"}}])
        code, out = self.run_check([], me="dev-choi")
        self.assertEqual(code, 0, out)

    def test_self_mode_only_when_current_account_is_an_approver(self):
        # 위험 신호가 있으면 기술 책임자만 승인자다 — 작업 담당자 본인은 통과하지 못한다
        code, _ = self.run_check([], risk=True, me="dev-choi")
        self.assertEqual(code, 1)
        code, out = self.run_check([], risk=True, me="tech-lee")
        self.assertEqual((code, out.get("mode")), (0, "self"))
        # 다른 사람의 PR을 보는 계정, 로그인 계정을 모르는 경우
        self.assertEqual(self.run_check([], me="someone-else")[0], 1)
        self.assertEqual(self.run_check([], me="")[0], 1)

    def test_worker_answers_without_being_listed(self):
        url = "https://x.atlassian.net/browse/K-1?focusedCommentId=10"
        self.set_questions([{"id": "Q-01", "text": "?", "options": [{"label": "A"}, {"label": "B"}],
                             "answer": {"choice": "B", "source": "jira", "url": url, "by": "dev-choi"}}])
        comment = {"author": {"ids": ["acc-me"]}, "body": "ANSWER Q-01 2"}
        me = [{"role": "작업 담당자", "login": "dev-choi", "jira": "acc-me"}]
        with mock.patch.object(m, "jira_comment", return_value=comment), mock.patch.object(m, "worker_accounts", return_value=me):
            self.assertEqual(self.run_check([], me="dev-choi")[0], 0)

    def test_who_can_answer(self):
        with mock.patch.object(m, "current_login", return_value="dev-choi"):
            def who(artifact, agents=AGENTS, **ctx):
                return m.answerers(ctx, agents)({"artifact": artifact})
            self.assertEqual(who("impl", level="L2"), {"dev-choi", "tech-lee", "arch-park"})
            self.assertEqual(who("spec", level="L2"), {"dev-choi", "tech-lee", "arch-park", "po-kim"})
            self.assertEqual(who("spec", level="L3"), {"po-kim"})
            self.assertEqual(who("plan", level="L2", riskSignals=[1]), {"tech-lee", "arch-park"})
            for kw in ({"level": "L3"}, {"level": "L2", "riskSignals": [1]}):   # 표가 없으면 본인
                self.assertEqual(who("spec", "", **kw), {"dev-choi"})

    def test_approver_table_is_read_from_base(self):
        git(self.d, "checkout", "-q", "-b", "feature/K-1")
        Path(self.d, "AGENTS.md").write_text(AGENTS.replace("@tech-lee", "@tech-lee @dev-choi"), encoding="utf-8")
        self.assertEqual(self.run_check([], risk=True, me="dev-choi")[0], 1)
        git(self.d, "commit", "-qam", "승인자 표 수정")
        self.assertEqual(self.run_check([], risk=True, me="dev-choi")[0], 1)

    def test_risk_signals_cannot_be_overridden(self):
        Path(self.d, ".greenlight-context.json").write_text(
            json.dumps({"branch": "feature/K-1", "level": "L2", "riskSignals": [1]}), encoding="utf-8")
        self.assertEqual(self.run_check([], risk=False, me="dev-choi")[0], 1)

    def test_jira_answer_is_checked_against_the_comment(self):
        url = "https://x.atlassian.net/browse/K-1?focusedCommentId=10"
        agents = AGENTS.replace("@po-kim", "@po-kim (jira: acc-po)")
        Path(self.d, "AGENTS.md").write_text(agents, encoding="utf-8")
        git(self.d, "commit", "-qam", "jira 계정")
        self.set_questions([{"id": "Q-01", "text": "?", "options": [{"label": "A"}, {"label": "B"}],
                             "answer": {"choice": "B", "source": "jira", "url": url, "by": "po-kim"}}])

        def code(comment):
            with mock.patch.object(m, "jira_comment", return_value=comment):
                return self.run_check([], me="dev-choi")[0]
        po = {"ids": ["acc-po"]}
        self.assertEqual(code({"author": po, "body": "ANSWER Q-01 2"}), 0)
        self.assertEqual(code({"author": po, "body": "ANSWER Q-01 1"}), 1)
        with mock.patch.object(m, "worker_accounts", return_value=[]):
            self.assertEqual(code({"author": {"ids": ["other"]}, "body": "ANSWER Q-01 2"}), 1)
        self.assertEqual(code(None), 1)

    def test_comment_of_another_site_is_refused(self):
        cli = m._jira_cli()
        cli.load_credentials = lambda: {"JIRA_URL": "https://x.atlassian.net", "JIRA_USERNAME": "u", "JIRA_API_TOKEN": "t"}
        with mock.patch.object(m, "_jira_cli", return_value=cli), self.assertRaises(m.GateError):
            m.jira_comment("https://y.atlassian.net/browse/K-1?focusedCommentId=10")

    def test_self_mode_needs_committed_artifacts(self):
        git(self.d, "rm", "-q", "--cached", "work/K-1/plan.md")
        git(self.d, "commit", "-qm", "plan 빠짐")
        code, out = self.run_check([], me="dev-choi")
        self.assertEqual(code, 1)
        self.assertEqual(out["uncommitted"], ["work/K-1/plan.md"])

    def test_explicit_approval_still_reported_as_such(self):
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")], me="dev-choi")
        self.assertEqual(code, 0, out)
        self.assertNotIn("mode", out)

    def test_l2_plan_by_pr_author(self):
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 0, out)
        self.assertEqual(out["approver"], "dev-choi")
        self.assertEqual(out["files"], ["work/K-1/spec.md", "work/K-1/plan.md"])

    def test_risk_requires_tech_lead(self):
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")], risk=True)
        self.assertEqual(code, 1)
        self.assertEqual(out["rejected"][0]["reason"], "승인자 목록에 없는 계정")
        code, out = self.run_check([("arch-park", f"APPROVE plan {self.sha}")], risk=True)
        self.assertEqual(code, 0, out)

    def test_change_after_approval_invalidates(self):
        Path(self.d, "work", "K-1", "spec.md").write_text("spec v2", encoding="utf-8")
        git(self.d, "commit", "-qam", "docs(K-1): AC 변경")
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 1)
        self.assertIn("work/K-1/spec.md", out["rejected"][0]["reason"])

    def test_unrelated_commit_after_approval_ok(self):
        Path(self.d, "src.txt").write_text("x", encoding="utf-8")
        git(self.d, "add", "src.txt")
        git(self.d, "commit", "-qm", "test(K-1): 실패 테스트")
        code, _ = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 0)

    def test_rebased_branch_keeps_approval_when_artifacts_identical(self):
        # 승인 뒤 다른 base 위로 rebase: 승인 SHA는 이력에서 빠지지만 spec·plan 내용은 같다
        git(self.d, "checkout", "-q", "-b", "other", "HEAD~0")
        git(self.d, "checkout", "-q", "--orphan", "newbase")
        git(self.d, "rm", "-rqf", ".")
        Path(self.d, "base.txt").write_text("b", encoding="utf-8")
        git(self.d, "add", "base.txt")
        git(self.d, "commit", "-qm", "base")
        git(self.d, "checkout", "-q", "other", "--", "AGENTS.md", "work")
        git(self.d, "commit", "-qm", "docs(K-1): spec·plan (rebased)")
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 0, out)
        Path(self.d, "work", "K-1", "plan.md").write_text("plan v2", encoding="utf-8")
        git(self.d, "commit", "-qam", "docs(K-1): plan 수정")
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 1)
        self.assertIn("work/K-1/plan.md", out["rejected"][0]["reason"])

    def test_unknown_sha(self):
        code, out = self.run_check([("dev-choi", "APPROVE plan deadbee")])
        self.assertEqual(code, 1)
        self.assertIn("찾을 수 없다", out["rejected"][0]["reason"])

    def test_wrong_artifact_ignored(self):
        code, out = self.run_check([("dev-choi", f"APPROVE intent {self.sha}")])
        self.assertEqual(code, 1)
        self.assertEqual(out["rejected"], [])

    def test_l3_spec_needs_product_owner(self):
        code, _ = self.run_check([("dev-choi", f"APPROVE spec {self.sha}")], artifact="spec", level="L3")
        self.assertEqual(code, 1)
        code, out = self.run_check([("po-kim", f"APPROVE spec {self.sha}")], artifact="spec", level="L3")
        self.assertEqual(code, 0, out)
        self.assertEqual(out["files"], ["work/K-1/spec.md"])

    def test_l2_spec_rejected_as_usage_error(self):
        with self.assertRaises(m.GateError):
            self.run_check([], artifact="spec")

    def test_l1_has_no_gate(self):
        with self.assertRaises(m.GateError):
            self.run_check([], level="L1")

    def test_no_table_falls_back_with_warning(self):
        Path(self.d, "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
        git(self.d, "commit", "-qam", "표 없음")
        code, out = self.run_check([("dev-choi", f"APPROVE plan {self.sha}")])
        self.assertEqual(code, 0, out)
        self.assertTrue(out["warnings"])

    def test_merged_pr_approval_not_used(self):
        # supersededPrs 없이(start 재오픈 모드를 거치지 않고) 머지된 옛 PR만 있는 경우
        merged = pr([("dev-choi", f"APPROVE plan {self.sha}")], state="MERGED")
        with mock.patch.object(m, "fetch_pr", return_value=merged):
            with self.assertRaises(m.GateError):
                m.check("K-1", "plan", None, None)

    def test_pr_state(self):
        conflicting = pr([], draft=False)
        conflicting["mergeable"] = "CONFLICTING"
        with mock.patch.object(m, "fetch_pr", return_value=conflicting):
            st = m.pr_state("K-1")
            self.assertEqual((st["state"], st["mergeable"]), ("ready", "CONFLICTING"))
        merged = pr([], state="MERGED")
        merged["mergeCommit"] = {"oid": "abc"}
        with mock.patch.object(m, "fetch_pr", return_value=merged):
            self.assertEqual(m.pr_state("K-1")["mergeCommit"], "abc")
        with mock.patch.object(m, "fetch_pr", return_value=None):
            self.assertEqual(m.pr_state("K-1"), {"state": "none"})

    def test_pr_state_merged_into_stack(self):
        def merged(base, at, oid):
            return {**pr([], state="MERGED"), "baseRefName": base, "mergedAt": at, "mergeCommit": {"oid": oid}}

        child = merged("feature/K-0", "2026-12-02T00:00:00Z", "child")
        cases = [
            ("앞 PR이 열려 있다", pr([]), ("merged_to_stack", "child")),
            ("앞 PR이 먼저 머지됐다", merged("main", "2026-12-01T00:00:00Z", "parent"), ("merged_to_stack", "child")),
            ("앞 PR이 나중에 머지됐다", merged("main", "2026-12-03T00:00:00Z", "parent"), ("merged", "parent")),
            ("앞 PR이 없다", None, ("merged_to_stack", "child")),
        ]
        for name, parent, want in cases:
            prs = {"feature/K-0": parent}
            with self.subTest(name), mock.patch.object(m, "fetch_pr", side_effect=lambda b, s=None: prs.get(b, child)):
                st = m.pr_state("K-1")
                self.assertEqual((st["state"], st["mergeCommit"]), want)
        # greenlight-auto-loop의 하위작업: baseBranch가 통합 브랜치여도 기본 브랜치에 들어가야 완료다
        ctx = {"baseBranch": "feature/K-0", "landingBranch": "main"}
        prs = {"feature/K-0": pr([])}
        with mock.patch.object(m, "load_context", return_value=ctx), \
                mock.patch.object(m, "fetch_pr", side_effect=lambda b, s=None: prs.get(b, child)):
            self.assertEqual(m.pr_state("K-1")["state"], "merged_to_stack")
        release = merged("release/1.0", "2026-12-02T00:00:00Z", "rel")
        with mock.patch.object(m, "fetch_pr", return_value=release):
            self.assertEqual(m.pr_state("K-1")["state"], "merged")


class SelectPrTest(unittest.TestCase):
    PRS = [
        {"number": 576, "state": "MERGED", "createdAt": "2026-12-03T09:00:00Z"},
        {"number": 588, "state": "OPEN", "createdAt": "2026-12-04T02:00:00Z"},
        {"number": 590, "state": "CLOSED", "createdAt": "2026-12-04T05:00:00Z"},
    ]

    def test_open_pr_wins_over_newer_closed(self):
        self.assertEqual(m.select_pr(self.PRS)["number"], 588)

    def test_newest_when_none_open(self):
        prs = [p for p in self.PRS if p["state"] != "OPEN"]
        self.assertEqual(m.select_pr(prs)["number"], 590)

    def test_superseded_excluded(self):
        # 재오픈 직후: 머지된 옛 PR만 있고 start가 supersededPrs에 기록했다 → PR 없음
        self.assertIsNone(m.select_pr(self.PRS[:1], [576]))
        self.assertIsNone(m.select_pr([], None))

    def test_reopened_merged_pr_not_reported_as_merged(self):
        # loop sync가 옛 머지 PR을 보고 done을 다시 부르지 않는다
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q", "-b", "main")
            Path(d, ".greenlight-context.json").write_text(
                json.dumps({"branch": "feature/K-1", "supersededPrs": [576]}), encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(d)
            try:
                with mock.patch.object(m, "list_prs", return_value=self.PRS[:1]):
                    self.assertEqual(m.pr_state("K-1"), {"state": "none"})
                    with self.assertRaises(m.GateError):
                        m.check("K-1", "intent", "L3", False)
                    self.assertEqual(m.prior_prs("K-1")["prs"][0]["number"], 576)
                with mock.patch.object(m, "list_prs", return_value=self.PRS[:2]):
                    self.assertFalse(m.prior_prs("K-1")["reopened"])
            finally:
                os.chdir(cwd)


INTENT_OPEN = "# K 의도\n\n## 문제\n\nx\n\n## 미결 질문\n\n- Q1 계정 ID를 어디서 읽나\n- Q2 다르면 저장을 막나\n"
SPEC_BAD = ("# K 명세\n\n## 요구사항\n\n- 선택자를 넣으면 비교한다\n\n## 수용 조건\n\n"
            "- AC-01: 로그인 아이디 위치가 있는 환경에서 다르면 MISMATCHED\n\n## 범위 밖\n\n- 저장 막기\n\n"
            "## 결정 사항\n\n- 없음\n")
SPEC_GOOD = ("# K 명세\n\n## 버그\n\n- 현재 동작: megaone 행에 megazone으로 로그인해도 「사용 가능」\n"
             "- 기대 동작: AC-01\n\n## 수용 조건\n\n"
             "- AC-01 [재현]: 이슈 재현 절차를 기본 설정 그대로 밟으면 계정이 다르다고 보인다\n- AC-02: 같으면 그대로\n\n"
             "## 결정 사항\n\n"
             "- 로그인 창 입력값으로 비교. 결정: @po-kim(https://github.com/o/r/pull/1#issuecomment-1, 2026-12-04)\n"
             "- 다르면 저장을 막는다. 결정: @po-kim(https://github.com/o/r/pull/1#issuecomment-2, 2026-12-04)\n")


class LintSpecTest(unittest.TestCase):
    def test_clar_706_first_spec_fails(self):
        rules = {f["rule"] for f in m.lint_spec("spec.md", SPEC_BAD, "버그", INTENT_OPEN)}
        self.assertEqual(rules, {"bug-section", "repro-ac", "open-questions"})

    def test_fixed_spec_passes(self):
        self.assertEqual(m.lint_spec("spec.md", SPEC_GOOD, "Bug", INTENT_OPEN), [])

    def test_template_placeholder_bug_section_fails(self):
        spec = SPEC_GOOD.replace("megaone 행에 megazone으로 로그인해도 「사용 가능」", "재현 방법과 실제 결과")
        self.assertEqual([f["rule"] for f in m.lint_spec("spec.md", spec, "버그", None)], ["bug-section"])

    def test_non_bug_skips_bug_rules_and_no_questions_skip_decisions(self):
        self.assertEqual(m.lint_spec("spec.md", SPEC_BAD, "작업", None), [])
        intent = INTENT_OPEN.split("## 미결 질문")[0] + "## 미결 질문\n\n- 없음\n"
        self.assertEqual(m.lint_spec("spec.md", SPEC_BAD, "작업", intent), [])

    def test_decision_without_comment_url_flagged(self):
        spec = SPEC_GOOD.replace("@po-kim(https://github.com/o/r/pull/1#issuecomment-2, 2026-12-04)", "에이전트 제안")
        rules = [f["rule"] for f in m.lint_spec("spec.md", spec, "버그", INTENT_OPEN)]
        self.assertEqual(rules, ["decision-format", "open-questions"])

    def test_jira_and_delegated_decisions_pass_lint_and_warn_in_check(self):
        """refine이 Jira로 받은 답·사전 위임도 결정 기록이다 — 형식 검사 통과, PR 밖 URL이라 check는 경고만."""
        jira = "https://x.atlassian.net/browse/K-1?focusedCommentId=10"
        spec = (SPEC_GOOD.replace("https://github.com/o/r/pull/1#issuecomment-1", jira)
                .replace("https://github.com/o/r/pull/1#issuecomment-2, 2026-12-04)", jira + ", 2026-12-04) — 위임"))
        self.assertEqual(m.lint_spec("spec.md", spec, "Bug", INTENT_OPEN), [])
        agents = "## 승인자\n\n| 역할 | 담당 |\n|---|---|\n| 제품 책임자 | @po-kim (jira: acc-po) |\n"
        comment = {"author": {"ids": ["acc-po"]}, "body": "ANSWER Q-01 1"}
        with mock.patch.object(m, "jira_comment", return_value=comment):
            self.assertEqual(m.decision_errors(spec, {"number": 1, "comments": []}, agents), ([], []))
            self.assertEqual(len(m.decision_errors(spec.replace("@po-kim", "@other"), {"number": 1}, agents)[0]), 2)
        with mock.patch.object(m, "jira_comment", return_value=None):
            self.assertIn("Jira에 없다", m.decision_errors(spec, {"number": 1}, agents)[0][0])

    def test_cli_key_reads_issuetype_and_intent(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q", "-b", "main")
            Path(d, ".greenlight-context.json").write_text(json.dumps({"cachedIssue": {"issuetype": "버그"}}), encoding="utf-8")
            w = Path(d, "work", "K-1")
            w.mkdir(parents=True)
            (w / "intent.md").write_text(INTENT_OPEN, encoding="utf-8")
            (w / "spec.md").write_text(SPEC_BAD, encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(d)
            try:
                with mock.patch("builtins.print"):
                    self.assertEqual(m.main(["lint", "--key", "K-1", "work/K-1/spec.md"]), 1)
                    self.assertEqual(m.main(["lint", "work/K-1/spec.md"]), 0)  # --key 없으면 코드 블록만
                # cachedIssue가 없으면 건너뛰지 않고 막는다
                Path(d, ".greenlight-context.json").write_text("{}", encoding="utf-8")
                code, out = m.lint(["work/K-1/spec.md"], "K-1")
                self.assertEqual(code, 1)
                self.assertIn("no-issue-cache", [f.get("rule") for f in out["findings"]])
            finally:
                os.chdir(cwd)

    def test_none_with_explanation_is_not_a_question(self):
        for line in ("- 없음. 이슈에 PM 결정 절이 없다", "- 없음 (spec에서 다룰 것 없음)", "- 해당 없음: 단순 버그", "- 없음"):
            intent = "## 미결 질문\n\n" + line + "\n"
            self.assertEqual(m.lint_spec("spec.md", SPEC_BAD, "작업", intent), [], line)
        intent = "## 미결 질문\n\n- 없음으로 표시된 행을 숨길지\n"
        self.assertEqual([f["rule"] for f in m.lint_spec("spec.md", SPEC_BAD, "작업", intent)], ["open-questions"])


class DecisionAuthenticityTest(unittest.TestCase):
    PR = {"number": 1, "comments": [
        {"author": {"login": "po-kim"}, "body": "1번은 입력값으로", "url": "https://github.com/o/r/pull/1#issuecomment-1"},
        {"author": {"login": "dev-choi"}, "body": "2번은 막자", "url": "https://github.com/o/r/pull/1#issuecomment-2"},
    ], "reviews": []}

    def test_matching_comment_passes(self):
        spec = SPEC_GOOD.replace("issuecomment-2, ", "issuecomment-1, ")
        self.assertEqual(m.decision_errors(spec, self.PR), ([], []))

    def test_wrong_author_and_missing_comment(self):
        errs, _ = m.decision_errors(SPEC_GOOD, self.PR)  # 2번 코멘트 작성자는 dev-choi
        self.assertEqual(len(errs), 1)
        self.assertIn("@dev-choi", errs[0])
        spec = SPEC_GOOD.replace("issuecomment-2, ", "issuecomment-9, ")
        self.assertIn("없다", m.decision_errors(spec, self.PR)[0][0])

    def test_other_pr_url_is_warning(self):
        spec = SPEC_GOOD.replace("pull/1#issuecomment-2", "pull/2#issuecomment-2")
        errs, warns = m.decision_errors(spec, self.PR)
        self.assertEqual((errs, len(warns)), ([], 1))


if __name__ == "__main__":
    unittest.main()
