#!/usr/bin/env python3
"""jira-cli.py — atlassian MCP를 대체하는 Jira Cloud REST CLI (표준 라이브러리만, v0.59.0+).

Usage:
    python3 jira-cli.py <subcommand> [args] [--fields f1,f2] [--raw]

Subcommands (MCP 도구 1:1):
    get <KEY>                          이슈 조회 (압축: key/summary/status/issuetype/priority/assignee/parent/labels/description/attachments)
    search "<JQL>" [--limit N]         이슈 검색 (압축 목록). JIRA_DEFAULT_PROJECT가 있고 JQL에 project 조건이 없으면 자동 삽입
    comment <KEY> <markdown|-|@file>   코멘트 추가 (markdown → wiki markup 변환, v2 API)
    transitions <KEY>                  가능한 전이 목록 [{id,name}]
    transition <KEY> <id|name>         상태 전이 (name도 허용 — transitions에서 매칭)
    whoami                             {accountId, displayName, email}
    assign <KEY> [accountId|me]        담당자 지정 (기본 me)
    update <KEY> '<fields json>'       fields 부분 갱신 (예: '{"labels":["x"]}', '{"parent":{"key":"MAE-1"}}')
    create '<json>'                    이슈 생성: {"project","summary","issuetype","description"(md),"parent","labels","priority","assignee"}
    link <TYPE> <OUTWARD-KEY> <INWARD-KEY>   이슈 링크 (예: Blocks MAE-1 MAE-2 = MAE-1 blocks MAE-2)
    epic-link <KEY> <EPIC-KEY>         Epic 연결 (parent 필드)
    boards [PROJECT]                   애자일 보드 목록
    sprints <BOARD-ID> [active|future|closed]   스프린트 목록
    projects                           프로젝트 목록
    link-types                         링크 타입 목록
    attach <KEY> <file> [<file>...] [--artifact]   첨부 업로드. --artifact: 이름을 <KEY>.<파일명>으로 올리고,
                                       본인이 올린 같은 이름의 기존 첨부를 지운다 (산출물 갱신용, v0.70.0)
    download <DIR> <ATTACHMENT-ID>...  첨부 다운로드 → DIR/<filename> (id는 get의 attachments[].id)
    answers ask <KEY> [--all] [--ctx <file>]  답 없는 `via: jira` 질문을 이슈 코멘트 `## Questions Pending` 하나로 올리고
                                       질문마다 commentUrl을 기록 (v0.94.0). 이미 올린 질문은 건너뛴다. --all이면 session 질문도
                                       jira로 바꿔 올린다(묻지 않는 실행). 출력 {key, asked, url}
    fixes pull <KEY> [--ctx <file>]    이슈 코멘트의 수정 요청(`FIX <고칠 것>`, 빈 줄이나 다음 FIX 전까지가 한 건)을 읽는다 (v0.96.0).
                                       작업 담당자와 승인자 표에 Jira 계정이 적힌 사람만 인정. `## Fix Result` 답글이 달린 요청은 뺀다.
                                       출력 {key, fixes: [{id, url, items}], ignored}. context는 auto-run.py가 기록한다
    answers pull <KEY> [--ctx <file>]  이슈 코멘트의 답(`ANSWER Q-NN <번호> [메모: …]`)과 위임(`DELEGATE defaultable`)을
                                       worktree context questions에 기록 (v0.92.0). 작업 담당자(이 Jira 토큰의 주인)와
                                       base 브랜치 AGENTS.md 승인자 표에 `(jira: <accountId|email>)`로 병기된 사람 중 그 산출물의 승인자만 인정.
                                       질문을 묻기 전 코멘트는 무시. 위험 신호가 있는 이슈에는 위임을 적용하지 않는다.
                                       출력 {key, all_answered, open, applied, delegated, ignored}. --ctx 기본 ./.jira-context.json

Output: 기본 압축 JSON (LLM 소비용 — avatar/self URL/reporter/worklog는 절대 포함하지 않음).
        --fields로 raw 필드 추가, --raw로 API 응답 전체.
Exit:   0 성공 / 1 HTTP 4xx·5xx (stderr: "jira-cli: <code> <reason> — <hint>") / 2 네트워크·인자·자격증명 오류.

    config set <url> <username> <token> [project]   워크스페이스 자격증명을 메인 레포 .jira-context.json의 jira 블록에 기록
    config show                        jira 블록 조회 (토큰은 마스킹)

자격증명 조회 순서 (v0.60.0 — 워크스페이스 단위, 정본은 메인 레포 .jira-context.json 한 곳):
    1. .jira-context.json의 `jira` 블록 {url, username, apiToken, project} — cwd → git 메인 레포 루트(`--git-common-dir` 기준;
       worktree에서도 메인 레포 파일을 읽으므로 토큰 복제본이 생기지 않는다)
    2. env JIRA_URL / JIRA_USERNAME / JIRA_API_TOKEN
    3. (레거시 폴백, Phase B 종료 시 제거) .mcp.json / ~/.claude.json / .claude/settings.local.json / ~/.claude/settings.json의 mcpServers.atlassian.env
    2·3에서 찾으면 메인 레포 .jira-context.json에 jira 블록을 자동 기입한다 (1회; .gitignore에 .jira-context.json이 없으면 추가) — 다음부터 1이 정본.

`jira` 블록의 apiToken은 어떤 출력에도 echo하지 않는다 (config show는 마스킹). 스킬은 이 블록을 인용·출력하지 않는다.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# ---------------------------------------------------------------- credentials

_CRED_KEYS = ("JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN")


def _git_toplevel() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _env_from_mcp_block(obj: dict) -> dict | None:
    srv = (obj.get("mcpServers") or {}).get("atlassian") or {}
    env = srv.get("env") or obj.get("env") or {}
    if all(env.get(k) for k in _CRED_KEYS):
        return {k: env[k] for k in _CRED_KEYS} | {"JIRA_DEFAULT_PROJECT": env.get("JIRA_DEFAULT_PROJECT")}
    return None


def _git_main_root() -> str | None:
    """worktree에서도 메인 레포 루트를 돌려준다 (--git-common-dir의 부모)."""
    try:
        out = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        if out.returncode != 0 or not out.stdout.strip():
            return None
        common = out.stdout.strip()
        if not os.path.isabs(common):
            common = os.path.join(os.getcwd(), common)
        return os.path.dirname(os.path.abspath(common))
    except (OSError, subprocess.SubprocessError):
        return None


def _context_candidates() -> list[str]:
    roots = [os.getcwd()]
    for r in (_git_toplevel(), _git_main_root()):
        if r and r not in roots:
            roots.append(r)
    # worktree-local context가 repoRoot를 가리키면 그것도 후보
    try:
        with open(os.path.join(os.getcwd(), ".jira-context.json"), encoding="utf-8") as f:
            rr = json.load(f).get("repoRoot")
        if rr and rr not in roots:
            roots.append(rr)
    except (OSError, ValueError):
        pass
    return [os.path.join(r, ".jira-context.json") for r in roots]


def _creds_from_context() -> dict | None:
    upd = _load_script("jira-context-update.py")
    for path in _context_candidates():
        try:
            j = json.loads(upd.read_text(path)).get("jira") or {}
        except (OSError, ValueError):
            continue
        if j.get("url") and j.get("username") and j.get("apiToken"):
            return {"JIRA_URL": j["url"], "JIRA_USERNAME": j["username"], "JIRA_API_TOKEN": j["apiToken"],
                    "JIRA_DEFAULT_PROJECT": j.get("project") or os.environ.get("JIRA_DEFAULT_PROJECT")}
    return None


def _ensure_gitignored(root: str) -> bool:
    """.jira-context.json이 .gitignore에 없으면 추가한다 (없으면 생성). 추가했으면 True."""
    gi = os.path.join(root, ".gitignore")
    try:
        with open(gi, encoding="utf-8") as f:
            content = f.read()
    except OSError:
        content = ""
    if ".jira-context.json" in content.splitlines():
        return False
    with open(gi, "a", encoding="utf-8") as f:
        if content and not content.endswith("\n"):
            f.write("\n")
        f.write("\n# Jira integration (local dev context — contains credentials)\n.jira-context.json\n")
    print(f"jira-cli: .gitignore에 .jira-context.json 추가함 ({gi})", file=sys.stderr)
    return True


def _write_jira_block(path: str, block: dict) -> None:
    """context의 jira 블록만 바꾼다. 읽지 못한 파일은 덮어쓰지 않는다 — 큐와 단계 기록이 들어 있다."""
    upd = _load_script("jira-context-update.py")
    with upd.file_lock(upd.lock_file(path)):
        try:
            ctx = upd.read_ctx(path) if os.path.exists(path) else {}
        except upd.ContextError as e:
            raise SystemExit(f"jira-cli: {e}")
        ctx["jira"] = block
        upd.write_ctx(path, ctx)


def _persist_to_context(creds: dict, source: str) -> None:
    """jira 블록이 없을 때 env/레거시에서 찾은 자격증명을 메인 레포 .jira-context.json에 1회 기입 (자동 마이그레이션)."""
    root = _git_main_root() or _git_toplevel()
    if not root:
        return
    _ensure_gitignored(root)
    path = os.path.join(root, ".jira-context.json")
    try:
        _write_jira_block(path, {"url": creds["JIRA_URL"].rstrip("/"), "username": creds["JIRA_USERNAME"],
                                 "apiToken": creds["JIRA_API_TOKEN"], "project": creds.get("JIRA_DEFAULT_PROJECT")})
        print(f"jira-cli: 자격증명을 {source}에서 찾아 {path}의 jira 블록에 기입함 (다음부터 이 파일이 정본)", file=sys.stderr)
    except (OSError, SystemExit) as e:
        print(f"jira-cli: jira 블록 기입 실패 — {e}", file=sys.stderr)


def load_credentials() -> dict:
    found = _creds_from_context()
    if found:
        return found
    if all(os.environ.get(k) for k in _CRED_KEYS):
        creds = {k: os.environ[k] for k in _CRED_KEYS} | {"JIRA_DEFAULT_PROJECT": os.environ.get("JIRA_DEFAULT_PROJECT")}
        _persist_to_context(creds, "환경변수")
        return creds
    home = os.path.expanduser("~")
    roots = [os.getcwd()]
    top = _git_toplevel()
    if top and top not in roots:
        roots.append(top)
    candidates = [os.path.join(r, ".mcp.json") for r in roots]
    candidates.append(os.path.join(home, ".claude.json"))
    candidates += [os.path.join(r, ".claude", "settings.local.json") for r in roots]
    candidates.append(os.path.join(home, ".claude", "settings.json"))
    for path in candidates:
        try:
            with open(path, encoding="utf-8") as f:
                obj = json.load(f)
        except (OSError, ValueError):
            continue
        found = _env_from_mcp_block(obj)
        if not found:
            for proj in (obj.get("projects") or {}).values():
                found = _env_from_mcp_block(proj)
                if found:
                    break
        if found:
            _persist_to_context(found, os.path.basename(path))
            return found
    raise SystemExit("jira-cli: 자격증명을 찾지 못함 — `jira-cli.py config set <url> <username> <token> [project]` 또는 /jira setup 실행")


# ---------------------------------------------------------------- http

class JiraError(Exception):
    def __init__(self, code: int, reason: str, body: str):
        super().__init__(f"{code} {reason}")
        self.code, self.reason, self.body = code, reason, body
        self.retry_after = 0


_HINTS = {401: "토큰/이메일 확인 (/jira setup)", 403: "권한 없음", 404: "이슈 키/엔드포인트 확인", 400: "요청 필드 확인"}


RETRY_DELAYS = (1, 4)   # 초. 일시적인 오류면 이 간격으로 다시 시도한다


class Client:
    def __init__(self, creds: dict):
        self.base = creds["JIRA_URL"].rstrip("/")
        token = base64.b64encode(f"{creds['JIRA_USERNAME']}:{creds['JIRA_API_TOKEN']}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}
        self.default_project = creds.get("JIRA_DEFAULT_PROJECT")

    def request(self, method: str, path: str, body: dict | None = None, query: dict | None = None,
                raw_body: bytes | None = None, extra_headers: dict | None = None, binary: bool = False):
        url = path if path.startswith("http") else self.base + path
        if query:
            url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = "application/json"
        if extra_headers:
            headers.update(extra_headers)
        for delay in (*RETRY_DELAYS, None):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                return self._send(req, binary)
            except JiraError as e:
                # 쓰기는 서버가 처리하지 않은 것이 확실한 429만 다시 보낸다 — 코멘트가 두 번 달리지 않게
                if delay is None or not (e.code == 429 or (method == "GET" and e.code >= 500)):
                    raise
                delay = max(delay, e.retry_after)
            except OSError as e:
                if delay is None or method != "GET":
                    raise SystemExit(f"jira-cli: 네트워크 오류 — {getattr(e, 'reason', e)}") from None
            time.sleep(delay)

    def _send(self, req, binary: bool):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                if binary:
                    return resp.read()
                text = resp.read().decode("utf-8")
                return json.loads(text) if text.strip() else {}
        except urllib.error.HTTPError as e:
            err = JiraError(e.code, e.reason, e.read().decode("utf-8", "replace"))
            wait = (e.headers.get("Retry-After") or "") if e.headers else ""
            err.retry_after = min(int(wait), 30) if wait.isdigit() else 0
            raise err from None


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


# ---------------------------------------------------------------- commands

_GET_FIELDS = "summary,status,issuetype,priority,assignee,parent,labels,description,attachment"
_SEARCH_FIELDS = "summary,status,issuetype,priority,assignee,parent"


def cmd_get(c: Client, a: list[str], opt: dict):
    key = _arg(a, 0, "KEY")
    fields = _GET_FIELDS + ("," + opt["fields"] if opt.get("fields") else "")
    data = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": fields})
    return data if opt.get("raw") else compact_issue(data, _split(opt.get("fields")))


def cmd_search(c: Client, a: list[str], opt: dict):
    jql = _arg(a, 0, "JQL")
    if c.default_project and not re.search(r"\bproject\s*(=|in\b)", jql, re.I):
        # ORDER BY는 괄호 밖에 있어야 한다 — 조건부만 감싼다
        m = re.search(r"\s+ORDER\s+BY\s+", jql, re.I)
        where, order = (jql[:m.start()], jql[m.start():]) if m else (jql, "")
        jql = f"project = {c.default_project} AND ({where.strip()}){order}" if where.strip() else f"project = {c.default_project}{order}"
    limit = int(opt.get("limit") or 20)
    fields = _SEARCH_FIELDS + ("," + opt["fields"] if opt.get("fields") else "")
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
    if opt.get("raw"):
        return issues
    return [compact_issue(i, _split(opt.get("fields"))) for i in issues[:limit]]


def _read_text_arg(s: str) -> str:
    if s == "-":
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        return sys.stdin.read()
    if s.startswith("@"):
        with open(s[1:], encoding="utf-8") as f:
            return f.read()
    return s


# sdlc-gate.py의 APPROVAL_RE와 같은 패턴. 에이전트는 승인 형식의 글을 쓰지 않는다 (SD-COM-ROL-002)
_APPROVAL_RE = re.compile(r"^[ \t>*_`]*APPROVE[ \t]+(intent|spec|plan)[ \t]+[0-9a-fA-F]{7,40}\b", re.I | re.M)


# 질문의 답과 사전 위임 (v0.92.0). 승인과 같이 사람이 직접 남긴다 — 에이전트가 쓰는 코멘트에는 이 줄이 들어갈 수 없다.
# 앞부분은 목록·인용·코드 서식(`{{…}}`)과 사람 언급(`[~accountid:…]`)을 허용한다. 안내문에서 복사하거나 목록으로 적은 답,
# Jira가 답글 앞에 넣은 언급 뒤에 이어 쓴 답도 사람의 답이다.
_LINE_HEAD = r"^[ \t>*_`#{+-]*(?:\d+\.[ \t]+)?(?:\[~[^\]\n]*\][ \t,:]*)*[ \t*_`{]*"
_ANSWER_RE = re.compile(_LINE_HEAD + r"ANSWER[ \t]+(Q-\d+)(?:[ \t]*[:.,][ \t]*|[ \t]+)(\d+)(?!\d)번?(.*)$", re.I)
_ANSWER_LIKE_RE = re.compile(_LINE_HEAD + r"ANSWER[ \t:]+Q-?\d", re.I | re.M)
_DELEGATE_RE = re.compile(_LINE_HEAD + r"DELEGATE[ \t]+defaultable[ \t*_`}.]*$", re.I)
_DELEGATE_LIKE_RE = re.compile(_LINE_HEAD + r"DELEGATE[ \t]+defaultable\b", re.I | re.M)
# 수정 요청 (v0.96.0). PR의 `FIX`(sdlc-gate.py)와 같은 뜻이고 대문자만 읽는다.
_FIX_RE = re.compile(_LINE_HEAD + r"FIX(?:[ \t]*:|[ \t])[ \t]*(\S.*)$")
_FIX_LIKE_RE = re.compile(_LINE_HEAD + r"FIX(?:[ \t]*:|[ \t])[ \t]*\S", re.M)
FIX_RESULT = "Fix Result"   # 답글 제목. Jira는 제목 표기를 바꿔 저장하므로 글자만 본다
# 번호 뒤에 이런 말이 있으면 고른 선택지가 번호와 다를 수 있다 ("1 말고 2", "1은 안 됩니다")
_UNCLEAR_RE = re.compile(r"\d|말고|아니|않|안 |취소|보류|\bnot\b|\bor\b", re.I)


def parse_answers(body: str) -> tuple[list[tuple[str, int, str]], bool, list[str]]:
    """코멘트 본문 → ([(Q-NN, 번호, 메모)], 위임 여부, 뜻을 정할 수 없어 쓰지 않은 줄)."""
    answers, delegated, unread = [], False, []
    for line in (body or "").splitlines():
        if _DELEGATE_RE.match(line):
            delegated = True
            continue
        m = _ANSWER_RE.match(line)
        if m:
            rest = m.group(3).strip(" \t*_`}.,")
            memo = re.match(r"메모[ \t]*:[ \t]*(.*)$", rest)
            if memo or not _UNCLEAR_RE.search(rest):
                answers.append((f"Q-{int(m.group(1)[2:]):02d}", int(m.group(2)), memo.group(1) if memo else rest))
                continue
        if m or _ANSWER_LIKE_RE.match(line) or _DELEGATE_LIKE_RE.match(line):
            unread.append(line.strip())
    return answers, delegated, unread


def parse_fixes(body: str) -> list[str]:
    """코멘트 본문의 `FIX <고칠 것>` 목록. 이어진 줄은 같은 요청이다."""
    out: list[str] = []
    more = False
    for line in (body or "").splitlines():
        m = _FIX_RE.match(line)
        if m:
            out.append(m.group(1).strip(" \t*_`}"))
            more = True
        elif more and line.strip():
            out[-1] += " " + line.strip()
        else:
            more = False
    return out


def cmd_comment(c: Client, a: list[str], opt: dict):
    key = _arg(a, 0, "KEY")
    text = _read_text_arg(_arg(a, 1, "markdown"))
    if _APPROVAL_RE.search(text):
        raise SystemExit("jira-cli: 승인 토큰(APPROVE <intent|spec|plan> <SHA>) 줄이 든 코멘트는 쓸 수 없다 — 승인은 승인자가 직접 남긴다")
    body = md_to_wiki(text)
    # 변환한 본문도 본다 — "- ANSWER …"는 변환 뒤 목록이 되어 답으로 읽힌다
    if any(r.search(t) for r in (_ANSWER_LIKE_RE, _DELEGATE_LIKE_RE) for t in (text, body)):
        raise SystemExit("jira-cli: 답(ANSWER Q-NN <번호>)·위임(DELEGATE defaultable) 줄이 든 코멘트는 쓸 수 없다 — 답과 위임은 사람이 직접 남긴다. "
                         "안내 문장 안에 형식을 적을 때는 줄 맨 앞에 두지 않는다")
    if any(_FIX_LIKE_RE.search(t) for t in (text, body)):
        raise SystemExit("jira-cli: `FIX`로 시작하는 줄이 든 코멘트는 쓸 수 없다 — 수정 요청은 사람이 직접 남긴다. 알릴 내용이면 다른 말로 시작한다")
    data = c.request("POST", f"/rest/api/2/issue/{key}/comment", body={"body": body})
    return {"id": data.get("id"), "created": data.get("created")}


def _load_script(name: str):
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ts(value: str | None):
    """Jira created(2026-12-17T10:00:00.000+0900)·context(2026-12-17T01:00:00Z) → aware datetime."""
    from datetime import datetime
    if not value:
        return None
    v = re.sub(r"\.\d+", "", value).replace("Z", "+0000")
    try:
        return datetime.strptime(v, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def worker_accounts(c: Client, login: str) -> list[dict]:
    """작업 담당자 본인의 Jira 계정. 본인 작업이면 승인자 표에 적지 않아도 답을 인정한다."""
    if not login:
        return []
    me = cmd_whoami(c, [], {})
    return [{"role": "작업 담당자", "login": login, "jira": str(v).lower()} for v in (me["accountId"], me["email"]) if v]


def collect_answers(questions: list[dict], comments: list[dict], approvers: list[dict], base_url: str, key: str,
                    allowed=None, risk: bool = False):
    """코멘트에서 답·위임을 골라 context --questions 항목으로 만든다 → (entries, delegated ids, ignored).

    allowed(question) → 그 질문에 답할 수 있는 login 집합. None이면 승인자 표의 모든 사람.
    """
    by_jira = {x["jira"]: x["login"] for x in approvers}
    known = {q["id"]: q for q in questions}
    pending = {i: q for i, q in known.items() if not q.get("answer")}
    can = allowed or (lambda q: set(by_jira.values()))
    found: dict[str, dict] = {}
    delegations, ignored = [], []
    for cm in sorted(comments, key=lambda x: (_ts(x.get("created")) is None, _ts(x.get("created")) or 0)):
        url = f"{base_url}/browse/{key}?focusedCommentId={cm.get('id')}"
        answers, delegates, unread = parse_answers(cm.get("body") or "")
        if not (answers or delegates or unread):
            continue
        author = cm.get("author") or {}
        ids = {str(author.get(k) or "").lower() for k in ("accountId", "emailAddress")} - {""}
        login = next((by_jira[i] for i in ids if i in by_jira), None)
        if login is None:
            ignored.append({"url": url, "reason": f"작성자 {author.get('displayName') or '?'}는 작업 담당자도, AGENTS.md 승인자 표에 Jira 계정이 적힌 사람도 아니다"})
            continue
        ignored += [{"url": url, "reason": f"형식을 읽지 못했다: {line[:80]}"} for line in unread]
        at = _ts(cm.get("created"))
        if delegates:
            delegations.append({"url": url, "by": login, "at": at})
        for qid, num, memo in answers:
            q = known.get(qid)
            if q is None:
                ignored.append({"url": url, "reason": f"{qid} 질문이 없다"})
                continue
            opts = q.get("options") or []
            if not 1 <= num <= len(opts):
                ignored.append({"url": url, "reason": f"{qid} 선택지 번호 {num}이 없다 (1~{len(opts)})"})
                continue
            choice = opts[num - 1]["label"]
            if qid not in pending:
                answered = _ts(q.get("answeredAt"))
                if answered and at and at > answered and choice != (q.get("answer") or {}).get("choice"):
                    ignored.append({"url": url, "reason": f"{qid}는 이미 다른 답으로 반영했다. 바꾸려면 작업 담당자가 세션에서 정한다"})
                continue
            asked = _ts(q.get("askedAt"))
            if asked and at and at < asked:
                ignored.append({"url": url, "reason": f"{qid} 질문을 묻기 전 코멘트"})
                continue
            if login not in can(q):
                ignored.append({"url": url, "reason": f"@{login}은 {qid}({q.get('artifact') or '-'})의 승인자가 아니다"})
                continue
            found[qid] = {"id": qid, "answer": {"choice": choice, "note": memo, "source": "jira", "url": url, "by": login}}
    delegated = []
    if delegations and risk:
        ignored.append({"url": delegations[-1]["url"], "reason": "위험 신호가 있는 이슈에는 사전 위임을 적용하지 않는다"})
    elif delegations:
        for qid, q in pending.items():
            if qid in found or q.get("class") != "defaultable" or not q.get("options"):
                continue
            # 사람이 질문과 분류를 본 뒤에 남긴 위임만 쓴다
            asked = _ts(q.get("askedAt"))
            d = next((d for d in reversed(delegations) if asked and d["at"] and d["at"] >= asked and d["by"] in can(q)), None)
            if d is None:
                ignored.append({"url": delegations[-1]["url"], "reason": f"{qid}에는 위임을 적용하지 않는다 (질문보다 먼저 썼거나 이 질문의 승인자가 아니다)"})
                continue
            found[qid] = {"id": qid, "answer": {"choice": q["options"][0]["label"], "note": "사전 위임 — 권하는 선택지",
                                                "source": "delegated", "url": d["url"], "by": d["by"]}}
            delegated.append(qid)
    return list(found.values()), delegated, ignored


def _all_comments(c: Client, key: str) -> list[dict]:
    out: list[dict] = []
    while True:
        data = c.request("GET", f"/rest/api/2/issue/{key}/comment",
                         query={"startAt": len(out), "maxResults": 100, "orderBy": "created"})
        page = data.get("comments") or []
        out += page
        if not page or len(out) >= (data.get("total") or 0):
            return out


def questions_comment(questions: list[dict], logins: list[str]) -> str:
    out = ["## Questions Pending", "", "정할 것이 있어 작업을 멈췄습니다. 답이 모이면 이어서 진행합니다.", ""]
    for q in questions:
        first, *rest = str(q.get("text")).splitlines()
        out.append(f"- {q['id']}. {first} ({q.get('class') or 'blocking'})")
        out += [f"  {line}" for line in rest]   # 질문에 딸린 목록은 질문 아래에 둔다
        out += [f"  - {i}번: {o.get('label')}" + (f" — {o['effect']}" if o.get("effect") else "") + (" (제안)" if i == 1 else "")
                for i, o in enumerate(q.get("options") or [], 1)]
    first = questions[0]["id"]
    out += ["", f"답은 이 이슈에 코멘트로 남겨 주세요. 질문마다 한 줄씩 `ANSWER {first} 1`처럼 번호로 답합니다. "
                f"덧붙일 말은 `ANSWER {first} 2 메모: <내용>`처럼 씁니다."]
    if any(q.get("class") == "defaultable" for q in questions):
        out.append("")
        out.append("defaultable 질문을 모두 제안대로 진행해도 되면 `DELEGATE defaultable` 한 줄만 남겨도 됩니다.")
    out += ["", f"답할 사람: {', '.join('@' + x for x in logins)}" if logins else
            "답할 사람의 Jira 계정을 알 수 없습니다. AGENTS.md 승인자 표의 계정 옆에 `(jira: <accountId>)`를 적어 base 브랜치에 머지해 주세요."]
    return "\n".join(out)


def ask_questions(c: Client, key: str, ctx_file: str, ctx: dict, include_session: bool) -> dict:
    todo = [q for q in ctx.get("questions") or [] if not q.get("answer") and not q.get("commentUrl")
            and (include_session or q.get("via") == "jira")]
    if not todo:
        return {"key": key, "asked": [], "url": None}
    gate = _load_script("sdlc-gate.py")
    agents_md, _ = gate.base_agents(os.path.dirname(ctx_file), ctx)
    can = gate.answerers(ctx, agents_md)
    mapped = [gate.current_login(), *(x["login"] for x in gate.parse_approver_jira(agents_md))]
    who = sorted({x for q in todo for x in can(q)} & set(mapped))
    made = cmd_comment(c, [key, questions_comment(todo, who)], {})
    url = f"{c.base}/browse/{key}?focusedCommentId={made['id']}"
    upd = _load_script("jira-context-update.py")
    upd.update_context(ctx_file, key, "-", "-", upd._now_utc_iso(),
                       questions=[{"id": q["id"], "via": "jira", "commentUrl": url} for q in todo])
    return {"key": key, "asked": [q["id"] for q in todo], "url": url}


def cmd_answers(c: Client, a: list[str], opt: dict):
    sub = _arg(a, 0, "ask|pull")
    if sub not in ("ask", "pull"):
        raise SystemExit("jira-cli: answers 서브커맨드는 ask, pull이다")
    key = _arg(a, 1, "KEY")
    ctx_file = os.path.abspath(opt.get("ctx") or ".jira-context.json")
    try:
        ctx = json.loads(_load_script("jira-context-update.py").read_text(ctx_file))
    except (OSError, ValueError) as e:
        raise SystemExit(f"jira-cli: context를 읽지 못함 — {ctx_file}: {e}")
    if sub == "ask":
        return ask_questions(c, key, ctx_file, ctx, bool(opt.get("all")))
    questions = ctx.get("questions") or []
    entries, delegated, ignored = [], [], []
    if any(not q.get("answer") for q in questions):
        gate = _load_script("sdlc-gate.py")
        agents_md, _ = gate.base_agents(os.path.dirname(ctx_file), ctx)
        approvers = worker_accounts(c, gate.current_login()) + gate.parse_approver_jira(agents_md)
        entries, delegated, ignored = collect_answers(
            questions, _all_comments(c, key), approvers, c.base, key,
            gate.answerers(ctx, agents_md), bool(ctx.get("riskSignals")))
        if not approvers:
            ignored.append({"url": None, "reason": "gh 로그인을 확인하지 못했고 승인자 표에도 Jira 계정이 없어 답한 사람을 확인할 수 없다"})
    if entries:
        upd = _load_script("jira-context-update.py")
        upd.update_context(ctx_file, key, "-", "-", upd._now_utc_iso(), questions=entries)
        questions = upd.read_ctx(ctx_file).get("questions") or []
    open_ids = [q.get("id") for q in questions if not q.get("answer")]
    return {"key": key, "all_answered": not open_ids, "open": open_ids,
            "applied": [e["id"] for e in entries if e["id"] not in delegated], "delegated": delegated, "ignored": ignored}


def collect_fixes(comments: list[dict], approvers: list[dict], base_url: str, key: str) -> tuple[list[dict], list[dict]]:
    """코멘트의 수정 요청 → (아직 답글이 없는 요청, 인정하지 않은 요청). 코멘트 하나가 한 항목이다."""
    allowed = {x["jira"] for x in approvers}
    done = {i for cm in comments if FIX_RESULT in (cm.get("body") or "")
            for i in re.findall(r"focusedCommentId=(\d+)", cm["body"])}
    todo, ignored = [], []
    for cm in comments:
        items = [] if str(cm.get("id")) in done or FIX_RESULT in (cm.get("body") or "") else parse_fixes(cm.get("body") or "")
        if not items:
            continue
        url = f"{base_url}/browse/{key}?focusedCommentId={cm.get('id')}"
        author = cm.get("author") or {}
        if not {str(author.get(k) or "").lower() for k in ("accountId", "emailAddress")} & allowed:
            ignored.append({"url": url, "reason": f"작성자 {author.get('displayName') or '?'}는 작업 담당자도, AGENTS.md 승인자 표에 Jira 계정이 적힌 사람도 아니다"})
            continue
        todo.append({"id": f"j{cm.get('id')}", "url": url, "thread": None, "items": items})
    return todo, ignored


def fix_reply(c: Client, key: str, url: str, text: str) -> None:
    """수정 요청에 결과를 답한다. 이 답글이 있으면 그 요청은 끝난 것으로 읽는다."""
    cmd_comment(c, [key, f"## {FIX_RESULT}\n\n{text}\n\n요청: {url}"], {})


def cmd_fixes(c: Client, a: list[str], opt: dict):
    if _arg(a, 0, "pull") != "pull":
        raise SystemExit("jira-cli: fixes 서브커맨드는 pull이다")
    key = _arg(a, 1, "KEY")
    ctx_file = os.path.abspath(opt.get("ctx") or ".jira-context.json")
    try:
        ctx = json.loads(_load_script("jira-context-update.py").read_text(ctx_file))
    except (OSError, ValueError) as e:
        raise SystemExit(f"jira-cli: context를 읽지 못함 — {ctx_file}: {e}")
    try:
        comments = _all_comments(c, key)
    except JiraError as e:
        if e.code != 404:
            raise
        comments = []   # Jira에 없는 이슈(연습용 저장소) — 읽을 요청도 없다
    if not any(_FIX_LIKE_RE.search(cm.get("body") or "") for cm in comments):
        return {"key": key, "fixes": [], "ignored": []}
    gate = _load_script("sdlc-gate.py")
    agents_md, _ = gate.base_agents(os.path.dirname(ctx_file), ctx)
    approvers = worker_accounts(c, gate.current_login()) + gate.parse_approver_jira(agents_md)
    todo, ignored = collect_fixes(comments, approvers, c.base, key)
    done = {f.get("id") for f in ctx.get("prFixes") or [] if f.get("doneAt")}   # 고쳤지만 답글을 아직 못 단 요청
    return {"key": key, "fixes": [f for f in todo if f["id"] not in done], "ignored": ignored}


def cmd_transitions(c: Client, a: list[str], opt: dict):
    key = _arg(a, 0, "KEY")
    data = c.request("GET", f"/rest/api/2/issue/{key}/transitions")
    return [{"id": t.get("id"), "name": t.get("name"), "to": _name(t.get("to"))} for t in data.get("transitions") or []]


def cmd_transition(c: Client, a: list[str], opt: dict):
    key, target = _arg(a, 0, "KEY"), _arg(a, 1, "id|name")
    tid = target
    if not target.isdigit():
        match = [t for t in cmd_transitions(c, [key], {}) if t["name"] == target or t["to"] == target]
        if not match:
            raise SystemExit(f"jira-cli: 전이 '{target}' 없음 — transitions {key}로 확인")
        tid = match[0]["id"]
    c.request("POST", f"/rest/api/2/issue/{key}/transitions", body={"transition": {"id": str(tid)}})
    after = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": "status"})
    return {"key": key, "status": _name((after.get("fields") or {}).get("status"))}


def cmd_whoami(c: Client, a: list[str], opt: dict):
    d = c.request("GET", "/rest/api/2/myself")
    return {"accountId": d.get("accountId"), "displayName": d.get("displayName"), "email": d.get("emailAddress")}


def cmd_assign(c: Client, a: list[str], opt: dict):
    key = _arg(a, 0, "KEY")
    who = a[1] if len(a) > 1 else "me"
    account = cmd_whoami(c, [], {})["accountId"] if who == "me" else who
    c.request("PUT", f"/rest/api/2/issue/{key}/assignee", body={"accountId": account})
    return {"key": key, "assignee": account}


def cmd_update(c: Client, a: list[str], opt: dict):
    key, fields = _arg(a, 0, "KEY"), json.loads(_arg(a, 1, "fields json"))
    if isinstance(fields.get("description"), str):
        fields["description"] = md_to_wiki(fields["description"])
    c.request("PUT", f"/rest/api/2/issue/{key}", body={"fields": fields})
    return {"key": key, "updated": sorted(fields)}


def cmd_create(c: Client, a: list[str], opt: dict):
    spec = json.loads(_read_text_arg(_arg(a, 0, "json")))
    project = spec.get("project") or c.default_project
    if not project:
        raise SystemExit("jira-cli: project 미지정 (JIRA_DEFAULT_PROJECT 또는 \"project\")")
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
        fields["assignee"] = {"accountId": cmd_whoami(c, [], {})["accountId"] if who == "me" else who}
    d = c.request("POST", "/rest/api/2/issue", body={"fields": fields})
    return {"key": d.get("key"), "id": d.get("id")}


def cmd_link(c: Client, a: list[str], opt: dict):
    ltype, outward, inward = _arg(a, 0, "TYPE"), _arg(a, 1, "OUTWARD-KEY"), _arg(a, 2, "INWARD-KEY")
    c.request("POST", "/rest/api/2/issueLink",
              body={"type": {"name": ltype}, "outwardIssue": {"key": outward}, "inwardIssue": {"key": inward}})
    return {"type": ltype, "outward": outward, "inward": inward}


def cmd_epic_link(c: Client, a: list[str], opt: dict):
    key, epic = _arg(a, 0, "KEY"), _arg(a, 1, "EPIC-KEY")
    c.request("PUT", f"/rest/api/2/issue/{key}", body={"fields": {"parent": {"key": epic}}})
    return {"key": key, "epic": epic}


def cmd_boards(c: Client, a: list[str], opt: dict):
    q = {"projectKeyOrId": a[0]} if a else ({"projectKeyOrId": c.default_project} if c.default_project else None)
    d = c.request("GET", "/rest/agile/1.0/board", query=q)
    return [{"id": b.get("id"), "name": b.get("name"), "type": b.get("type")} for b in d.get("values") or []]


def cmd_sprints(c: Client, a: list[str], opt: dict):
    board = _arg(a, 0, "BOARD-ID")
    state = a[1] if len(a) > 1 else "active"
    d = c.request("GET", f"/rest/agile/1.0/board/{board}/sprint", query={"state": state})
    return [{"id": s.get("id"), "name": s.get("name"), "state": s.get("state"),
             "startDate": s.get("startDate"), "endDate": s.get("endDate")} for s in d.get("values") or []]


def cmd_projects(c: Client, a: list[str], opt: dict):
    d = c.request("GET", "/rest/api/2/project/search", query={"maxResults": 50})
    return [{"key": p.get("key"), "name": p.get("name"), "type": p.get("projectTypeKey")} for p in d.get("values") or []]


def cmd_link_types(c: Client, a: list[str], opt: dict):
    d = c.request("GET", "/rest/api/2/issueLinkType")
    return [{"name": t.get("name"), "inward": t.get("inward"), "outward": t.get("outward")} for t in d.get("issueLinkTypes") or []]


def cmd_attach(c: Client, a: list[str], opt: dict):
    key = _arg(a, 0, "KEY")
    files = a[1:]
    if not files:
        raise SystemExit("jira-cli: 첨부할 파일 경로 필요")
    existing = []
    if opt.get("artifact"):
        me = c.request("GET", "/rest/api/2/myself").get("accountId")
        issue = c.request("GET", f"/rest/api/2/issue/{key}", query={"fields": "attachment"})
        existing = [x for x in (issue.get("fields") or {}).get("attachment") or []
                    if (x.get("author") or {}).get("accountId") == me]
    results = []
    for path in files:
        boundary = uuid.uuid4().hex
        with open(path, "rb") as f:
            content = f.read()
        name = os.path.basename(path)
        if opt.get("artifact"):
            if not name.startswith(f"{key}."):
                name = f"{key}.{name}"
            for old in [x for x in existing if x.get("filename") == name]:
                c.request("DELETE", f"/rest/api/2/attachment/{old['id']}")
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
        d = c.request("POST", f"/rest/api/2/issue/{key}/attachments", raw_body=body,
                      extra_headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                     "X-Atlassian-Token": "no-check"})
        results.append({"file": name, "id": (d[0].get("id") if isinstance(d, list) and d else None)})
    return results


def cmd_download(c: Client, a: list[str], opt: dict):
    out_dir = _arg(a, 0, "DIR")
    ids = a[1:]
    if not ids:
        raise SystemExit("jira-cli: 다운로드할 첨부 id 필요")
    os.makedirs(out_dir, exist_ok=True)
    results = []
    for aid in ids:
        meta = c.request("GET", f"/rest/api/2/attachment/{aid}")
        path = os.path.join(out_dir, os.path.basename(meta.get("filename") or aid))
        with open(path, "wb") as f:
            f.write(c.request("GET", meta["content"], binary=True))
        results.append({"id": aid, "path": path, "mimeType": meta.get("mimeType"), "size": meta.get("size")})
    return results


def cmd_config(c, a: list[str], opt: dict):
    sub = _arg(a, 0, "set|show")
    root = _git_main_root() or _git_toplevel() or os.getcwd()
    path = os.path.join(root, ".jira-context.json")
    try:
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
    except (OSError, ValueError):
        ctx = {}
    if sub == "show":
        j = ctx.get("jira") or {}
        tok = j.get("apiToken") or ""
        return {"path": path, "url": j.get("url"), "username": j.get("username"),
                "apiToken": (tok[:4] + "…" + tok[-4:]) if len(tok) > 8 else ("set" if tok else None),
                "project": j.get("project")}
    if sub == "set":
        url, user, token = _arg(a, 1, "url"), _arg(a, 2, "username"), _arg(a, 3, "token")
        project = a[4] if len(a) > 4 else (ctx.get("jira") or {}).get("project")
        _write_jira_block(path, {"url": url.rstrip("/"), "username": user, "apiToken": token, "project": project})
        added = _ensure_gitignored(root)
        return {"path": path, "url": url.rstrip("/"), "username": user, "project": project,
                "gitignored": True, "gitignoreUpdated": added}
    raise SystemExit("jira-cli: config <set|show>")


COMMANDS = {
    "get": cmd_get, "search": cmd_search, "comment": cmd_comment, "transitions": cmd_transitions,
    "transition": cmd_transition, "whoami": cmd_whoami, "assign": cmd_assign, "update": cmd_update,
    "create": cmd_create, "link": cmd_link, "epic-link": cmd_epic_link, "boards": cmd_boards,
    "sprints": cmd_sprints, "projects": cmd_projects, "link-types": cmd_link_types, "attach": cmd_attach,
    "download": cmd_download, "config": cmd_config, "answers": cmd_answers, "fixes": cmd_fixes,
}


# ---------------------------------------------------------------- cli plumbing

def _arg(a: list[str], i: int, name: str) -> str:
    if len(a) <= i:
        raise SystemExit(f"jira-cli: 인자 누락 — <{name}>")
    return a[i]


def _split(s: str | None) -> list[str]:
    return [x for x in (s or "").split(",") if x]


def parse_argv(argv: list[str]) -> tuple[str, list[str], dict]:
    if not argv:
        raise SystemExit(__doc__)
    cmd, positional, opt = argv[0], [], {}
    it = iter(argv[1:])
    for tok in it:
        if tok in ("--raw", "--artifact", "--all"):
            opt[tok[2:]] = True
        elif tok in ("--fields", "--limit", "--ctx"):
            opt[tok[2:]] = next(it, None)
        elif tok.startswith("--"):
            raise SystemExit(f"jira-cli: 알 수 없는 옵션 {tok}")
        else:
            positional.append(tok)
    return cmd, positional, opt


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        cmd, a, opt = parse_argv(argv)
        if cmd not in COMMANDS:
            raise SystemExit(f"jira-cli: 알 수 없는 서브커맨드 '{cmd}'\n{__doc__}")
        client = None if cmd == "config" else Client(load_credentials())
        result = COMMANDS[cmd](client, a, opt)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except JiraError as e:
        hint = _HINTS.get(e.code, "")
        detail = ""
        try:
            j = json.loads(e.body)
            detail = "; ".join((j.get("errorMessages") or []) + [f"{k}: {v}" for k, v in (j.get("errors") or {}).items()])
        except ValueError:
            detail = e.body[:200]
        print(f"jira-cli: {e.code} {e.reason} — {hint} {detail}".rstrip(), file=sys.stderr)
        return 1
    except SystemExit as e:
        if e.code and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
