"""pms/easyredmine.py — Easy Redmine(Easy8) REST 구현. jira-cli.py가 불러 쓴다(직접 실행하지 않는다).

지금은 조회만 한다. 쓰기와 Jira 전용 기능은 "지원하지 않는다"는 오류로 끝낸다.
키는 플러그인 안에서 `<접두어>-<번호>`(기본 RM-1234)이고, 여기서만 숫자 ID로 바꾼다.
서버가 모르는 필터를 무시하고 전체를 줄 수 있어, 검색 결과는 조건에 맞는지 다시 본다.
설계: tasks/pms-adapter-design.md §5
"""

from __future__ import annotations

import html
import os
import re
import sys
from datetime import date
from html.parser import HTMLParser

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
    if not body or fmt != "html":
        return body or ""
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
        "labels": issue.get("tag_list") or [],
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
    include = ["attachments"]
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
        else:
            out[name] = issue.get(name)
    return out


def _project_id(c):
    """설정된 프로젝트의 숫자 id. 설정에는 식별자(URL에 보이는 이름)나 숫자를 적는다."""
    if not c.default_project:
        return None
    return _cached(c, "project", lambda: c.request("GET", f"/projects/{c.default_project}.json")["project"]["id"])


def _tracker(c, name: str) -> dict:
    want = (c.conf.get("EPIC_TRACKER") or "Epic") if name.lower() == "epic" else name
    trackers = _cached(c, "trackers", lambda: c.request("GET", "/trackers.json").get("trackers") or [])
    found = next((t for t in trackers if (t.get("name") or "").lower() == want.lower()), None)
    if not found:
        raise SystemExit(f"jira-cli: 유형(tracker) '{want}'이 없다 — 있는 것: {', '.join(t.get('name') or '?' for t in trackers)}")
    return found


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
            seen[i] = _issue(c, i, "children,relations")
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
        out.append({"key": _key(c, i["id"]), "summary": i.get("subject") or "", "done": _closed(c, i), "labels": i.get("tag_list") or [],
                    "blockers": [{"key": k, "done": is_done(int(_id(c, k)))} for k in dict.fromkeys(blockers)],
                    "children": [{"key": _key(c, x["id"]), "done": is_done(x["id"])} for x in i.get("children") or []]})
    return out


# ---------------------------------------------------------------- 코멘트

def comments(c, key: str) -> list[dict]:
    """비공개 메모는 뺀다 — 답과 수정 요청은 PR에 옮겨 적히므로 볼 수 없던 사람에게 드러난다."""
    issue_id = _id(c, key)
    fmt = c.conf.get("BODY_FORMAT") or "html"
    out = []
    for j in _issue(c, issue_id, "journals").get("journals") or []:
        body = to_text(j.get("notes"), fmt)
        if not body.strip() or j.get("private_notes"):
            continue
        user = j.get("user") or {}
        out.append({"id": str(j.get("id")), "url": comment_url(c.base, issue_id, j.get("id")), "body": body,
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


# ---------------------------------------------------------------- 지원하지 않는 것

def _unsupported(what: str):
    def stop(*_a, **_k):
        raise SystemExit(f"jira-cli: Easy Redmine에서는 {what}")
    return stop


search = _unsupported("JQL을 쓸 수 없다 — find를 쓴다")
boards = _unsupported("보드를 지원하지 않는다 — active-sprints를 쓴다")
sprints = _unsupported("보드별 스프린트를 지원하지 않는다 — active-sprints를 쓴다")
render = add_comment = create = update = link = link_types = transition = assign = own_attachments = delete_attachment = upload = \
    _unsupported("아직 조회만 지원한다 (이 명령은 쓰기 단계에서 더한다)")
