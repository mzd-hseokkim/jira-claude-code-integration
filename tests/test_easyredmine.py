"""tests/test_easyredmine.py — pms/easyredmine.py와 Easy Redmine 설정 테스트. 응답은 API 문서의 형식을 본뜬 가짜다.

실행: python -m unittest tests.test_easyredmine
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _load("jira_cli_rm", "pms-cli.py")
gate = _load("sdlc_gate_rm", "sdlc-gate.py")
rm = m.easyredmine
BASE = "https://pm.example.com"
CREDS = {"PMS": "easyredmine", "JIRA_URL": BASE + "/", "API_KEY": "secret-key", "JIRA_DEFAULT_PROJECT": None}
OPEN, CLOSED = {"id": 1, "name": "신규", "is_closed": False}, {"id": 5, "name": "완료", "is_closed": True}


def issue(i, **over):
    return {"id": i, "subject": f"이슈 {i}", "status": OPEN, "tracker": {"id": 2, "name": "작업"}, "priority": {"id": 11, "name": "보통"},
            "project": {"id": 7, "name": "P"}, "created_on": f"2026-12-01T00:00:{i % 60:02d}Z", **over}


def client(routes, **conf):
    """routes: 경로 → 응답 또는 (query → 응답). 없는 경로는 404."""
    c = m.Client({**CREDS, **conf})
    calls = []

    def fake(method, path, body=None, query=None, raw_body=None, extra_headers=None, binary=False):
        assert method == "GET", f"조회 테스트인데 {method}를 보냈다"
        calls.append((path, query or {}))
        if path not in routes:
            raise m.JiraError(404, "Not Found", "")
        r = routes[path]
        return r(query or {}) if callable(r) else r

    c.request = fake
    return c, calls


def listing(rows):
    def page(q):
        part = rows[q["offset"]:q["offset"] + q["limit"]]
        return {"issues": part, "total_count": len(rows), "offset": q["offset"], "limit": q["limit"]}
    return page


ME = {"user": {"id": 42, "firstname": "길동", "lastname": "홍", "mail": "h@example.com", "api_key": "secret-key"}}


class TextTest(unittest.TestCase):
    def test_each_block_and_br_starts_a_line(self):
        self.assertEqual(rm.to_text("<p>안녕</p><p>ANSWER&nbsp;Q-01 1<br>ANSWER Q-02 2</p>"), "안녕\nANSWER Q-01 1\nANSWER Q-02 2")

    def test_answers_are_read_from_html(self):
        body = "<p><strong>ANSWER Q-01 1</strong></p><ul><li><p>ANSWER Q-02 2 메모: 이유</p></li></ul><p>본문에 ANSWER Q-03 1</p>"
        self.assertEqual(m.parse_answers(rm.to_text(body))[0], [("Q-01", 1, ""), ("Q-02", 2, "이유")])

    def test_source_newline_is_not_a_line(self):
        self.assertEqual(rm.to_text("<p>이 줄은\nANSWER Q-01 1</p>"), "이 줄은 ANSWER Q-01 1")

    def test_lists_headings_table_quote_pre_link(self):
        body = ("<h2>제목</h2><ol><li>가</li><li>나</li></ol><blockquote><p>인용</p></blockquote>"
                "<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>"
                "<pre><code>if x:\n    y</code></pre><p><a href=\"https://e.com/1\">링크</a></p><script>x()</script>")
        self.assertEqual(rm.to_text(body).split("\n"),
                         ["## 제목", "1. 가", "2. 나", "> 인용", "a | b", "1 | 2", "if x:", "    y", "링크 (https://e.com/1)"])

    def test_plain_and_other_formats_keep_lines(self):
        self.assertEqual(rm.to_text("a &amp; b\nc"), "a & b\nc")
        self.assertEqual(rm.to_text("h2. t\n<b>x</b>", "textile"), "h2. t\n<b>x</b>")
        self.assertEqual(rm.to_text(None), "")

    def test_links_without_line_tags(self):
        link = '<a href="http://pm.example.com/issues/9">#9</a>'
        self.assertEqual(rm.to_text(f"하위 {link} 완료"), "하위 #9 완료")
        self.assertEqual(rm.to_text(f"확인 {link}\nANSWER Q-01 1"), "확인 #9\nANSWER Q-01 1")


class KeyTest(unittest.TestCase):
    def test_accepted_forms(self):
        c, _ = client({})
        for k in ("RM-12", "#12", f"{BASE}/issues/12", f"{BASE}/issues/12?tab=x#change-3", "http://pm.example.com/issues/12"):
            self.assertEqual(rm._id(c, k), "12", k)

    def test_rejected_forms(self):
        c, _ = client({})
        for k in ("ABC-12", "12", "RM-1x", "https://other.com/issues/12", "RM-12/../../users/1"):
            with self.assertRaises(SystemExit, msg=k):
                rm._id(c, k)


class ReadTest(unittest.TestCase):
    def test_get(self):
        c, calls = client({"/issues/12.json": {"issue": issue(
            12, description="<p>가</p><p>나</p>", parent={"id": 3}, tag_list=["sdlc-L1"], assigned_to={"id": 42, "name": "홍"},
            attachments=[{"id": 9, "filename": "a.md", "content_type": "text/plain", "filesize": 3, "author": {"id": 1}}],
            children=[{"id": 13, "subject": "s", "tracker": {"name": "작업"}}],
            relations=[{"issue_id": 20, "issue_to_id": 12, "relation_type": "blocks"}, {"issue_id": 12, "issue_to_id": 21, "relation_type": "blocks"}])}})
        out = m.cmd_get(c, ["RM-12"], {"fields": "subtasks,issuelinks"})
        self.assertEqual(out, {
            "key": "RM-12", "summary": "이슈 12", "status": "신규", "issuetype": "작업", "priority": "보통", "assignee": "홍", "parent": "RM-3",
            "labels": ["sdlc-L1"], "description": "가\n나", "attachments": [{"id": 9, "filename": "a.md", "mimeType": "text/plain", "size": 3}],
            "subtasks": [{"key": "RM-13", "summary": "s", "issuetype": "작업"}],
            "issuelinks": [{"type": "is blocked by", "key": "RM-20"}, {"type": "blocks", "key": "RM-21"}]})
        self.assertEqual(calls[0][1]["include"], "attachments,journals,children,relations")

    def test_whoami_drops_api_key(self):
        c, _ = client({"/users/current.json": ME})
        self.assertEqual(m.cmd_whoami(c, [], {}), {"accountId": "42", "displayName": "길동 홍", "email": "h@example.com"})

    def test_find_rechecks_what_the_server_ignored(self):
        mine = {"assigned_to": {"id": 42, "name": "홍"}}
        rows = [issue(1, **mine), issue(2), issue(3, **mine, status=CLOSED), issue(4, **mine, project={"id": 8}), issue(5, assigned_to={"id": 99})]
        c, calls = client({"/users/current.json": ME, "/projects/web.json": {"project": {"id": 7}}, "/issues.json": listing(rows)},
                          JIRA_DEFAULT_PROJECT="web")
        out = m.cmd_find(c, [], {"mine": True, "open": True})
        self.assertEqual([x["key"] for x in out], ["RM-1"])
        q = calls[-1][1]
        self.assertEqual((q["project_id"], q["assigned_to_id"], q["status_id"]), (7, "me", "open"))

    def test_find_type_text_parent_sprint(self):
        rows = [issue(1, tracker={"id": 4, "name": "에픽"}, subject="결제 새 화면", parent={"id": 9}, easy_sprint={"id": 6}),
                issue(2, tracker={"id": 4}, subject="결제", parent={"id": 9}, easy_sprint={"id": 6}), issue(3)]
        c, calls = client({"/trackers.json": {"trackers": [{"id": 4, "name": "에픽"}]}, "/issues.json": listing(rows)}, TRACKERS={"Epic": "에픽"})
        out = m.cmd_find(c, [], {"type": "epic", "text": "화면 결제", "parent": "RM-9", "sprint": "6"})
        self.assertEqual([x["key"] for x in out], ["RM-1"])
        self.assertEqual(calls[-1][1]["status_id"], "*")

    def test_unknown_tracker_is_an_error(self):
        c, _ = client({"/trackers.json": {"trackers": [{"id": 1, "name": "버그"}]}})
        with self.assertRaisesRegex(SystemExit, "버그"):
            m.cmd_find(c, [], {"type": "epic"})

    def test_list_reads_every_page_and_stops_on_limit(self):
        rows = [issue(i) for i in range(1, 251)]
        c, calls = client({"/issues.json": listing(rows)})
        self.assertEqual(len(m.cmd_find(c, [], {"open": True, "limit": "500"})), 250)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(m.cmd_find(c, [], {"open": True, "limit": "5"})), 5)
        self.assertEqual(len(calls), 4)

    def test_unfiltered_or_stuck_list_is_an_error(self):
        many = [issue(i, status=CLOSED) for i in range(1, 1501)]
        c, _ = client({"/issues.json": listing(many)})
        with self.assertRaisesRegex(SystemExit, "검색 조건"):
            m.cmd_find(c, [], {"open": True})
        c, _ = client({"/issues.json": lambda q: {"issues": many[:100], "total_count": 1500}})
        with self.assertRaisesRegex(SystemExit, "다음 쪽"):
            m.cmd_find(c, [], {"open": True})

    def test_status_without_is_closed_uses_status_list(self):
        rows = [issue(1, status={"id": 5, "name": "완료"}), issue(2, status={"id": 1, "name": "신규"})]
        c, _ = client({"/issues.json": listing(rows), "/issue_statuses.json": {"issue_statuses": [{"id": 1}, {"id": 5, "is_closed": True}]}})
        self.assertEqual([x["key"] for x in m.cmd_find(c, [], {"open": True})], ["RM-2"])

    def test_children(self):
        routes = {
            "/issues/1.json": {"issue": issue(1, children=[{"id": 2}, {"id": 3}])},
            "/issues/2.json": {"issue": issue(2, status=CLOSED, relations=[{"issue_id": 2, "issue_to_id": 3, "relation_type": "blocks"}])},
            "/issues/3.json": {"issue": issue(3, priority={"id": 12}, tag_list=["sdlc-L2"], children=[{"id": 4}], relations=[
                {"issue_id": 2, "issue_to_id": 3, "relation_type": "blocks"}, {"issue_id": 50, "issue_to_id": 3, "relation_type": "blocks"},
                {"issue_id": 3, "issue_to_id": 60, "relation_type": "blocks"}, {"issue_id": 70, "issue_to_id": 3, "relation_type": "relates"}])},
            "/issues/4.json": {"issue": issue(4, status=CLOSED)},
            "/enumerations/issue_priorities.json": {"issue_priorities": [{"id": 11}, {"id": 12}]}}
        c, _ = client(routes)
        self.assertEqual(m.cmd_children(c, ["RM-1"], {}), [
            {"key": "RM-3", "summary": "이슈 3", "done": False, "labels": ["sdlc-L2"],
             "blockers": [{"key": "RM-2", "done": True}, {"key": "RM-50", "done": False}], "children": [{"key": "RM-4", "done": True}]},
            {"key": "RM-2", "summary": "이슈 2", "done": True, "labels": [], "blockers": [], "children": []}])

    def test_children_stop_when_one_is_not_visible(self):
        def denied(q):
            raise m.JiraError(403, "Forbidden", "")
        c, _ = client({"/issues/1.json": {"issue": issue(1, children=[{"id": 2}, {"id": 3}])}, "/issues/2.json": {"issue": issue(2)}, "/issues/3.json": denied})
        with self.assertRaisesRegex(SystemExit, "RM-3"):
            m.cmd_children(c, ["RM-1"], {})

    def test_transitions_leave_out_current(self):
        c, _ = client({"/issues/1.json": {"issue": issue(1, allowed_statuses=[OPEN, CLOSED])}})
        self.assertEqual(m.cmd_transitions(c, ["RM-1"], {}), [{"id": "5", "name": "완료", "to": "완료"}])

    def test_jira_only_commands_stop(self):
        c, _ = client({"/users/current.json": ME})
        for fn, a in ((m.cmd_search, ["assignee = currentUser()"]), (m.cmd_boards, []), (m.cmd_sprints, ["1"])):
            with self.assertRaisesRegex(SystemExit, "Easy Redmine", msg=fn.__name__):
                fn(c, a, {})

    def test_download_only_from_configured_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"filename": "../a.txt", "content_url": f"{BASE}/attachments/download/9/a.txt", "content_type": "text/plain", "filesize": 2}
            c, _ = client({"/attachments/9.json": {"attachment": meta}, meta["content_url"]: b"hi"})
            out = m.cmd_download(c, [tmp, "9"], {})
            self.assertEqual(Path(out[0]["path"]), Path(tmp) / "a.txt")
            http = {**meta, "content_url": meta["content_url"].replace("https:", "http:")}
            c, calls = client({"/attachments/9.json": {"attachment": http}, meta["content_url"]: b"hi"})
            m.cmd_download(c, [tmp, "9"], {})
            self.assertTrue(calls[-1][0].startswith("https://"))
            c, _ = client({"/attachments/9.json": {"attachment": {**meta, "content_url": BASE + ".evil.com/x"}}})
            with self.assertRaises(SystemExit):
                m.cmd_download(c, [tmp, "9"], {})


class HtmlTest(unittest.TestCase):
    MD = ("## 제목\n글 **굵게** `a<b>`\n둘째 [링크](https://e.com/x)\n\n- 가\n  - 나\n- 다\n1. 라\n\n| h | i |\n|---|---|\n| 1 | 2 |\n---\n"
          "```py\nx < 1\n  y\n```")

    def test_markdown_to_html(self):
        self.assertEqual(rm.md_to_html(self.MD), (
            "<h2>제목</h2><p>글 <strong>굵게</strong> <code>a&lt;b&gt;</code><br>둘째 <a href=\"https://e.com/x\">링크</a></p>"
            "<ul><li>가<ul><li>나</li></ul></li><li>다</li></ul><ol><li>라</li></ol>"
            "<table><tbody><tr><th>h</th><th>i</th></tr><tr><td>1</td><td>2</td></tr></tbody></table><hr><pre><code>x &lt; 1\n  y</code></pre>"))

    def test_html_in_source_stays_text(self):
        self.assertEqual(rm.md_to_html("<script>x</script> **a**"), "<p>&lt;script&gt;x&lt;/script&gt; <strong>a</strong></p>")

    def test_only_html_can_be_written(self):
        c, _ = client({}, BODY_FORMAT="textile")
        with self.assertRaisesRegex(SystemExit, "textile"):
            m.cmd_comment(c, ["RM-1", "x"], {})


class Server:
    """쓴 것을 기억하는 가짜 서버. 실측한 동작: PUT 응답은 비어 있고, 태그는 오류 없이 버린다."""

    def __init__(self, keep_tags=False, stuck=False, **conf):
        self.issues = {1: issue(1, journals=[], attachments=[], allowed_statuses=[OPEN, CLOSED]), 2: issue(2)}
        self.sent, self.keep_tags, self.stuck = [], keep_tags, stuck
        self.c = m.Client({**CREDS, "JIRA_DEFAULT_PROJECT": "7", **conf})
        self.c.request = self.request

    def save(self, i, f):
        for name, ref in (("parent_issue_id", "parent"), ("assigned_to_id", "assigned_to"), ("priority_id", "priority"), ("tracker_id", "tracker")):
            if name in f and not self.stuck:
                i[ref] = {"id": f[name]}
        if "status_id" in f and not self.stuck:
            i["status"] = next(s for s in (OPEN, CLOSED) if s["id"] == f["status_id"])
        if "notes" in f and not self.stuck:
            i["journals"].append({"id": 100 + len(i["journals"]), "user": {"id": 42}, "notes": f["notes"].replace("</p>", "</p>\r\n"), "created_on": "c"})
        if self.keep_tags and "tag_list" in f:
            i["tag_list"] = f["tag_list"]
        for u in f.get("uploads") or []:
            i["attachments"].append({"id": u["token"], "filename": u["filename"]})
        i.update({k: f[k] for k in ("subject", "description") if k in f})

    def request(self, method, path, body=None, query=None, raw_body=None, extra_headers=None, binary=False):
        if method != "GET":
            self.sent.append((method, path, body))
        fixed = {"/users/current.json": ME, "/projects/7.json": {"project": {"id": 7}}, "/trackers.json": {"trackers": [{"id": 1, "name": "일감"}]},
                 "/enumerations/issue_priorities.json": {"issue_priorities": [{"id": 12, "name": "일반"}, {"id": 13, "name": "상"}]}}
        if path in fixed:
            return fixed[path]
        if path.startswith("/uploads.json"):
            return {"upload": {"id": 1, "token": f"t{len(self.sent)}"}}
        if path == "/issues.json":
            self.issues[3] = issue(3)
            self.save(self.issues[3], body["issue"])
            return {"issue": self.issues[3]}
        if path.endswith("/relations.json"):
            return {}
        i = self.issues[int(path.split("/")[2].split(".")[0])]
        if method == "PUT":
            self.save(i, body["issue"])
            return {}
        return {"issue": i}


class WriteTest(unittest.TestCase):
    def test_comment_returns_id_and_is_verified(self):
        s = Server()
        self.assertEqual(m.cmd_comment(s.c, ["RM-1", "## Start\n\n글"], {}), {"id": "100", "created": "c"})
        self.assertEqual(s.sent, [("PUT", "/issues/1.json", {"issue": {"notes": "<h2>Start</h2><p>글</p>"}})])
        with self.assertRaisesRegex(SystemExit, "찾지 못했다"):
            m.cmd_comment(Server(stuck=True).c, ["RM-1", "글"], {})

    def test_records_only_people_write_are_refused(self):
        s = Server()
        for text in ("APPROVE plan 3f1b7d5", "- **ANSWER Q-01 1**", "1. ANSWER Q-01 1", "DELEGATE defaultable", "글\nFIX 문구", "| ANSWER Q-01 1 | x |"):
            with self.assertRaises(SystemExit, msg=text):
                m.cmd_comment(s.c, ["RM-1", text], {})
        self.assertEqual(s.sent, [])

    def test_fix_reply_points_to_request(self):
        s = Server()
        m.fix_reply(s.c, "RM-1", f"{BASE}/issues/1#change-31", "고쳤다")
        self.assertEqual(rm.comment_refs(rm.comments(s.c, "RM-1")[0]["body"]), {"31"})

    def test_transition(self):
        s = Server()
        self.assertEqual(m.cmd_transition(s.c, ["RM-1", "완료"], {}), {"key": "RM-1", "status": "완료"})
        self.assertEqual(m.cmd_transition(s.c, ["RM-1", "5"], {})["status"], "완료")   # 이미 그 상태면 보내지 않는다
        self.assertEqual(len(s.sent), 1)
        with self.assertRaisesRegex(SystemExit, "바꿀 수 없다"):
            m.cmd_transition(s.c, ["RM-1", "99"], {})
        with self.assertRaisesRegex(SystemExit, "바뀌지 않았다"):
            m.cmd_transition(Server(stuck=True).c, ["RM-1", "5"], {})

    def test_transition_by_role(self):
        s = Server(STATUSES={"review": "완료"})
        self.assertEqual(m.cmd_transition(s.c, ["RM-1", "@review"], {})["status"], "완료")   # 설정한 이름이 먼저다
        s = Server()
        self.assertEqual(m.cmd_transition(s.c, ["RM-1", "@done"], {})["status"], "완료")
        self.assertEqual(m.cmd_transition(s.c, ["RM-1", "@done"], {})["status"], "완료")   # 이미 완료
        self.assertEqual(len(s.sent), 1)
        with self.assertRaisesRegex(SystemExit, "1 신규"):
            s.c.pms.transitions(s.c, "RM-1") and m.cmd_transition(s.c, ["RM-1", "@review"], {})
        with self.assertRaisesRegex(SystemExit, "@progress"):
            m.cmd_transition(s.c, ["RM-1", "@x"], {})

    def test_level_comment_stands_in_for_label(self):
        s = Server()
        for level in ("L3", "L2"):
            m.cmd_comment(s.c, ["RM-1", f"## SDLC Level\n- 등급: {level}\n- 위험 신호: 없음"], {})
        m.cmd_comment(s.c, ["RM-1", "등급: L1 이야기"], {})
        self.assertEqual(m.cmd_get(s.c, ["RM-1"], {})["labels"], ["sdlc-L2"])
        s.issues[1]["tag_list"] = ["sdlc-L1"]
        self.assertEqual(m.cmd_get(s.c, ["RM-1"], {})["labels"], ["sdlc-L1"])

    def test_create_maps_fields_and_reports_dropped_labels(self):
        spec = {"summary": "s", "issuetype": "Task", "description": "**d**", "parent": "RM-1", "priority": "High", "assignee": "me", "labels": ["a"]}
        s = Server(TRACKERS={"task": "일감"}, PRIORITIES={"high": "상"})
        out = m.cmd_create(s.c, [json.dumps(spec)], {})
        self.assertEqual((out["key"], len(out["warnings"])), ("RM-3", 1))
        self.assertEqual(s.sent[0][2]["issue"], {"project_id": 7, "subject": "s", "tracker_id": 1, "description": "<p><strong>d</strong></p>",
                                                "parent_issue_id": 1, "priority_id": 13, "assigned_to_id": 42, "tag_list": ["a"]})
        s = Server(keep_tags=True, TRACKERS={"task": "일감"}, PRIORITIES={"high": "상"})
        self.assertNotIn("warnings", m.cmd_create(s.c, [json.dumps(spec)], {}))

    def test_unknown_names_and_fields_stop_before_sending(self):
        s = Server()
        for spec in ({"summary": "s", "issuetype": "Story"}, {"summary": "s", "priority": "High"}, {"summary": "s", "components": ["x"]}, {"summary": "s", "assignee": "abc"}):
            with self.assertRaises(SystemExit, msg=spec):
                m.cmd_create(s.c, [json.dumps(spec)], {})
        self.assertEqual(s.sent, [])

    def test_update_reports_what_was_not_saved(self):
        with self.assertRaisesRegex(SystemExit, "태그.*summary"):
            m.cmd_update(Server().c, ["RM-1", '{"labels": ["a"], "summary": "n"}'], {})
        self.assertEqual(m.cmd_update(Server(keep_tags=True).c, ["RM-1", '{"labels": ["a"]}'], {}), {"key": "RM-1", "updated": ["labels"]})
        self.assertEqual(m.cmd_epic_link(Server().c, ["RM-1", "RM-2"], {})["epic"], "RM-2")
        with self.assertRaisesRegex(SystemExit, "바뀌지 않았다"):
            m.cmd_assign(Server(stuck=True).c, ["RM-1"], {})

    def test_assign_link_attach(self):
        s = Server()
        m.cmd_assign(s.c, ["RM-1"], {})
        m.cmd_link(s.c, ["Blocks", "RM-1", "RM-2"], {})
        self.assertEqual(s.sent[-1], ("POST", "/issues/1/relations.json", {"relation": {"issue_to_id": 2, "relation_type": "blocks"}}))
        with self.assertRaises(SystemExit):
            m.cmd_link(s.c, ["Unknown", "RM-1", "RM-2"], {})
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a b.md").write_text("x", encoding="utf-8")
            out = m.cmd_attach(s.c, ["RM-1", str(Path(tmp) / "a b.md")], {"artifact": True})
        self.assertEqual(out[0]["file"], "RM-1.a b.md")
        self.assertEqual(s.sent[-2][1], "/uploads.json?filename=RM-1.a%20b.md")
        self.assertFalse([x for x in s.sent if x[0] == "DELETE"])


class SprintTest(unittest.TestCase):
    def _run(self, details, agile=None):
        today = date.today()
        mine = {"assigned_to": {"id": 42}}
        rows = [issue(i, **mine, easy_sprint={"id": i, "name": f"S{i}", "due_date": (today + timedelta(1)).isoformat()}) for i in range(1, 5)]
        routes = {"/users/current.json": ME, "/issues.json": listing(rows if details is not None else [issue(9, **mine)])}
        for i, d in (details or {}).items():
            routes[f"/projects/7/easy_sprints/{i}.json"] = {"easy_sprint": {"id": i, "name": f"S{i}", **d}}
        if agile:
            routes["/easy_agile_sprints.json"] = {"easy_agile_sprints": agile}
        c, _ = client(routes)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return m.cmd_active_sprints(c, [], {}), err.getvalue()

    def test_running_only(self):
        d = lambda n: (date.today() + timedelta(n)).isoformat()
        out, _ = self._run({1: {"start_date": d(-3), "due_date": d(3), "closed": False}, 2: {"start_date": d(-3), "due_date": d(3), "closed": True},
                            3: {"start_date": d(2), "due_date": d(9)}})   # 4는 상세를 볼 수 없다
        self.assertEqual([(s["id"], s["startDate"]) for s in out], [(4, None), (1, d(-3))])

    def test_agile_sprint_is_reported_not_hidden(self):
        out, err = self._run(None, [{"id": 1, "status": "running"}])
        self.assertEqual(out, [])
        self.assertIn("신형 스프린트", err)
        self.assertEqual(self._run(None), ([], ""))
        self.assertEqual(self._run(None, [{"id": 1, "status": "running", "end_date": "2025-06-23"}]), ([], ""))


class CommentTest(unittest.TestCase):
    ROUTES = {"/issues/1.json": {"issue": issue(1, journals=[
        {"id": 31, "user": {"id": 42, "name": "홍"}, "notes": "<p>ANSWER Q-01 1</p>", "created_on": "2026-12-23T02:00:00Z"},
        {"id": 30, "user": {"id": 42, "name": "홍"}, "notes": "", "created_on": "2026-12-23T01:00:00Z"},
        {"id": 32, "user": {"id": 42, "name": "홍"}, "notes": "<p>비밀</p>", "private_notes": True, "created_on": "2026-12-23T03:00:00Z"}])}}
    URL = f"{BASE}/issues/1#change-31"

    def test_comments_skip_empty_and_private(self):
        c, _ = client(self.ROUTES)
        self.assertEqual(rm.comments(c, "RM-1"), [{"id": "31", "url": self.URL, "body": "ANSWER Q-01 1", "created": "2026-12-23T02:00:00Z",
                                                  "author": {"ids": ["42"], "name": "홍"}}])

    def test_comment_by_url(self):
        c, _ = client(self.ROUTES)
        self.assertTrue(m.is_comment_url(self.URL))
        self.assertEqual(m.comment_by_url(c, self.URL)["id"], "31")
        self.assertIsNone(m.comment_by_url(c, f"{BASE}/issues/1#change-99"))
        for bad in ("https://other.com/issues/1#change-31", "https://x.atlassian.net/browse/K-1?focusedCommentId=31"):
            with self.assertRaises(ValueError):
                m.comment_by_url(c, bad)
        self.assertEqual(rm.comment_refs(f"요청: {self.URL}"), {"31"})

    def test_answer_from_worker_and_from_approver_table(self):
        c, _ = client({**self.ROUTES, "/users/current.json": ME})
        q = [{"id": "Q-01", "options": [{"label": "가"}, {"label": "나"}], "askedAt": "2026-12-23T01:00:00Z"}]
        table = "## 승인자\n\n| 산출물 | 승인자 |\n|---|---|\n| spec | @lead (easyredmine: 42) |\n"
        for people, login in ((m.worker_accounts(c, "dev"), "dev"), (gate.parse_approver_jira(table), "lead")):
            entries, _, ignored = m.collect_answers(q, rm.comments(c, "RM-1"), people)
            self.assertEqual((entries[0]["answer"]["choice"], entries[0]["answer"]["by"], ignored), ("가", login, []))


class ConfigTest(unittest.TestCase):
    @contextlib.contextmanager
    def _repo(self, ctx=None, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            if ctx is not None:
                (Path(tmp) / ".greenlight-context.json").write_text(json.dumps(ctx), encoding="utf-8")
            clean = {k: v for k, v in os.environ.items() if not k.startswith("JIRA_")} | (env or {})
            with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(os, "getcwd", return_value=tmp), \
                    mock.patch.object(m, "_git_toplevel", return_value=tmp), mock.patch.object(m, "_git_main_root", return_value=tmp), \
                    mock.patch.object(os.path, "expanduser", return_value=tmp), contextlib.redirect_stderr(io.StringIO()):
                yield Path(tmp)

    def test_set_show_and_load(self):
        with self._repo({"tasks": [1], "jira": {"url": "u", "username": "n", "apiToken": "t"}}) as root:
            (root / "key").write_text("abcdef0123456789\n", encoding="utf-8")
            m.cmd_config(None, ["set", BASE + "/", f"@{root / 'key'}", "web"], {"pms": "easyredmine"})
            ctx = json.loads((root / ".greenlight-context.json").read_text(encoding="utf-8"))
            keys = json.loads((root / ".greenlight-credentials.json").read_text(encoding="utf-8"))
            self.assertEqual((ctx["pms"], ctx["tasks"]), ("easyredmine", [1]))
            self.assertEqual(keys, {"easyredmine": {"apiKey": "abcdef0123456789"}, "jira": {"apiToken": "t"}})   # 남아 있던 Jira 키도 옮긴다
            self.assertFalse({"apiKey", "apiToken"} & {*ctx["easyredmine"], *ctx["jira"]})
            self.assertIn(".greenlight-context.json", (root / ".gitignore").read_text(encoding="utf-8"))
            self.assertNotIn("abcdef", json.dumps(m.cmd_config(None, ["show"], {})))
            c = m.Client(m.load_credentials())   # jira 블록이 남아 있어도 Easy Redmine이다
            self.assertIs(c.pms, rm)
            self.assertEqual((c.base, c.default_project), (BASE, "web"))

    def test_incomplete_or_unknown_pms_never_falls_back_to_jira(self):
        env = {"JIRA_URL": "https://x", "JIRA_USERNAME": "n", "JIRA_API_TOKEN": "t"}
        for ctx in ({"pms": "easyredmine"}, {"pms": "easyredmine", "jira": {"url": "u", "username": "n", "apiToken": "t"}}, {"pms": "linear"}):
            with self._repo(ctx, env), self.assertRaises(SystemExit):
                m.load_credentials()

    def test_map_accepts_only_known_names(self):
        options = {"trackers": ["일감"], "priorities": ["상"], "statuses": ["검토중"]}
        with self._repo({"pms": "easyredmine", "easyredmine": {"url": BASE, "apiKey": "k", "trackers": {"Task": "일감"}}}) as root, \
                mock.patch.object(rm, "options", lambda c: options):
            m.cmd_config(None, ["map", '{"trackers": {"Epic": "일감"}, "statuses": {"review": "검토중"}}'], {})
            block = json.loads((root / ".greenlight-context.json").read_text(encoding="utf-8"))["easyredmine"]
            self.assertEqual((block["trackers"], block["statuses"]), ({"Task": "일감", "Epic": "일감"}, {"review": "검토중"}))
            self.assertEqual(m.load_credentials()["API_KEY"], "k")
            for bad in ('{"trackers": {"Epic": "없음"}}', '{"apiKey": {"a": "b"}}', '{"statuses": {"closed": "검토중"}}'):
                with self.assertRaises(SystemExit, msg=bad):
                    m.cmd_config(None, ["map", bad], {})

    def test_jira_config_switches_back(self):
        with self._repo({"pms": "easyredmine", "easyredmine": {"url": "u", "apiKey": "k"}}):
            m.cmd_config(None, ["set", "https://x.atlassian.net", "n", "tok"], {})
            self.assertIs(m.Client(m.load_credentials()).pms, m.jira)


class HttpTest(unittest.TestCase):
    """실제 HTTP로 헤더와 오류를 본다."""

    def _serve(self, handle):
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("X-Redmine-API-Key")))
                code, headers, body = handle(self.path, len(seen))
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *a):
                pass

        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"http://127.0.0.1:{s.server_port}", seen

    def test_key_is_sent_but_not_after_redirect(self):
        other, other_seen = self._serve(lambda p, n: (200, {}, "<html>login</html>"))
        base, seen = self._serve(lambda p, n: (302, {"Location": other + "/login"}, ""))
        with self.assertRaisesRegex(SystemExit, "JSON이 아니다"):
            m.cmd_get(m.Client({**CREDS, "JIRA_URL": base}), ["RM-1"], {})
        self.assertEqual(seen[0][1], "secret-key")
        self.assertEqual(other_seen, [("/login", None)])

    def test_rate_limit_reset_is_waited(self):
        base, _ = self._serve(lambda p, n: (429, {"RateLimit-Reset": "17"}, "{}") if n == 1 else (200, {}, json.dumps({"issue": issue(1)})))
        with mock.patch.object(m.time, "sleep") as sleep:
            self.assertEqual(m.cmd_get(m.Client({**CREDS, "JIRA_URL": base}), ["RM-1"], {})["key"], "RM-1")
        sleep.assert_called_once_with(17)

    def test_redmine_error_list_is_printed(self):
        base, _ = self._serve(lambda p, n: (422, {}, json.dumps({"errors": ["제목이 없다"]})))
        err = io.StringIO()
        with mock.patch.object(m, "load_credentials", return_value={**CREDS, "JIRA_URL": base}), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(m.main(["get", "RM-1"]), 1)
        self.assertIn("제목이 없다", err.getvalue())


class JiraRoleTest(unittest.TestCase):
    def _client(self, names, now="To Do"):
        c = m.Client({"JIRA_URL": "https://x.atlassian.net", "JIRA_USERNAME": "u", "JIRA_API_TOKEN": "t"})
        sent = []

        def fake(method, path, body=None, query=None, **_):
            if method == "POST":
                sent.append(body["transition"]["id"])
                return {}
            if path.endswith("/transitions"):
                return {"transitions": [{"id": str(i), "name": n, "to": {"name": to}} for i, (n, to) in enumerate(names)]}
            return {"key": "K-1", "fields": {"status": {"name": names[int(sent[-1])][1] if sent else now}}}

        c.request = fake
        return c, sent

    def test_roles(self):
        names = [("Start", "In Progress"), ("리뷰 요청", "검토 중"), ("Not Done", "Reopened"), ("닫기", "Done")]
        for role, i in (("@progress", "0"), ("@review", "1"), ("@done", "3")):
            c, sent = self._client(names)
            self.assertEqual(m.cmd_transition(c, ["K-1", role], {})["status"], names[int(i)][1])
            self.assertEqual(sent, [i])

    def test_already_there_or_unknown(self):
        c, sent = self._client([("x", "Backlog")], now="Done")
        self.assertEqual(m.cmd_transition(c, ["K-1", "@done"], {}), {"key": "K-1", "status": "Done"})
        with self.assertRaisesRegex(SystemExit, "0 Backlog"):
            m.cmd_transition(c, ["K-1", "@review"], {})
        self.assertEqual(sent, [])

    def test_url(self):
        self.assertEqual(m.cmd_url(self._client([])[0], ["K-1"], {})["url"], "https://x.atlassian.net/browse/K-1")


class JiraActiveSprintsTest(unittest.TestCase):
    def test_boards_are_searched(self):
        c = m.Client({"JIRA_URL": "https://x.atlassian.net", "JIRA_USERNAME": "u", "JIRA_API_TOKEN": "t", "JIRA_DEFAULT_PROJECT": "K"})

        def fake(method, path, body=None, query=None, **_):
            if path.endswith("/board"):
                return {"values": [{"id": 1, "type": "scrum"}, {"id": 2, "type": "kanban"}, {"id": 3, "type": "simple"}, {"id": 4, "type": "scrum"}]}
            if "/3/" in path:
                raise m.JiraError(400, "Bad Request", "")
            return {"values": [{"id": 9, "name": "S", "state": "active", "startDate": "a", "endDate": "b"}]}

        c.request = fake
        self.assertEqual(m.cmd_active_sprints(c, [], {}), [{"id": 9, "name": "S", "startDate": "a", "endDate": "b"}])


if __name__ == "__main__":
    unittest.main()
