"""tests/test_pms_cli.py — pms-cli.py 단위 테스트 (HTTP는 mock)

실행: python -m unittest tests.test_pms_cli
"""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("jira_cli", REPO_ROOT / "scripts" / "pms-cli.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)  # type: ignore[union-attr]

CREDS = {"JIRA_URL": "https://x.atlassian.net/", "JIRA_USERNAME": "u@x", "JIRA_API_TOKEN": "t", "JIRA_DEFAULT_PROJECT": None}


class MdToWikiTest(unittest.TestCase):
    def test_headings_bold_code_link(self):
        out = m.jira.md_to_wiki("## Title\n**b**: `x` [l](https://e.com)")
        self.assertEqual(out, "h2. Title\n*b*: {{x}} [l|https://e.com]")

    def test_table_drops_separator_and_marks_header(self):
        out = m.jira.md_to_wiki("| a | b |\n|---|---|\n| 1 | 2 |")
        self.assertEqual(out, "||a||b||\n|1|2|")

    def test_code_fence_passthrough(self):
        out = m.jira.md_to_wiki("```bash\n**not bold** `raw`\n```")
        self.assertEqual(out, "{code:bash}\n**not bold** `raw`\n{code}")

    def test_bullets_nested_and_numbered_and_rule(self):
        out = m.jira.md_to_wiki("- a\n  - b\n1. c\n---")
        self.assertEqual(out, "* a\n** b\n# c\n----")


class CompactTest(unittest.TestCase):
    def test_compact_issue_whitelist(self):
        issue = {"key": "K-1", "fields": {"summary": "s", "status": {"name": "Done"}, "issuetype": {"name": "Task"},
                                          "priority": {"name": "P"}, "assignee": {"displayName": "Me", "avatarUrls": {"x": "y"}},
                                          "reporter": {"displayName": "R"}, "parent": {"key": "K-0"}, "labels": ["l"],
                                          "description": "d", "worklog": {"total": 3}}}
        out = m.jira.compact_issue(issue)
        self.assertEqual(out, {"key": "K-1", "summary": "s", "status": "Done", "issuetype": "Task", "priority": "P",
                               "assignee": "Me", "parent": "K-0", "labels": ["l"], "description": "d"})
        self.assertNotIn("reporter", json.dumps(out))


class CredentialsTest(unittest.TestCase):
    def test_env_when_no_context_block(self):
        with mock.patch.dict(os.environ, {"JIRA_URL": "u", "JIRA_USERNAME": "n", "JIRA_API_TOKEN": "t"}),                 mock.patch.object(m, "_creds_from_context", return_value=None),                 mock.patch.object(m, "_persist_to_context"):
            c = m.load_credentials()
        self.assertEqual((c["JIRA_URL"], c["JIRA_API_TOKEN"]), ("u", "t"))

    def test_mcp_json_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".mcp.json").write_text(json.dumps(
                {"mcpServers": {"atlassian": {"env": {"JIRA_URL": "m", "JIRA_USERNAME": "n", "JIRA_API_TOKEN": "t",
                                                        "JIRA_DEFAULT_PROJECT": "MAE"}}}}), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith("JIRA_")}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getcwd", return_value=tmp), \
                    mock.patch.object(m, "_git_toplevel", return_value=None), \
                    mock.patch.object(os.path, "expanduser", return_value=tmp):
                c = m.load_credentials()
        self.assertEqual(c["JIRA_URL"], "m")
        self.assertEqual(c["JIRA_DEFAULT_PROJECT"], "MAE")


class ContextCredentialsTest(unittest.TestCase):
    def test_context_jira_block_wins_over_mcp_files_and_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith("JIRA_")}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getcwd", return_value=tmp), \
                    mock.patch.object(m, "_git_toplevel", return_value=tmp), mock.patch.object(m, "_git_main_root", return_value=tmp), \
                    mock.patch.object(os.path, "expanduser", return_value=tmp):
                (Path(tmp) / ".gitignore").write_text(".greenlight-context.json\n", encoding="utf-8")
                out = m.cmd_config(None, ["set", "https://c.atlassian.net/", "u@c", "tok-1234567890", "MAE"], {})
                self.assertTrue(out["gitignored"]); self.assertFalse(out["gitignoreUpdated"])
                shown = m.cmd_config(None, ["show"], {})
                self.assertNotIn("tok-1234567890", json.dumps(shown))
                self.assertEqual(shown["url"], "https://c.atlassian.net")
                # 레거시 .mcp.json이 있어도 context 블록이 우선
                (Path(tmp) / ".mcp.json").write_text(json.dumps({"mcpServers": {"atlassian": {"env": {
                    "JIRA_URL": "legacy", "JIRA_USERNAME": "l", "JIRA_API_TOKEN": "l"}}}}), encoding="utf-8")
                c = m.load_credentials()
        self.assertEqual(c["JIRA_URL"], "https://c.atlassian.net")
        self.assertEqual(c["JIRA_API_TOKEN"], "tok-1234567890")
        self.assertEqual(c["JIRA_DEFAULT_PROJECT"], "MAE")


class AutoMigrateTest(unittest.TestCase):
    def test_legacy_mcp_creds_are_persisted_into_context_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".gitignore").write_text(".greenlight-context.json\n", encoding="utf-8")
            (Path(tmp) / ".mcp.json").write_text(json.dumps({"mcpServers": {"atlassian": {"env": {
                "JIRA_URL": "https://m.atlassian.net", "JIRA_USERNAME": "n", "JIRA_API_TOKEN": "t", "JIRA_DEFAULT_PROJECT": "MAE"}}}}), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith("JIRA_")}
            err = io.StringIO()
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getcwd", return_value=tmp), \
                    mock.patch.object(m, "_git_toplevel", return_value=tmp), mock.patch.object(m, "_git_main_root", return_value=tmp), \
                    mock.patch.object(os.path, "expanduser", return_value=tmp), mock.patch.object(sys, "stderr", err):
                c1 = m.load_credentials()
                ctx = json.loads((Path(tmp) / ".greenlight-context.json").read_text(encoding="utf-8"))
                (Path(tmp) / ".mcp.json").unlink()   # 레거시 제거 후에도 context만으로 동작
                c2 = m.load_credentials()
                keys = json.loads((Path(tmp) / ".greenlight-credentials.json").read_text(encoding="utf-8"))
        self.assertEqual(ctx["jira"], {"url": "https://m.atlassian.net", "username": "n", "project": "MAE"})
        self.assertEqual(keys, {"jira": {"apiToken": "t"}})
        self.assertEqual(c1["JIRA_API_TOKEN"], c2["JIRA_API_TOKEN"])
        self.assertIn("기입", err.getvalue())

    def test_persist_adds_gitignore_entry_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith("JIRA_")}
            env.update({"JIRA_URL": "u", "JIRA_USERNAME": "n", "JIRA_API_TOKEN": "t"})
            err = io.StringIO()
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(os, "getcwd", return_value=tmp), \
                    mock.patch.object(m, "_git_toplevel", return_value=tmp), mock.patch.object(m, "_git_main_root", return_value=tmp), \
                    mock.patch.object(sys, "stderr", err):
                c = m.load_credentials()
            gi = (Path(tmp) / ".gitignore").read_text(encoding="utf-8")
            keys = json.loads((Path(tmp) / ".greenlight-credentials.json").read_text(encoding="utf-8"))
        self.assertEqual(c["JIRA_URL"], "u")
        self.assertIn(".greenlight-context.json", gi.splitlines())
        self.assertEqual(keys["jira"]["apiToken"], "t")
        self.assertIn(".gitignore에 .greenlight-context.json 추가함", err.getvalue())


class CommandTest(unittest.TestCase):
    def _client(self, responses):
        c = m.Client(CREDS)
        calls = []

        def fake(method, path, body=None, query=None, raw_body=None, extra_headers=None, binary=False):
            calls.append((method, path, body, query))
            return responses.pop(0)

        c.request = fake
        return c, calls

    def test_search_injects_default_project_and_compacts(self):
        c, calls = self._client([{"issues": [{"key": "MAE-1", "fields": {"summary": "s", "status": {"name": "To Do"}}}], "isLast": True}])
        c.default_project = "MAE"
        out = m.cmd_search(c, ["assignee = currentUser()"], {})
        self.assertEqual(calls[0][1], "/rest/api/3/search/jql")
        self.assertEqual(calls[0][3]["jql"], "project = MAE AND (assignee = currentUser())")
        self.assertEqual(out[0]["key"], "MAE-1")

    def test_search_keeps_order_by_outside_parentheses(self):
        c, calls = self._client([{"issues": [], "isLast": True}])
        c.default_project = "MAE"
        m.cmd_search(c, ["parent = MAE-1 AND status != Done ORDER BY created ASC"], {})
        self.assertEqual(calls[0][3]["jql"], "project = MAE AND (parent = MAE-1 AND status != Done) ORDER BY created ASC")

    def test_search_does_not_reinject_when_project_given(self):
        for jql in ('project = MAE AND issuetype = Epic', 'project = "MAE"', "project=MAE", "project in (MAE, OPS) AND x = 1"):
            with self.subTest(jql=jql):
                c, calls = self._client([{"issues": [], "isLast": True}])
                c.default_project = "MAE"
                m.cmd_search(c, [jql], {})
                self.assertEqual(calls[0][3]["jql"], jql)

    def test_search_injects_when_project_only_excluded(self):
        c, calls = self._client([{"issues": [], "isLast": True}])
        c.default_project = "MAE"
        m.cmd_search(c, ["project != OPS AND projectType = software"], {})
        self.assertEqual(calls[0][3]["jql"], "project = MAE AND (project != OPS AND projectType = software)")

    def test_find_builds_jql(self):
        c, calls = self._client([{"issues": [], "isLast": True}] * 2)
        c.default_project = "MAE"
        for argv in (["--mine", "--open"], ["--type", "Epic", "--text", 'a"b', "--parent", "MAE-1", "--sprint", "7", "--sort", "created"]):
            _, a, opt = m.parse_argv(["find", *argv])
            m.cmd_find(c, a, opt)
        self.assertEqual([x[3]["jql"] for x in calls], [
            "project = MAE AND (assignee = currentUser() AND statusCategory != Done) ORDER BY priority DESC, created ASC",
            'project = MAE AND (parent = "MAE-1" AND issuetype = "Epic" AND summary ~ "a\\"b" AND sprint = "7") ORDER BY created DESC'])

    def test_find_needs_a_known_condition(self):
        c, calls = self._client([])
        for argv in ([], ["--sort", "priority"], ["--mine", "--sort", "nope"], ["assignee = me"]):
            _, a, opt = m.parse_argv(["find", *argv])
            with self.assertRaises(SystemExit):
                m.cmd_find(c, a, opt)
        self.assertEqual(calls, [])

    def test_children_hides_jira_json(self):
        def st(k):
            return {"status": {"statusCategory": {"key": k}}}
        links = [{"type": {"name": "Blocks"}, "inwardIssue": {"key": "K-2", "fields": st("done")}},
                 {"type": {"name": "Blocks"}, "outwardIssue": {"key": "K-3", "fields": st("new")}},
                 {"type": {"name": "Relates"}, "inwardIssue": {"key": "K-4", "fields": st("new")}}]
        c, _ = self._client([{"issues": [{"key": "K-1", "fields": {"summary": "s", "labels": ["sdlc-L1"], "issuelinks": links, **st("new"),
                                                                   "subtasks": [{"key": "K-9", "fields": st("done")}]}}], "isLast": True}])
        self.assertEqual(m.cmd_children(c, ["K-0"], {}), [
            {"key": "K-1", "summary": "s", "done": False, "labels": ["sdlc-L1"], "blockers": [{"key": "K-2", "done": True}],
             "children": [{"key": "K-9", "done": True}]}])

    def test_comment_by_url_only_reads_the_configured_site(self):
        c, calls = self._client([{"id": "10", "body": "b", "created": "t", "author": {"accountId": "ACC", "displayName": "x"}}])
        url = "https://x.atlassian.net/browse/K-1?focusedCommentId=10"
        self.assertEqual(m.comment_by_url(c, url), {"id": "10", "url": url, "body": "b", "created": "t", "author": {"ids": ["acc"], "name": "x"}})
        for bad in (url.replace("x.atl", "y.atl"), "https://github.com/o/r/pull/1#issuecomment-1"):
            with self.assertRaises(ValueError):
                m.comment_by_url(c, bad)
        self.assertEqual(len(calls), 1)

    def test_transition_by_name_resolves_id(self):
        c, calls = self._client([{"transitions": [{"id": "31", "name": "검토 중", "to": {"name": "검토 중"}}]}, {},
                                 {"fields": {"status": {"name": "검토 중"}}}])
        out = m.cmd_transition(c, ["MAE-1", "검토 중"], {})
        self.assertEqual(calls[1][2], {"transition": {"id": "31"}})
        self.assertEqual(out, {"key": "MAE-1", "status": "검토 중"})

    def test_link_stores_first_issue_as_blocker(self):
        """Jira는 inwardIssue를 막는 쪽으로 저장한다 — 뒤집으면 하위작업 순서가 반대가 된다"""
        c = m.Client(CREDS)
        with mock.patch.object(c, "request", return_value=None) as req:
            m.jira.link(c, "Blocks", "K-1", "K-2")
        body = req.call_args.kwargs["body"]
        self.assertEqual((body["inwardIssue"], body["outwardIssue"]), ({"key": "K-1"}, {"key": "K-2"}))

    def test_comment_converts_markdown(self):
        c, calls = self._client([{"id": "1", "created": "now"}])
        m.cmd_comment(c, ["MAE-1", "## T\n- x"], {})
        self.assertEqual(calls[0][2], {"body": "h2. T\n* x"})

    def test_attach_artifact_prefixes_name_and_replaces_own_old(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "spec.md"
            f.write_text("x", encoding="utf-8")
            c, calls = self._client([
                {"accountId": "me"},
                {"fields": {"attachment": [
                    {"id": "1", "filename": "MAE-1.spec.md", "author": {"accountId": "me"}},
                    {"id": "2", "filename": "MAE-1.spec.md", "author": {"accountId": "other"}},
                    {"id": "3", "filename": "spec.md", "author": {"accountId": "me"}}]}},
                {},
                [{"id": "9"}],
            ])
            out = m.cmd_attach(c, ["MAE-1", str(f)], {"artifact": True})
        self.assertEqual([x[:2] for x in calls[2:3]], [("DELETE", "/rest/api/2/attachment/1")])
        self.assertEqual(out, [{"file": "MAE-1.spec.md", "id": "9"}])

    def test_comment_rejects_approval_token(self):
        c, calls = self._client([])
        with self.assertRaises(SystemExit):
            m.cmd_comment(c, ["MAE-1", "검토 결과\nAPPROVE plan 3f1b7d5"], {})
        self.assertEqual(calls, [])

    def test_get_compacts_attachments(self):
        c, calls = self._client([{"key": "MAE-1", "fields": {"summary": "s", "attachment": [
            {"id": "10", "filename": "ui.png", "mimeType": "image/png", "size": 5, "author": {"displayName": "x"},
             "content": "https://x/c/10"}]}}])
        out = m.cmd_get(c, ["MAE-1"], {})
        self.assertIn("attachment", calls[0][3]["fields"])
        self.assertEqual(out["attachments"], [{"id": "10", "filename": "ui.png", "mimeType": "image/png", "size": 5}])

    def test_download_writes_file_by_filename(self):
        c, calls = self._client([{"filename": "spec.pdf", "mimeType": "application/pdf", "size": 3,
                                  "content": "https://x.atlassian.net/rest/api/2/attachment/content/10"}, b"PDF"])
        with tempfile.TemporaryDirectory() as d:
            out = m.cmd_download(c, [d, "10"], {})
            with open(out[0]["path"], "rb") as f:
                self.assertEqual(f.read(), b"PDF")
        self.assertEqual(calls[1][1], "https://x.atlassian.net/rest/api/2/attachment/content/10")
        self.assertEqual(os.path.basename(out[0]["path"]), "spec.pdf")

    def test_http_error_exit_code_and_message(self):
        with mock.patch.object(m, "load_credentials", return_value=CREDS), \
                mock.patch.object(m.Client, "request", side_effect=m.JiraError(401, "Unauthorized", '{"errorMessages":["bad"]}')):
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                rc = m.main(["get", "MAE-1"])
        self.assertEqual(rc, 1)
        self.assertIn("401 Unauthorized", err.getvalue())

    def test_missing_arg_exit_2(self):
        with mock.patch.object(m, "load_credentials", return_value=CREDS):
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                rc = m.main(["get"])
        self.assertEqual(rc, 2)


AGENTS_JIRA = """# 프로젝트

## 승인자

| 역할 | 계정 |
|---|---|
| 제품 책임자 | @po-kim (jira: po.kim@corp.com) |
| 기술 책임자 | @tech-lee (jira: 5b10ac8d82e05b22cc7d4ef5), @dev-park |
"""


def _q(qid, cls="blocking", asked="2026-12-17T01:00:00Z"):
    return {"id": qid, "text": f"{qid}?", "artifact": "spec" if cls == "blocking" else "plan", "via": "jira", "origin": "refine", "class": cls, "askedAt": asked,
            "options": [{"label": "권장안"}, {"label": "대안"}]}


def _cm(cid, body, email=None, account=None, created="2026-12-17T11:00:00.000+0900"):
    return {"id": cid, "body": body, "created": created,
            "author": {"displayName": "x", "emailAddress": email, "accountId": account or "acc-" + cid}}


def _view(cm):
    return m.jira.comment_view("https://x", "T-1", cm)


class AnswersPullTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "AGENTS.md").write_text(AGENTS_JIRA, encoding="utf-8")
        self.ctx = self.root / ".greenlight-context.json"
        load = m._load_script

        def no_network(name):
            mod = load(name)
            if name == "sdlc-gate.py":
                mod.current_login = lambda: "dev-park"   # 실제 gh 계정을 읽지 않는다
            return mod
        patcher = mock.patch.object(m, "_load_script", no_network)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.dir.cleanup()

    def pull(self, questions, comments):
        self.ctx.write_text(json.dumps({"taskId": "T-1", "questions": questions}), encoding="utf-8")
        c = m.Client(CREDS)
        c.request = lambda method, path, **k: {"accountId": "ACC-ME"} if path.endswith("/myself") else {"comments": comments}
        out = m.cmd_answers(c, ["pull", "T-1"], {"ctx": str(self.ctx)})
        return out, json.loads(self.ctx.read_text(encoding="utf-8"))["questions"]

    def test_answer_from_mapped_approver_is_recorded(self):
        out, qs = self.pull([_q("Q-01"), _q("Q-02")],
                            [_cm("10", "ANSWER Q-01 2 메모: 팀 리뷰 요청은 빼 주세요", email="PO.KIM@corp.com")])
        self.assertEqual(out["applied"], ["Q-01"])
        self.assertEqual((out["all_answered"], out["open"]), (False, ["Q-02"]))
        a = qs[0]["answer"]
        self.assertEqual((a["choice"], a["note"], a["source"], a["by"]), ("대안", "팀 리뷰 요청은 빼 주세요", "jira", "po-kim"))
        self.assertEqual(a["url"], "https://x.atlassian.net/browse/T-1?focusedCommentId=10")
        self.assertIn("answeredAt", qs[0])

    def test_worker_answers_own_task_without_table(self):
        (self.root / "AGENTS.md").write_text("# 안내\n", encoding="utf-8")
        out, qs = self.pull([_q("Q-01")], [_cm("14", "ANSWER Q-01 2", account="acc-me")])
        self.assertEqual((out["all_answered"], qs[0]["answer"]["by"]), (True, "dev-park"))
        out, _ = self.pull([_q("Q-01")], [_cm("15", "ANSWER Q-01 2", account="someone")])
        self.assertEqual((out["all_answered"], len(out["ignored"])), (False, 1))

    def test_unmapped_author_and_old_comment_ignored(self):
        out, qs = self.pull([_q("Q-01")], [
            _cm("11", "ANSWER Q-01 1", email="someone@corp.com"),
            _cm("12", "ANSWER Q-01 1", account="5b10ac8d82e05b22cc7d4ef5", created="2026-12-17T09:00:00.000+0900"),
        ])
        self.assertEqual(out["applied"], [])
        self.assertEqual(len(out["ignored"]), 2)
        self.assertNotIn("answer", qs[0])

    def test_delegation_answers_only_defaultable(self):
        out, qs = self.pull([_q("Q-01", "defaultable"), _q("Q-02", "blocking")],
                            [_cm("13", "진행합니다\nDELEGATE defaultable", account="5b10ac8d82e05b22cc7d4ef5")])
        self.assertEqual((out["delegated"], out["open"]), (["Q-01"], ["Q-02"]))
        self.assertEqual((qs[0]["answer"]["choice"], qs[0]["answer"]["source"], qs[0]["answer"]["by"]),
                         ("권장안", "delegated", "tech-lee"))

    def _collect(self, body, q=None, **kw):
        approvers = [{"role": "제품 책임자", "login": "po-kim", "jira": "po"}]
        return m.collect_answers([q or _q("Q-01"), _q("Q-02")], [_view(_cm("20", body, account="po"))], approvers, **kw)

    def test_ask_posts_once_and_records_url(self):
        qs = [{**_q("Q-01"), "via": "session"}, _q("Q-02", "defaultable"), {**_q("Q-03"), "answer": {"choice": "대안"}}]
        self.ctx.write_text(json.dumps({"taskId": "T-1", "level": "L2", "questions": qs}), encoding="utf-8")
        posted = []
        c = m.Client(CREDS)
        c.request = lambda method, path, body=None, **k: posted.append(body["body"]) or {"id": "77"}
        ask = lambda **o: m.cmd_answers(c, ["ask", "T-1"], {"ctx": str(self.ctx), **o})
        self.assertEqual(ask()["asked"], ["Q-02"])
        self.assertEqual(ask(all=True)["asked"], ["Q-01"])
        self.assertEqual(ask(all=True), {"key": "T-1", "asked": [], "url": None})
        self.assertEqual(len(posted), 2)
        self.assertIn("@tech-lee", posted[0])
        self.assertEqual(m.parse_answers("\n".join(posted)), ([], False, []))   # 안내문이 답으로 읽히지 않는다
        saved = json.loads(self.ctx.read_text(encoding="utf-8"))["questions"]
        self.assertEqual([(q["via"], q.get("commentUrl", "")[-2:]) for q in saved], [("jira", "77"), ("jira", "77"), ("jira", "")])

    def test_answer_line_variants(self):
        for body in ("ANSWER Q-01 2\r\nANSWER Q-02 1\r\n", "{{ANSWER Q-01 2}}\n* ANSWER Q-02 1", "> ANSWER Q-01: 2\n1. ANSWER Q-2 1번",
                     "ANSWER Q-01 2 좋습니다\nanswer q-02 1.",
                     "[~accountid:712020:abc-1] ANSWER Q-01 2\n[~accountid:712020:abc-1] {{ANSWER Q-02 1}}"):
            entries, _, ignored = self._collect(body)
            self.assertEqual([(e["id"], e["answer"]["choice"]) for e in entries], [("Q-01", "대안"), ("Q-02", "권장안")], body)
            self.assertEqual(ignored, [], body)

    def test_unclear_answer_is_reported_not_guessed(self):
        for body in ("ANSWER Q-01 1 말고 2", "ANSWER Q-01 1 또는 2", "ANSWER Q-01 권장안으로"):
            entries, _, ignored = self._collect(body)
            self.assertEqual(entries, [], body)
            self.assertIn("형식을 읽지 못했다", ignored[0]["reason"], body)

    def test_delegation_needs_exact_line_after_question_and_no_risk(self):
        q = _q("Q-01", "defaultable")
        self.assertEqual(self._collect("DELEGATE defaultable", q)[1], ["Q-01"])
        self.assertEqual(self._collect("DELEGATE defaultable 하지 마세요", q)[1], [])
        self.assertEqual(self._collect("DELEGATE defaultable", _q("Q-01", "defaultable", asked="2026-12-18T01:00:00Z"))[1], [])
        self.assertEqual(self._collect("DELEGATE defaultable", q, risk=True)[1], [])

    def test_only_approver_of_artifact_can_answer(self):
        entries, _, ignored = self._collect("ANSWER Q-01 1", {**_q("Q-01"), "artifact": "plan"}, allowed=lambda q: {"tech-lee"})
        self.assertEqual(entries, [])
        self.assertIn("승인자가 아니다", ignored[0]["reason"])

    def test_changed_answer_is_reported(self):
        q = {**_q("Q-01"), "answer": {"choice": "권장안"}, "answeredAt": "2026-12-17T01:30:00Z"}
        entries, _, ignored = self._collect("ANSWER Q-01 2", q)
        self.assertEqual(entries, [])
        self.assertIn("이미 다른 답", ignored[0]["reason"])

    def test_reads_every_comment_page(self):
        pages = {0: [_cm(str(i), "잡담") for i in range(100)], 100: [_cm("999", "ANSWER Q-01 1")]}
        c = m.Client(CREDS)
        c.request = lambda method, path, query: {"comments": pages[query["startAt"]], "total": 101}
        self.assertEqual(len(m.jira.comments(c, "T-1")), 101)

    def test_comment_rejects_answer_and_delegate_lines(self):
        c, calls = CommandTest._client(self, [])
        for body in ("답합니다\nANSWER Q-01 1", "DELEGATE defaultable", "- ANSWER Q-01 1", "1. `ANSWER Q-01 1`", "* DELEGATE defaultable",
                     "ANSWER Q-01 권장안"):
            with self.assertRaises(SystemExit):
                m.cmd_comment(c, ["T-1", body], {})
        self.assertEqual(calls, [])

    def test_comment_rejects_fix_lines(self):
        c, calls = CommandTest._client(self, [])
        for body in ("FIX 문구를 고친다", "- FIX: 문구", "[~accountid:1] FIX 문구"):
            with self.assertRaises(SystemExit):
                m.cmd_comment(c, ["T-1", body], {})
        self.assertEqual(calls, [])


class FixesPullTest(unittest.TestCase):
    ME = [{"role": "작업 담당자", "login": "dev", "jira": "me"}]

    def pull(self, *comments):
        return m.collect_fixes([_view(cm) for cm in comments], self.ME, m.jira.comment_refs)

    def test_reads_requests_with_continuation_and_mention(self):
        todo, ignored = self.pull(_cm("7", "검증 결과를 봤습니다.\n\n[~accountid:9] FIX 재검증 작업을 넣는다\nAC-12, AC-17\n\nFIX: 30분 미만 예약은 점검하지 않는다\n\n고맙습니다", account="me"))
        self.assertEqual(ignored, [])
        self.assertEqual(todo, [{"id": "j7", "url": "https://x/browse/T-1?focusedCommentId=7", "thread": None,
                                 "items": ["재검증 작업을 넣는다 AC-12, AC-17", "30분 미만 예약은 점검하지 않는다"]}])

    def test_ignores_other_authors_and_lowercase(self):
        todo, ignored = self.pull(_cm("7", "FIX 문구", account="stranger"), _cm("8", "fix 문구\nFix the bug", account="me"))
        self.assertEqual((todo, len(ignored)), ([], 1))

    def test_answered_request_is_done(self):
        reply = _cm("8", "h2. Fix Result\n\n수정했습니다: abc1234.\n\n요청: https://x/browse/T-1?focusedCommentId=7".replace("h2. ", "## "), account="me")
        self.assertEqual(self.pull(_cm("7", "FIX 문구", account="me"), reply)[0], [])

    def test_reply_is_a_comment_the_reader_recognizes(self):
        c, calls = CommandTest._client(self, [{"id": "8"}])
        m.fix_reply(c, "T-1", "https://x/browse/T-1?focusedCommentId=7", "수정했습니다: abc1234.")
        body = calls[0][2]["body"]
        self.assertEqual(self.pull(_cm("7", "FIX 문구", account="me"), _cm("8", body, account="me"))[0], [])


    def test_issue_missing_in_jira_has_no_requests(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = Path(d) / ".greenlight-context.json"
            ctx.write_text("{}", encoding="utf-8")
            c = m.Client(CREDS)

            def missing(*a, **k):
                raise m.JiraError(404, "Not Found", "")
            c.request = missing
            self.assertEqual(m.cmd_fixes(c, ["pull", "T-1"], {"ctx": str(ctx)})["fixes"], [])

if __name__ == "__main__":
    unittest.main()
