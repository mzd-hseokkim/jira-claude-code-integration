"""pms/jira.py — Jira Cloud REST 구현. pms-cli.py가 불러 쓴다(직접 실행하지 않는다).

함수의 `c`는 pms-cli.py의 Client(HTTP·재시도·인증 헤더)다. 다른 PMS는 같은 이름의 함수를 가진 파일을 더해 붙인다.
코멘트는 {id, url, body, created, author: {ids, name}}, 하위작업은 children의 형식으로 돌려준다 — 밖에서는 Jira 원본 JSON을 읽지 않는다.
설계: tasks/pms-adapter-design.md
"""

from __future__ import annotations

import base64
import os
import re
import uuid

ACCOUNT_FORMAT = "(jira: <accountId>)"   # AGENTS.md 승인자 표에 계정을 적는 형식
COMMENT_URL_RE = re.compile(r"^(https?://[^/\s]+(?:/[^?\s]*)?)/browse/([A-Z][A-Z0-9_]*-\d+)\?(?:[^#\s]*&)?focusedCommentId=(\d+)")


def auth_headers(creds: dict) -> dict:
    token = base64.b64encode(f"{creds['JIRA_USERNAME']}:{creds['JIRA_API_TOKEN']}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def issue_url(base: str, key: str) -> str:
    return f"{base}/browse/{key}"


def comment_url(base: str, key: str, comment_id) -> str:
    return f"{issue_url(base, key)}?focusedCommentId={comment_id}"


def comment_refs(text: str) -> set[str]:
    """본문에 적힌 코멘트 URL들의 코멘트 id."""
    return set(re.findall(r"focusedCommentId=(\d+)", text))


# ---------------------------------------------------------------- markdown → wiki

def md_to_wiki(md: str) -> str:
    out, in_code, table_rows = [], False, []

    def flush_table():
        nonlocal table_rows
        if not table_rows:
            return
        header, *rest = table_rows
        out.append("||" + "||".join(header) + "||")
        for r in rest:
            out.append("|" + "|".join(r) + "|")
        table_rows = []

    for line in md.splitlines():
        if line.strip().startswith("```"):
            flush_table()
            if not in_code:
                lang = line.strip()[3:].strip()
                out.append("{code:" + lang + "}" if lang else "{code}")
            else:
                out.append("{code}")
            in_code = not in_code
            continue
        if in_code:
            out.append(line)
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue  # 구분선 행
            table_rows.append([_inline(c) for c in cells])
            continue
        flush_table()
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            out.append(f"h{len(m.group(1))}. {_inline(m.group(2))}")
            continue
        m = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if m:
            depth = len(m.group(1)) // 2 + 1
            out.append("*" * depth + " " + _inline(m.group(2)))
            continue
        m = re.match(r"^(\s*)\d+\.\s+(.*)$", line)
        if m:
            depth = len(m.group(1)) // 2 + 1
            out.append("#" * depth + " " + _inline(m.group(2)))
            continue
        if re.fullmatch(r"\s*-{3,}\s*", line):
            out.append("----")
            continue
        out.append(_inline(line))
    flush_table()
    return "\n".join(out)


def _inline(s: str) -> str:
    s = re.sub(r"`([^`]+)`", r"{{\1}}", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"*\1*", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"[\1|\2]", s)
    return s


# ---------------------------------------------------------------- compaction

def _name(obj, key="name"):
    return obj.get(key) if isinstance(obj, dict) else None


def compact_issue(issue: dict, extra_fields: list[str] | None = None) -> dict:
    f = issue.get("fields") or {}
    out = {
        "key": issue.get("key"),
        "summary": f.get("summary"),
        "status": _name(f.get("status")),
        "issuetype": _name(f.get("issuetype")),
        "priority": _name(f.get("priority")),
        "assignee": _name(f.get("assignee"), "displayName"),
        "parent": (f.get("parent") or {}).get("key"),
        "labels": f.get("labels") or [],
    }
    if "description" in f:
        out["description"] = f.get("description") if isinstance(f.get("description"), str) else None
    if "attachment" in f:
        out["attachments"] = [{"id": x.get("id"), "filename": x.get("filename"), "mimeType": x.get("mimeType"),
                               "size": x.get("size")} for x in f.get("attachment") or []]
    for k in extra_fields or []:
        out[k] = f.get(k)
    return out


# ---------------------------------------------------------------- 이슈

_GET_FIELDS = "summary,status,issuetype,priority,assignee,parent,labels,description,attachment"
_SEARCH_FIELDS = "summary,status,issuetype,priority,assignee,parent"


def get(c, key: str, extra: list[str], raw: bool = False) -> dict:
    data = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": ",".join([_GET_FIELDS, *extra])})
    return data if raw else compact_issue(data, extra)


def search(c, jql: str, limit: int, extra: list[str], raw: bool = False) -> list[dict]:
    if c.default_project and not re.search(r"\bproject\s*(=|in\b)", jql, re.I):
        # ORDER BY는 괄호 밖에 있어야 한다 — 조건부만 감싼다
        m = re.search(r"\s+ORDER\s+BY\s+", jql, re.I)
        where, order = (jql[:m.start()], jql[m.start():]) if m else (jql, "")
        jql = f"project = {c.default_project} AND ({where.strip()}){order}" if where.strip() else f"project = {c.default_project}{order}"
    fields = ",".join([_SEARCH_FIELDS, *extra])
    issues, token = [], None
    while len(issues) < limit:
        q = {"jql": jql, "fields": fields, "maxResults": min(50, limit - len(issues))}
        if token:
            q["nextPageToken"] = token
        data = c.request("GET", "/rest/api/3/search/jql", query=q)
        issues += data.get("issues") or []
        token = data.get("nextPageToken")
        if not token or data.get("isLast"):
            break
    if raw:
        return issues
    return [compact_issue(i, extra) for i in issues[:limit]]


def _quote(v: str) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


_SORTS = {"priority": "priority DESC, created ASC", "created": "created DESC", "status": "status ASC, priority DESC"}


def find(c, cond: dict, limit: int) -> list[dict]:
    """cond: mine, open, parent, type, text, sprint, sort. PMS와 무관한 조건을 JQL로 옮긴다."""
    where = []
    if cond.get("mine"):
        where.append("assignee = currentUser()")
    if cond.get("open"):
        where.append("statusCategory != Done")
    if cond.get("parent"):
        where.append(f"parent = {_quote(cond['parent'])}")
    if cond.get("type"):
        where.append(f"issuetype = {_quote(cond['type'])}")
    if cond.get("text"):
        where.append(f"summary ~ {_quote(cond['text'])}")
    if cond.get("sprint"):
        where.append(f"sprint = {_quote(cond['sprint'])}")
    return search(c, f"{' AND '.join(where)} ORDER BY {_SORTS[cond.get('sort') or 'priority']}", limit, [])


def _done(issue: dict) -> bool:
    return (((issue.get("fields") or {}).get("status") or {}).get("statusCategory") or {}).get("key") == "done"


def child_view(raw: dict) -> dict:
    f = raw.get("fields") or {}
    blockers = {}
    for link in f.get("issuelinks") or []:
        t, other = link.get("type") or {}, link.get("inwardIssue")
        if other and (t.get("name") == "Blocks" or t.get("inward") == "is blocked by"):
            blockers[other["key"]] = _done(other)
    return {"key": raw["key"], "summary": f.get("summary") or "", "done": _done(raw), "labels": f.get("labels") or [],
            "blockers": [{"key": k, "done": d} for k, d in blockers.items()],
            "children": [{"key": s["key"], "done": _done(s)} for s in f.get("subtasks") or []]}


def children(c, key: str) -> list[dict]:
    """끝난 것까지 우선순위 순으로."""
    found = search(c, f"parent = {key} ORDER BY priority DESC, created ASC", 200, ["summary", "labels", "issuelinks", "subtasks"], raw=True)
    return [child_view(i) for i in found]


def create(c, project: str, spec: dict) -> dict:
    fields = {"project": {"key": project}, "summary": spec["summary"], "issuetype": {"name": spec["issuetype"]}}
    if spec.get("description"):
        fields["description"] = md_to_wiki(spec["description"])
    if spec.get("parent"):
        fields["parent"] = {"key": spec["parent"]}
    if spec.get("labels"):
        fields["labels"] = spec["labels"]
    if spec.get("priority"):
        fields["priority"] = {"name": spec["priority"]}
    if spec.get("assignee"):
        who = spec["assignee"]
        fields["assignee"] = {"accountId": whoami(c)["accountId"] if who == "me" else who}
    d = c.request("POST", "/rest/api/2/issue", body={"fields": fields})
    return {"key": d.get("key"), "id": d.get("id")}


def update(c, key: str, fields: dict) -> None:
    if isinstance(fields.get("description"), str):
        fields = {**fields, "description": md_to_wiki(fields["description"])}
    c.request("PUT", f"/rest/api/2/issue/{key}", body={"fields": fields})


def link(c, ltype: str, outward: str, inward: str) -> None:
    # Jira는 inwardIssue가 outwardIssue를 막는다고 저장한다(이름과 반대, 실제 Jira에서 2026-12-26 확인)
    c.request("POST", "/rest/api/2/issueLink",
              body={"type": {"name": ltype}, "inwardIssue": {"key": outward}, "outwardIssue": {"key": inward}})


def link_types(c) -> list[dict]:
    d = c.request("GET", "/rest/api/2/issueLinkType")
    return [{"name": t.get("name"), "inward": t.get("inward"), "outward": t.get("outward")} for t in d.get("issueLinkTypes") or []]


# ---------------------------------------------------------------- 코멘트

def comment_view(base: str, key: str, cm: dict) -> dict:
    author = cm.get("author") or {}
    ids = [str(author[k]).lower() for k in ("accountId", "emailAddress") if author.get(k)]
    return {"id": str(cm.get("id")), "url": comment_url(base, key, cm.get("id")), "body": cm.get("body") or "",
            "created": cm.get("created"), "author": {"ids": ids, "name": author.get("displayName")}}


def comments(c, key: str) -> list[dict]:
    out: list[dict] = []
    while True:
        data = c.request("GET", f"/rest/api/2/issue/{key}/comment",
                         query={"startAt": len(out), "maxResults": 100, "orderBy": "created"})
        page = data.get("comments") or []
        out += [comment_view(c.base, key, cm) for cm in page]
        if not page or len(out) >= (data.get("total") or 0):
            return out


def comment_by_url(c, url: str) -> dict:
    """COMMENT_URL_RE에 맞는 URL의 코멘트. 설정된 Jira가 아니면 ValueError."""
    base, key, comment_id = COMMENT_URL_RE.match(url).groups()
    if c.base != base:
        raise ValueError(f"{url}은 설정된 Jira({c.base})의 주소가 아니다")
    return comment_view(base, key, c.request("GET", f"/rest/api/2/issue/{key}/comment/{comment_id}"))


def add_comment(c, key: str, body: str) -> dict:
    """body는 md_to_wiki로 바꾼 본문이다."""
    data = c.request("POST", f"/rest/api/2/issue/{key}/comment", body={"body": body})
    return {"id": data.get("id"), "created": data.get("created")}


def render(c, text: str) -> str:
    """코멘트로 보낼 본문. 승인·답 줄 검사는 변환한 글도 봐야 해서 pms-cli.py가 먼저 부른다."""
    return md_to_wiki(text)


def visible(body: str) -> str:
    """저장될 본문을 답 파서가 읽는 줄 단위 글로."""
    return body


# ---------------------------------------------------------------- 상태·사람

def transitions(c, key: str) -> list[dict]:
    data = c.request("GET", f"/rest/api/2/issue/{key}/transitions")
    return [{"id": t.get("id"), "name": t.get("name"), "to": _name(t.get("to"))} for t in data.get("transitions") or []]


def transition(c, key: str, tid: str) -> str | None:
    """옮긴 뒤의 실제 상태 이름."""
    c.request("POST", f"/rest/api/2/issue/{key}/transitions", body={"transition": {"id": tid}})
    after = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": "status"})
    return _name((after.get("fields") or {}).get("status"))


def whoami(c) -> dict:
    d = c.request("GET", "/rest/api/2/myself")
    return {"accountId": d.get("accountId"), "displayName": d.get("displayName"), "email": d.get("emailAddress")}


def assign(c, key: str, account: str) -> None:
    c.request("PUT", f"/rest/api/2/issue/{key}/assignee", body={"accountId": account})


# ---------------------------------------------------------------- 프로젝트·스프린트

def projects(c) -> list[dict]:
    d = c.request("GET", "/rest/api/2/project/search", query={"maxResults": 50})
    return [{"key": p.get("key"), "name": p.get("name"), "type": p.get("projectTypeKey")} for p in d.get("values") or []]


def boards(c, project: str | None) -> list[dict]:
    d = c.request("GET", "/rest/agile/1.0/board", query={"projectKeyOrId": project} if project else None)
    return [{"id": b.get("id"), "name": b.get("name"), "type": b.get("type")} for b in d.get("values") or []]


def sprints(c, board: str, state: str) -> list[dict]:
    d = c.request("GET", f"/rest/agile/1.0/board/{board}/sprint", query={"state": state})
    return [{"id": s.get("id"), "name": s.get("name"), "state": s.get("state"),
             "startDate": s.get("startDate"), "endDate": s.get("endDate")} for s in d.get("values") or []]


def active_sprints(c) -> list[dict]:
    """기본 프로젝트의 보드들에서 진행 중인 스프린트. 스프린트가 없는 보드(Kanban)는 건너뛴다."""
    found = {}
    for b in boards(c, c.default_project):
        if b["type"] == "kanban":
            continue
        try:
            rows = sprints(c, b["id"], "active")
        except Exception as e:
            if getattr(e, "code", None) != 400:   # 400: 스프린트를 켜지 않은 보드
                raise
            continue
        for s in rows:
            found.setdefault(s["id"], {k: s[k] for k in ("id", "name", "startDate", "endDate")})
    return list(found.values())


# ---------------------------------------------------------------- 첨부

def own_attachments(c, key: str) -> list[dict]:
    """본인이 올린 첨부 [{id, filename}]."""
    me = c.request("GET", "/rest/api/2/myself").get("accountId")
    issue = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": "attachment"})
    return [{"id": x.get("id"), "filename": x.get("filename")} for x in (issue.get("fields") or {}).get("attachment") or []
            if (x.get("author") or {}).get("accountId") == me]


def delete_attachment(c, attachment_id: str) -> None:
    c.request("DELETE", f"/rest/api/2/attachment/{attachment_id}")


def upload(c, key: str, name: str, content: bytes) -> str | None:
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    d = c.request("POST", f"/rest/api/2/issue/{key}/attachments", raw_body=body,
                  extra_headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "X-Atlassian-Token": "no-check"})
    return d[0].get("id") if isinstance(d, list) and d else None


def download(c, attachment_id: str, out_dir: str) -> dict:
    meta = c.request("GET", f"/rest/api/2/attachment/{attachment_id}")
    path = os.path.join(out_dir, os.path.basename(meta.get("filename") or attachment_id))
    with open(path, "wb") as f:
        f.write(c.request("GET", meta["content"], binary=True))
    return {"id": attachment_id, "path": path, "mimeType": meta.get("mimeType"), "size": meta.get("size")}
