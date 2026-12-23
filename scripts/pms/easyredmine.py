"""pms/easyredmine.py — Easy Redmine(Easy8) REST 구현. jira-cli.py가 불러 쓴다(직접 실행하지 않는다).

JQL과 보드처럼 Jira에만 있는 기능은 "지원하지 않는다"는 오류로 끝낸다.
키는 플러그인 안에서 `<접두어>-<번호>`(기본 RM-1234)이고, 여기서만 숫자 ID로 바꾼다.
서버가 모르는 필터를 무시하고 전체를 줄 수 있어, 검색 결과는 조건에 맞는지 다시 본다.
저장하지 않은 필드도 성공으로 답할 수 있어, 쓴 뒤에는 다시 읽어 확인한다.
설계: tasks/pms-adapter-design.md §5
"""

from __future__ import annotations

import html
import mimetypes
import os
import re
import sys
from datetime import date
from html.parser import HTMLParser
from urllib.parse import quote

ACCOUNT_FORMAT = "(easyredmine: <사용자 번호>)"   # AGENTS.md 승인자 표에 계정을 적는 형식
COMMENT_URL_RE = re.compile(r"^(https?://[^\s?#]+)/issues/(\d+)(?:\?[^#\s]*)?#change-(\d+)$")
SECRET_HEADERS = ("X-Redmine-API-Key",)   # 다른 주소로 넘겨질 때(redirect) 따라가면 안 되는 헤더


def auth_headers(creds: dict) -> dict:
    return {"X-Redmine-API-Key": creds["API_KEY"]}


def issue_url(base: str, key: str) -> str:
    return f"{base}/issues/{key.rsplit('-', 1)[-1]}"


def comment_url(base: str, key: str, comment_id) -> str:
    return f"{issue_url(base, key)}#change-{comment_id}"


def comment_refs(text: str) -> set[str]:
    """본문에 적힌 코멘트 URL들의 코멘트 id."""
    return set(re.findall(r"#change-(\d+)", text))


# ---------------------------------------------------------------- 키

def _prefix(c) -> str:
    return c.conf.get("KEY_PREFIX") or "RM"


def _key(c, issue_id) -> str:
    return f"{_prefix(c)}-{issue_id}"


def _same_scheme(c, url: str) -> str:
    """서버가 https인데도 본문과 첨부 주소를 http://로 주는 일이 있다(실측). 같은 호스트면 설정한 주소로 맞춘다 — 키를 http로 보내지 않는다."""
    plain = "http://" + c.base.removeprefix("https://")
    return c.base + url[len(plain):] if c.base.startswith("https://") and url.startswith(plain + "/") else url


def _id(c, key: str) -> str:
    """RM-1234, #1234, 이슈 URL → "1234"."""
    m = re.fullmatch(rf"(?:{re.escape(_prefix(c))}-|#|{re.escape(c.base)}/issues/)(\d+)(?:[?#].*)?", _same_scheme(c, str(key).strip()))
    if not m:
        raise SystemExit(f"jira-cli: Easy Redmine 이슈 키가 아니다: {key} ({_prefix(c)}-1234, #1234, {c.base}/issues/1234 형식)")
    return m.group(1)


# ---------------------------------------------------------------- HTML → 줄 단위 평문

_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_LINE_RE = re.compile(r"<(?:p|div|br|li|h[1-6]|tr|pre|blockquote)\b", re.I)
_BLOCKS = {"p", "div", "ul", "ol", "li", "table", "tr", "blockquote", "pre", "hr", "figure", "section",
           "h1", "h2", "h3", "h4", "h5", "h6"}


class _Text(HTMLParser):
    """블록 태그와 <br>마다 줄을 나눈다. `ANSWER Q-01 1` 같은 줄을 사람이 본 화면과 같은 단위로 읽기 위해서다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.cur = [], ""
        self.lists: list[int | None] = []   # None은 ul, 숫자는 ol의 마지막 번호
        self.quote = self.pre = self.skip = 0
        self.links: list[tuple[str, int]] = []

    def _break(self):
        text = self.cur if self.pre else self.cur.strip()
        if text.strip():
            self.lines.append("> " * self.quote + text)
        self.cur = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in _BLOCKS:
            # <li><p>글</p></li>에서 목록 기호만 있는 줄을 만들지 않는다
            if not (tag in ("p", "div") and re.fullmatch(r"\s*(?:-|\d+\.) ", self.cur)):
                self._break()
        if tag == "br":
            self._break()
        elif tag == "ul":
            self.lists.append(None)
        elif tag == "ol":
            self.lists.append(0)
        elif tag == "li":
            mark = "- "
            if self.lists and self.lists[-1] is not None:
                self.lists[-1] += 1
                mark = f"{self.lists[-1]}. "
            self.cur = mark
        elif tag == "blockquote":
            self.quote += 1
        elif tag == "pre":
            self.pre += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self.cur = "#" * int(tag[1]) + " "
        elif tag in ("td", "th") and self.cur.strip():
            self.cur += " | "
        elif tag == "a":
            self.links.append((dict(attrs).get("href") or "", len(self.cur)))
        elif tag == "img":
            a = dict(attrs)
            self.cur += f"[이미지: {a.get('alt') or a.get('src') or ''}]"

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag == "a" and self.links:
            href, at = self.links.pop()
            text = self.cur[at:].strip()
            own = re.fullmatch(r"#(\d+)", text)   # 이슈 번호에 자동으로 걸린 링크는 번호만 남긴다
            if href.startswith("http") and href not in text and not (own and href.endswith(f"/issues/{own.group(1)}")):
                self.cur += f" ({href})"
        if tag in _BLOCKS:
            self._break()
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag == "blockquote":
            self.quote = max(0, self.quote - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)

    def handle_data(self, data):
        if self.skip:
            return
        if self.pre:
            first, *rest = data.split("\n")
            self.cur += first
            for line in rest:
                self._break()
                self.cur = line
            return
        text = re.sub(r"\s+", " ", data)
        self.cur += text.lstrip() if not self.cur or self.cur.endswith(" ") else text


def to_text(body: str | None, fmt: str = "html") -> str:
    """본문 → 줄 단위 평문. HTML이 아닌 본문(Textile·Markdown)은 이미 줄 단위라 그대로 쓴다."""
    body = (body or "").replace("\r\n", "\n")
    if not body or fmt != "html":
        return body
    if not _TAG_RE.search(body):
        return html.unescape(body).replace("\xa0", " ")
    if not _LINE_RE.search(body):
        body = body.replace("\n", "<br>")   # 줄을 나누는 태그 없이 링크만 든 본문이 있다(실측)
    p = _Text()
    p.feed(body)
    p.close()
    p._break()
    return "\n".join(p.lines).replace("\xa0", " ")


# ---------------------------------------------------------------- 요청

MAX_PAGES = 10   # 100건씩. 이만큼 읽고도 못 끝내면 필터가 듣지 않는 것으로 본다


def _cached(c, name: str, load):
    cache = c.__dict__.setdefault("_easyredmine", {})
    if name not in cache:
        cache[name] = load()
    return cache[name]


def _list(c, path: str, name: str, query: dict):
    """목록을 끝까지 넘기며 한 건씩 돌려준다."""
    seen: set = set()
    offset = 0
    for _ in range(MAX_PAGES):
        data = c.request("GET", path, query={**query, "limit": 100, "offset": offset})
        page = data.get(name) or []
        fresh = [x for x in page if x.get("id") not in seen]
        if page and not fresh:
            raise SystemExit(f"jira-cli: {path}가 다음 쪽을 주지 않아 목록을 끝까지 읽지 못했다")
        for x in fresh:
            seen.add(x.get("id"))
            yield x
        offset += len(page)
        total = data.get("total_count")
        if not page or (offset >= total if total is not None else len(page) < 100):
            return
    raise SystemExit(f"jira-cli: {path}에서 {offset}건을 읽고도 끝나지 않았다 — 검색 조건이 서버에서 적용되지 않는 것 같다")


def _issue(c, issue_id, include: str = "") -> dict:
    return c.request("GET", f"/issues/{issue_id}.json", query={"include": include or None}).get("issue") or {}


def _name(obj):
    return obj.get("name") if isinstance(obj, dict) else None


def _closed(c, issue: dict) -> bool:
    status = issue.get("status") or {}
    if "is_closed" in status:
        return bool(status["is_closed"])
    known = _cached(c, "statuses", lambda: {
        s["id"]: bool(s.get("is_closed")) for s in c.request("GET", "/issue_statuses.json").get("issue_statuses") or []})
    if status.get("id") not in known:
        raise SystemExit(f"jira-cli: 상태 '{_name(status)}'가 완료 상태인지 확인하지 못했다")
    return known[status["id"]]


# ---------------------------------------------------------------- 이슈

def _labels(issue: dict) -> list[str]:
    """태그를 저장하지 않는 인스턴스가 있어(실측) 등급은 마지막 `## SDLC Level` 코멘트로도 읽는다."""
    tags = list(issue.get("tag_list") or [])
    if any(t.startswith("sdlc-") for t in tags):
        return tags
    for j in sorted(issue.get("journals") or [], key=lambda j: j["id"], reverse=True):
        body = "" if j.get("private_notes") else to_text(j.get("notes"))
        level = re.search(r"등급[*\s]*:[ \t]*\**(L[123])\b", body)
        if level and re.search(r"^#*[ \t]*SDLC Level", body, re.M):
            return [*tags, f"sdlc-{level.group(1)}"]
    return tags


def compact_issue(c, issue: dict) -> dict:
    parent = (issue.get("parent") or {}).get("id")
    out = {
        "key": _key(c, issue.get("id")),
        "summary": issue.get("subject"),
        "status": _name(issue.get("status")),
        "issuetype": _name(issue.get("tracker")),
        "priority": _name(issue.get("priority")),
        "assignee": _name(issue.get("assigned_to")),
        "parent": _key(c, parent) if parent else None,
        "labels": _labels(issue),
    }
    return out


def _links(c, issue: dict) -> list[dict]:
    """관계 → [{type, key}]. type은 이 이슈에서 본 방향이다."""
    out = []
    flip = {"blocks": "is blocked by", "blocked": "blocks", "precedes": "follows", "follows": "precedes",
            "duplicates": "is duplicated by", "duplicated": "duplicates", "copied_to": "copied_from", "copied_from": "copied_to"}
    for r in issue.get("relations") or []:
        kind = r.get("relation_type")
        if r.get("issue_id") == issue.get("id"):
            out.append({"type": "is blocked by" if kind == "blocked" else kind, "key": _key(c, r.get("issue_to_id"))})
        else:
            out.append({"type": flip.get(kind, kind), "key": _key(c, r.get("issue_id"))})
    return out


def get(c, key: str, extra: list[str], raw: bool = False) -> dict:
    include = ["attachments", "journals"]
    include += ["children"] if "subtasks" in extra else []
    include += ["relations"] if "issuelinks" in extra else []
    issue = _issue(c, _id(c, key), ",".join(include))
    if raw:
        return issue
    out = compact_issue(c, issue)
    out["description"] = to_text(issue.get("description"), c.conf.get("BODY_FORMAT") or "html")
    out["attachments"] = [{"id": x.get("id"), "filename": x.get("filename"), "mimeType": x.get("content_type"),
                           "size": x.get("filesize")} for x in issue.get("attachments") or []]
    for name in extra:
        if name == "subtasks":
            out[name] = [{"key": _key(c, x["id"]), "summary": x.get("subject"), "issuetype": _name(x.get("tracker"))}
                         for x in issue.get("children") or []]
        elif name == "issuelinks":
            out[name] = _links(c, issue)
        elif name == "comment":
            out[name] = {"comments": [{"id": x["id"], "author": {"displayName": x["author"]["name"]}, "created": x["created"], "body": x["body"]}
                                      for x in _comments(c, issue)]}
        else:
            out[name] = issue.get(name)
    return out


def _project_id(c):
    """설정된 프로젝트의 숫자 id. 설정에는 식별자(URL에 보이는 이름)나 숫자를 적는다."""
    if not c.default_project:
        return None
    return _cached(c, "project", lambda: c.request("GET", f"/projects/{c.default_project}.json")["project"]["id"])


def _mapped(c, table: str, name: str) -> str:
    """설정의 대응표(Jira 이름 → 이 인스턴스의 이름). 없으면 그대로."""
    return {k.lower(): v for k, v in (c.conf.get(table) or {}).items()}.get(name.lower(), name)


def _pick(rows: list[dict], name: str, what: str) -> dict:
    found = next((x for x in rows if (x.get("name") or "").lower() == name.lower()), None)
    if not found:
        raise SystemExit(f"jira-cli: {what} '{name}'이 없다 — 있는 것: {', '.join(x.get('name') or '?' for x in rows)}")
    return found


def _tracker(c, name: str) -> dict:
    trackers = _cached(c, "trackers", lambda: c.request("GET", "/trackers.json").get("trackers") or [])
    return _pick(trackers, _mapped(c, "TRACKERS", name), "유형(tracker)")


_SORTS = {"priority": "priority:desc,created_on", "created": "created_on:desc", "status": "status,priority:desc"}


def _matching(c, cond: dict):
    """조건에 맞는 원본 이슈. 서버에 조건을 보내고, 받은 것도 다시 본다."""
    query = {"set_filter": 1, "sort": _SORTS[cond.get("sort") or "priority"], "status_id": "open" if cond.get("open") else "*"}
    checks = []
    project = _project_id(c)
    if project:
        query["project_id"] = project
        checks.append(lambda i: (i.get("project") or {}).get("id") == project)
    if cond.get("open"):
        checks.append(lambda i: not _closed(c, i))
    if cond.get("mine"):
        me = int(whoami(c)["accountId"])
        query["assigned_to_id"] = "me"
        checks.append(lambda i: (i.get("assigned_to") or {}).get("id") == me)
    if cond.get("parent"):
        parent = int(_id(c, cond["parent"]))
        query["parent_id"] = parent
        checks.append(lambda i: (i.get("parent") or {}).get("id") == parent)
    if cond.get("type"):
        tracker = _tracker(c, cond["type"])["id"]
        query["tracker_id"] = tracker
        checks.append(lambda i: (i.get("tracker") or {}).get("id") == tracker)
    if cond.get("text"):
        words = cond["text"].lower().split()
        query["easy_query_q"] = cond["text"]
        checks.append(lambda i: all(w in (i.get("subject") or "").lower() for w in words))
    if cond.get("sprint"):
        sprint = str(cond["sprint"])
        query["easy_sprint_id"] = sprint
        checks.append(lambda i: str((i.get("easy_sprint") or {}).get("id")) == sprint)
    return (i for i in _list(c, "/issues.json", "issues", query) if all(ok(i) for ok in checks))


def find(c, cond: dict, limit: int) -> list[dict]:
    out = []
    for issue in _matching(c, cond):
        out.append(compact_issue(c, issue))
        if len(out) >= limit:
            break
    return out


def children(c, key: str) -> list[dict]:
    """끝난 것까지 우선순위 순으로."""
    seen: dict = {}

    def issue(i):
        if i not in seen:
            seen[i] = _issue(c, i, "children,relations,journals")
        return seen[i]

    def is_done(i) -> bool:
        try:
            return _closed(c, issue(i))
        except Exception as e:
            if getattr(e, "code", None) not in (403, 404):
                raise
            return False   # 볼 수 없는 이슈는 끝나지 않은 것으로 본다

    def visible(i):
        try:
            return issue(i)
        except Exception as e:
            if getattr(e, "code", None) != 403:
                raise
            return None

    ids = [x["id"] for x in _issue(c, _id(c, key), "children").get("children") or []]
    hidden = [_key(c, i) for i in ids if visible(i) is None]
    if hidden:
        raise SystemExit(f"jira-cli: {key}의 하위작업 중 볼 권한이 없는 것이 있다: {', '.join(hidden)} — 전체 순서를 정할 수 없어 멈춘다. 권한을 받은 뒤 다시 실행한다")
    kids = [issue(i) for i in ids]
    if kids:
        order = [p["id"] for p in c.request("GET", "/enumerations/issue_priorities.json").get("issue_priorities") or []]
        rank = {p: n for n, p in enumerate(order)}
        kids.sort(key=lambda i: (-rank.get((i.get("priority") or {}).get("id"), -1), i.get("created_on") or "", i["id"]))
    out = []
    for i in kids:
        blockers = [x["key"] for x in _links(c, i) if x["type"] == "is blocked by"]
        out.append({"key": _key(c, i["id"]), "summary": i.get("subject") or "", "done": _closed(c, i), "labels": _labels(i),
                    "blockers": [{"key": k, "done": is_done(int(_id(c, k)))} for k in dict.fromkeys(blockers)],
                    "children": [{"key": _key(c, x["id"]), "done": is_done(x["id"])} for x in i.get("children") or []]})
    return out


# ---------------------------------------------------------------- 코멘트

def comments(c, key: str) -> list[dict]:
    """비공개 메모는 뺀다 — 답과 수정 요청은 PR에 옮겨 적히므로 볼 수 없던 사람에게 드러난다."""
    return _comments(c, _issue(c, _id(c, key), "journals"))


def _comments(c, issue: dict) -> list[dict]:
    fmt = c.conf.get("BODY_FORMAT") or "html"
    out = []
    for j in issue.get("journals") or []:
        body = to_text(j.get("notes"), fmt)
        if not body.strip() or j.get("private_notes"):
            continue
        user = j.get("user") or {}
        out.append({"id": str(j.get("id")), "url": comment_url(c.base, str(issue["id"]), j.get("id")), "body": body,
                    "created": j.get("created_on"), "author": {"ids": [str(user["id"])] if user.get("id") else [], "name": user.get("name")}})
    return sorted(out, key=lambda x: (x["created"] or "", int(x["id"])))


def comment_by_url(c, url: str) -> dict | None:
    """COMMENT_URL_RE에 맞는 URL의 코멘트. 이슈에 없으면 None, 설정된 Easy Redmine이 아니면 ValueError."""
    base, issue_id, comment_id = COMMENT_URL_RE.match(_same_scheme(c, url)).groups()
    if c.base != base:
        raise ValueError(f"{url}은 설정된 Easy Redmine({c.base})의 주소가 아니다")
    return next((x for x in comments(c, _key(c, issue_id)) if x["id"] == comment_id), None)


# ---------------------------------------------------------------- 상태·사람·프로젝트·스프린트

def transitions(c, key: str) -> list[dict]:
    issue = _issue(c, _id(c, key), "allowed_statuses")
    now = (issue.get("status") or {}).get("id")
    return [{"id": str(s["id"]), "name": s.get("name"), "to": s.get("name")}
            for s in issue.get("allowed_statuses") or [] if s.get("id") != now]


def whoami(c) -> dict:
    """응답에 API 키가 들어 있으므로 필요한 필드만 고른다."""
    def load():
        u = c.request("GET", "/users/current.json").get("user") or {}
        return {"accountId": str(u["id"]), "displayName": f"{u.get('firstname') or ''} {u.get('lastname') or ''}".strip(),
                "email": u.get("mail")}
    return dict(_cached(c, "me", load))


def projects(c) -> list[dict]:
    return [{"key": p.get("identifier") or str(p.get("id")), "name": p.get("name"), "type": None}
            for p in _list(c, "/projects.json", "projects", {})]


def active_sprints(c) -> list[dict]:
    """내 열린 이슈가 든 스프린트(easy_sprint) 중 진행 중인 것. 스프린트 목록 API가 문서에 없어 이슈에서 모은다."""
    today = date.today().isoformat()
    found: dict = {}
    for i in _matching(c, {"mine": True, "open": True}):
        s = i.get("easy_sprint") or {}
        if s.get("id"):
            found.setdefault(s["id"], (s, (i.get("project") or {}).get("id")))
    out = []
    for sid, (brief, project) in found.items():
        try:
            d = c.request("GET", f"/projects/{project}/easy_sprints/{sid}.json").get("easy_sprint") or {}
        except Exception as e:
            if getattr(e, "code", None) not in (403, 404):
                raise
            d = {}   # 다른 프로젝트가 가진 공용 스프린트일 수 있다. 이슈에 적힌 이름과 종료일로 판정한다
        start, end = d.get("start_date"), d.get("due_date") or brief.get("due_date")
        if d.get("closed") or (start and start > today) or (end and end < today):
            continue
        out.append({"id": sid, "name": d.get("name") or brief.get("name"), "startDate": start, "endDate": end})
    if not found:
        _warn_agile(c)
    return sorted(out, key=lambda x: (x["endDate"] or "9999", x["id"]))


def _warn_agile(c) -> None:
    """신형 스프린트(easy_agile_sprints)는 이슈와의 연결을 확인하지 못해 지원하지 않는다. 조용히 빈 목록으로 보이지 않게 알린다."""
    try:
        rows = c.request("GET", "/easy_agile_sprints.json", query={"limit": 100}).get("easy_agile_sprints") or []
    except Exception as e:
        if getattr(e, "code", None) not in (403, 404):
            raise
        return
    today = date.today().isoformat()   # 기간이 지났는데 닫지 않은 스프린트는 쓰지 않는 것으로 본다
    if any(s.get("status") == "running" and (s.get("end_date") or today) >= today for s in rows):
        print("jira-cli: 진행 중인 신형 스프린트(Agile)가 있지만 아직 지원하지 않는다 — 스프린트 없이 담당 이슈로 진행한다", file=sys.stderr)


# ---------------------------------------------------------------- 첨부

def download(c, attachment_id: str, out_dir: str) -> dict:
    meta = c.request("GET", f"/attachments/{attachment_id}.json").get("attachment") or {}
    url = _same_scheme(c, meta.get("content_url") or "")
    if not url.startswith(c.base + "/"):
        raise SystemExit(f"jira-cli: 첨부 {attachment_id}의 주소가 설정된 Easy Redmine({c.base})이 아니라 받지 않았다")
    path = os.path.join(out_dir, os.path.basename(meta.get("filename") or "") or str(attachment_id))
    with open(path, "wb") as f:
        f.write(c.request("GET", url, binary=True))
    return {"id": attachment_id, "path": path, "mimeType": meta.get("content_type"), "size": meta.get("filesize")}


def own_attachments(c, key: str) -> list[dict]:
    """같은 이름으로 다시 올리면 서버가 새 버전으로 쌓는다(실측). 지울 것이 없다."""
    return []


def upload(c, key: str, name: str, content: bytes):
    issue_id = _id(c, key)
    up = c.request("POST", f"/uploads.json?filename={quote(name)}", raw_body=content,
                   extra_headers={"Content-Type": "application/octet-stream"})["upload"]
    _put(c, issue_id, {"uploads": [{"token": up["token"], "filename": name, "content_type": mimetypes.guess_type(name)[0] or "application/octet-stream"}]})
    ids = [x["id"] for x in _issue(c, issue_id, "attachments").get("attachments") or [] if x.get("filename") == name]
    if not ids:
        raise SystemExit(f"jira-cli: {key}에 {name}을 올렸지만 이슈의 첨부 목록에 없다 — 첨부 권한을 확인한다")
    return max(ids)


# ---------------------------------------------------------------- markdown → HTML

def _inline(s: str) -> str:
    """코드와 링크를 먼저 떼어 낸 뒤 나머지만 바꾼다."""
    out = []
    for part in re.split(r"(`[^`]+`|\[[^\]]+\]\(https?://[^)\s]+\)|https?://[^\s<>()\"'`]+)", s):
        link = re.fullmatch(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", part)
        if len(part) > 2 and part[0] == part[-1] == "`":
            out.append(f"<code>{html.escape(part[1:-1], quote=False)}</code>")
        elif link:
            out.append(f'<a href="{html.escape(link.group(2))}">{html.escape(link.group(1), quote=False)}</a>')
        elif re.match(r"https?://", part):
            url = html.escape(part)
            out.append(f'<a href="{url}">{url}</a>')
        else:
            out.append(html.escape(part, quote=False))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", "".join(out))


def md_to_html(md: str) -> str:
    """md_to_wiki가 다루는 문법만 바꾼다. 원문의 HTML 태그는 글자로 남긴다."""
    out: list[str] = []
    para: list[str] = []
    rows: list[list[str]] = []
    code: list[str] | None = None
    lists: list[tuple[int, str]] = []   # (들여쓰기, ul|ol)

    def close(to_lists: int = 0):
        if para:
            out.append("<p>" + "<br>".join(para) + "</p>")
            para.clear()
        if rows:
            cells = [[f"<{'td' if n else 'th'}>{x}</{'td' if n else 'th'}>" for x in r] for n, r in enumerate(rows)]
            out.append("<table><tbody>" + "".join("<tr>" + "".join(r) + "</tr>" for r in cells) + "</tbody></table>")
            rows.clear()
        while len(lists) > to_lists:
            out.append(f"</li></{lists.pop()[1]}>")

    for line in md.splitlines():
        if line.strip().startswith("```"):
            if code is None:
                close()
                code = []
            else:
                out.append("<pre><code>" + html.escape("\n".join(code), quote=False) + "</code></pre>")
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        item = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        head = re.match(r"^(#{1,6})\s+(.*)$", line)
        if re.match(r"^\s*\|.*\|\s*$", line):
            if not rows:
                close()
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", x) for x in cells):
                rows.append([_inline(x) for x in cells])
        elif re.fullmatch(r"\s*-{3,}\s*", line):
            close()
            out.append("<hr>")
        elif item:
            depth, kind = len(item.group(1)), "ol" if item.group(2)[0].isdigit() else "ul"
            keep = len([1 for d, _ in lists if d <= depth])
            close(keep)
            if lists and lists[-1] == (depth, kind):
                out.append("</li>")
            else:
                if lists and lists[-1][0] == depth:
                    close(keep - 1)
                lists.append((depth, kind))
                out.append(f"<{kind}>")
            out.append("<li>" + _inline(item.group(3)))
        elif head:
            close()
            n = len(head.group(1))
            out.append(f"<h{n}>{_inline(head.group(2))}</h{n}>")
        elif not line.strip():
            close()
        elif lists and line[0] in " \t":
            out.append("<br>" + _inline(line.strip()))   # 목록 항목에 딸린 줄
        else:
            if not para:
                close()
            para.append(_inline(line.strip()))
    if code is not None:
        out.append("<pre><code>" + html.escape("\n".join(code), quote=False) + "</code></pre>")
    close()
    return "".join(out)


def render(c, text: str) -> str:
    fmt = c.conf.get("BODY_FORMAT") or "html"
    if fmt != "html":
        raise SystemExit(f"jira-cli: 본문 형식 {fmt}은 읽기만 지원한다 — 쓰기는 html만 된다")
    return md_to_html(text)


visible = to_text   # 저장될 본문을 사람과 답 파서가 읽는 줄 단위 글로


# ---------------------------------------------------------------- 쓰기

NO_LABELS = "이 Easy Redmine은 태그를 저장하지 않는다 (오류 없이 버린다) — 라벨은 기록되지 않았다. 등급은 `## SDLC Level` 코멘트로 읽는다"


def _put(c, issue_id, fields: dict) -> None:
    c.request("PUT", f"/issues/{issue_id}.json", body={"issue": fields})


def add_comment(c, key: str, body: str) -> dict:
    """응답에 코멘트 id가 없어 이슈에서 다시 찾는다. 권한이 없으면 오류 없이 버려질 수 있어 확인도 겸한다."""
    issue_id, me = _id(c, key), whoami(c)["accountId"]
    _put(c, issue_id, {"notes": body})
    squash = lambda b: "".join(to_text(b).split())   # 서버가 태그 사이에 줄바꿈을 넣는다
    want = squash(body)
    found = [j for j in _issue(c, issue_id, "journals").get("journals") or []
             if str((j.get("user") or {}).get("id")) == me and squash(j.get("notes")) == want]
    if not found:
        raise SystemExit(f"jira-cli: {key}에 코멘트를 보냈지만 이슈에서 찾지 못했다 — 다시 보내기 전에 이슈를 확인한다")
    last = max(found, key=lambda j: j["id"])
    return {"id": str(last["id"]), "created": last.get("created_on")}


def _priorities(c) -> list[dict]:
    return _cached(c, "priorities", lambda: c.request("GET", "/enumerations/issue_priorities.json").get("issue_priorities") or [])


def options(c) -> dict:
    """설정의 대응표에 쓸 수 있는 이름."""
    names = lambda rows: [x.get("name") for x in rows]
    return {"trackers": names(c.request("GET", "/trackers.json").get("trackers") or []), "priorities": names(_priorities(c)),
            "statuses": names(c.request("GET", "/issue_statuses.json").get("issue_statuses") or [])}


def _fields(c, fields: dict) -> dict:
    """Jira 형식의 필드 → Easy Redmine 필드. 모르는 필드는 버리지 않고 멈춘다."""
    out = {}
    for name, v in fields.items():
        inner = v.get("key") or v.get("name") or v.get("accountId") if isinstance(v, dict) else v
        if name == "summary":
            out["subject"] = v
        elif name == "description":
            out["description"] = render(c, v or "")
        elif name == "labels":
            out["tag_list"] = v or []
        elif name == "parent":
            out["parent_issue_id"] = int(_id(c, inner)) if inner else None
        elif name == "priority":
            out["priority_id"] = _pick(_priorities(c), _mapped(c, "PRIORITIES", inner), "우선순위")["id"]
        elif name == "issuetype":
            out["tracker_id"] = _tracker(c, inner)["id"]
        elif name == "assignee":
            out["assigned_to_id"] = _account(c, inner)
        else:
            raise SystemExit(f"jira-cli: Easy Redmine에서 바꿀 수 없는 필드다: {name}")
    return out


def _account(c, who) -> int:
    who = whoami(c)["accountId"] if who == "me" else str(who)
    if not who.isdigit():
        raise SystemExit(f"jira-cli: 담당자는 사용자 번호나 me로 적는다: {who}")
    return int(who)


def create(c, project: str, spec: dict) -> dict:
    spec = {k: v for k, v in spec.items() if v and k != "project"}
    body = {"project_id": c.request("GET", f"/projects/{quote(str(project))}.json")["project"]["id"], **_fields(c, spec)}
    made = c.request("POST", "/issues.json", body={"issue": body})["issue"]
    out = {"key": _key(c, made["id"]), "id": made["id"]}
    if spec.get("labels") and set(made.get("tag_list") or []) != set(spec["labels"]):
        out["warnings"] = [NO_LABELS]   # 이미 만들었으므로 실패로 끝내지 않는다 — 다시 만들면 중복된다
    return out


def update(c, key: str, fields: dict) -> None:
    issue_id, new = _id(c, key), _fields(c, fields)
    _put(c, issue_id, new)
    now = _issue(c, issue_id)
    if "tag_list" in new and set(now.get("tag_list") or []) != set(new["tag_list"]):
        others = [k for k in fields if k != "labels"]
        raise SystemExit(f"jira-cli: {NO_LABELS}" + (f". 다른 필드는 바꿨다: {', '.join(others)}" if others else ""))
    for field, ref in (("parent_issue_id", "parent"), ("priority_id", "priority"), ("tracker_id", "tracker"), ("assigned_to_id", "assigned_to")):
        if field in new and (now.get(ref) or {}).get("id") != new[field]:
            raise SystemExit(f"jira-cli: {key}의 {ref}가 바뀌지 않았다 — 권한이나 워크플로를 확인한다")


def assign(c, key: str, account: str) -> None:
    update(c, key, {"assignee": account})


def transition(c, key: str, tid: str) -> str | None:
    """옮긴 뒤의 실제 상태 이름. 허용되지 않은 상태는 서버가 오류 없이 무시할 수 있어 앞뒤로 확인한다."""
    issue_id = _id(c, key)
    before = _issue(c, issue_id, "allowed_statuses")
    if str((before.get("status") or {}).get("id")) == tid:
        return _name(before["status"])
    allowed = {str(s["id"]): s.get("name") for s in before.get("allowed_statuses") or []}
    if tid not in allowed:
        raise SystemExit(f"jira-cli: {key}은 상태 {tid}로 바꿀 수 없다 — 가능한 상태: {', '.join(f'{i} {n}' for i, n in allowed.items()) or '없음'}")
    _put(c, issue_id, {"status_id": int(tid)})
    now = _issue(c, issue_id).get("status") or {}
    if str(now.get("id")) != tid:
        raise SystemExit(f"jira-cli: {key}의 상태가 {allowed[tid]}로 바뀌지 않았다 (지금: {_name(now)}) — 권한이나 필수 항목을 확인한다")
    return _name(now)


_LINKS = {"blocks": ("Blocks", "is blocked by"), "relates": ("Relates", "relates"), "duplicates": ("Duplicate", "is duplicated by"),
          "precedes": ("Precedes", "follows")}


def link_types(c) -> list[dict]:
    return [{"name": name, "inward": inward, "outward": kind} for kind, (name, inward) in _LINKS.items()]


def link(c, ltype: str, outward: str, inward: str) -> None:
    kind = next((k for k, (name, _) in _LINKS.items() if ltype.lower() in (k, name.lower())), None)
    if not kind:
        raise SystemExit(f"jira-cli: 관계 '{ltype}'이 없다 — 있는 것: {', '.join(n for n, _ in _LINKS.values())}")
    c.request("POST", f"/issues/{_id(c, outward)}/relations.json",
              body={"relation": {"issue_to_id": int(_id(c, inward)), "relation_type": kind}})


# ---------------------------------------------------------------- 지원하지 않는 것

def _unsupported(what: str):
    def stop(*_a, **_k):
        raise SystemExit(f"jira-cli: Easy Redmine에서는 {what}")
    return stop


search = _unsupported("JQL을 쓸 수 없다 — find를 쓴다")
boards = _unsupported("보드를 지원하지 않는다 — active-sprints를 쓴다")
sprints = _unsupported("보드별 스프린트를 지원하지 않는다 — active-sprints를 쓴다")
