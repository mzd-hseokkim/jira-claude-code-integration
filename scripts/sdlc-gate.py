#!/usr/bin/env python3
"""sdlc-gate.py — 산출물 승인과 PR 상태를 GitHub·git의 사실로 판정한다 (v0.70.0+).

"승인됐는지"를 LLM이 판단하지 않게 하려는 스크립트다 (SD-COM-AUT-004, GAT-005).

Usage (작업 worktree에서 실행):
    python3 sdlc-gate.py check <KEY> <intent|spec|plan> [--level L1|L2|L3] [--risk]
    python3 sdlc-gate.py pr-state <KEY>         {state, number, url, base, head, mergeable, mergeCommit, fixRequests, fixIgnored}
    python3 sdlc-gate.py prior-prs <KEY>        {reopened, prs:[{number, state, url, at}]} (재오픈 감지)
    python3 sdlc-gate.py scan-token < text      승인 토큰이 있으면 exit 1 (코멘트 작성 경로 차단용)
    python3 sdlc-gate.py lint [--key <KEY>] <파일>...
                                                산출물 커밋 전 확인. 코드 블록이 있으면 exit 1.
                                                --key: spec.md가 대상이면 버그 이슈의 "버그" 절·AC-01 [재현],
                                                intent 미결 질문마다 spec "결정 사항"의 결정 기록도 본다

수정 요청 형식 (PR 코멘트, 리뷰 본문, 코드 줄에 단 코멘트):
    FIX <고칠 것>          Jira 이슈 코멘트에 남긴 것도 같이 센다(jira-cli.py `fixes pull`). 빈 줄이나 다음 FIX 전까지가 한 건이다. 작업 담당자(지금 gh 계정·PR 작성자), 승인자 표, CODEOWNERS의 계정만 인정한다.
                           auto-run.py가 구현이 끝난 작업에서 읽어 수정 단계로 넘기고 답글을 단다

승인 코멘트 형식 (PR 코멘트나 리뷰 본문의 한 줄):
    APPROVE <intent|spec|plan> <커밋 SHA 7자 이상>

pr-state의 state: draft | ready | merged | merged_to_stack | closed | none
    merged           변경이 기본 브랜치에 들어갔다. mergeCommit은 기본 브랜치의 커밋이다
    merged_to_stack  앞 태스크 브랜치로 머지됐고 기본 브랜치에는 아직 없다. 완료로 보지 않는다

check 판정 — 아래를 모두 만족하는 코멘트가 하나라도 있으면 통과:
    1. 작성자가 그 산출물의 승인자다
         intent             제품 책임자
         spec (L3)          제품 책임자
         plan               작업 담당자(PR 작성자) 또는 기술 책임자. 위험 신호가 있으면 기술 책임자만
       L2는 spec과 plan을 함께 승인하므로 `APPROVE plan`이 spec.md·plan.md 둘 다를 덮는다.
       승인자 목록은 base 브랜치 AGENTS.md "## 승인자" 표의 @계정(v0.94.0 — 작업 브랜치에서 고친 표는 쓰지 않는다). 표가 없거나 비었으면
       PR 작성자 또는 CODEOWNERS 계정을 인정하고 warnings에 남긴다.
    2. SHA 커밋이 저장소에 있다.
    3. 그 SHA 시점의 대상 파일(work/<KEY>/<artifact>.md)과 HEAD의 대상 파일이 같다.
       승인은 산출물 내용에 대한 것이라, stacked 재정렬이나 base 충돌 해결 rebase로 SHA가 이력에서 빠져도
       내용이 같으면 승인은 유효하다. 내용이 바뀌었으면 재승인이 필요하다.

본인 승인 (v0.86.0): 유효한 승인 코멘트가 없어도, 승인자 목록에 지금 gh 계정(`gh api user`)이 있고
    worktree context `questions`에 답 없는 질문이 없고 대상 파일이 HEAD에 커밋돼 있으면 통과한다.
    출력에 `mode: "self"`가 붙는다. 승인자가 작업을 실행하는 본인이면 승인 코멘트는 형식일 뿐이라,
    사람의 판단은 질문의 답(approach Step 2.5)으로 받는다. 답 없는 질문이 있으면 exit 1과 `openQuestions`.

    무인 실행도 같다. 작업 담당자가 자기 계정으로 돌린다고 보기 때문이다. 에이전트 전용 계정으로 돌리면
    그 계정이 자기 계획을 승인하게 되므로, 계정을 나누려면 이 규칙부터 바꿔야 한다.

답의 출처 (v0.94.0): context `questions`의 답이 Jira에서 왔으면(source jira·delegated) 그 코멘트를 다시 읽어
    작성자와 고른 선택지를 대조한다. spec "결정 사항"의 Jira 코멘트 URL도 있는지와 작성자를 본다. 어긋나면 exit 1.

--risk는 위험 신호를 더할 때만 쓴다. context에 riskSignals가 있으면 항상 위험 신호가 있는 것으로 본다.
--level / --risk를 생략하면 worktree-local .jira-context.json의 level / riskSignals를 쓴다.

PR 선택 (check·pr-state): 브랜치의 PR 중 context `supersededPrs`(재오픈 전 PR 번호)를 빼고
열린 PR, 없으면 가장 최근 PR. 재오픈된 이슈가 머지된 옛 PR의 승인·머지 상태를 물려받지 않게 한다.

Output: JSON 한 줄.
Exit:   check — 0 통과 / 1 미통과 / 2 오류(gh·git 실패, 인자, PR 없음)
        pr-state·prior-prs — 0 / 2
        scan-token — 0 토큰 없음 / 1 토큰 있음
        lint — 0 통과 / 1 규칙 위반(findings) / 2 오류(파일 없음)
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ARTIFACTS = ("intent", "spec", "plan")

# 코멘트 작성 경로(jira-cli.py comment, hooks/scripts/guard-approval.js)도 같은 패턴으로 막는다.
# SHA가 붙어야 유효한 승인이라, 승인 요청 코멘트의 "APPROVE plan <SHA>" 안내는 걸리지 않는다.
APPROVAL_RE = re.compile(r"^[ \t>*_`]*APPROVE[ \t]+(intent|spec|plan)[ \t]+([0-9a-fA-F]{7,40})\b", re.I | re.M)

ROLE_PRODUCT = "제품 책임자"
ROLE_TECH = "기술 책임자"


class GateError(Exception):
    pass


def contains_approval_token(text: str) -> bool:
    return bool(APPROVAL_RE.search(text or ""))


def parse_approvals(text: str) -> list[tuple[str, str]]:
    """본문에서 (artifact, sha) 목록을 뽑는다."""
    return [(a.lower(), s.lower()) for a, s in APPROVAL_RE.findall(text or "")]


# ---------------------------------------------------------------- 외부 호출

def _run(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


TRANSIENT_RE = re.compile(r"HTTP 5\d\d|time(d )?-?out|connection (reset|refused|closed)|error connecting|no such host|could not resolve|\bEOF\b|TLS handshake", re.I)
RETRY_DELAYS = (1, 4)


def _gh(args: list[str]) -> subprocess.CompletedProcess:
    """gh 읽기 호출. 일시적인 오류면 간격을 두고 다시 시도한다."""
    for delay in (*RETRY_DELAYS, None):
        p = _run(["gh", *args])
        if p.returncode == 0 or delay is None or not TRANSIENT_RE.search(p.stderr or ""):
            return p
        time.sleep(delay)
    raise AssertionError


def _gh_json(args: list[str]) -> dict:
    try:
        p = _gh(args)
    except FileNotFoundError:
        raise GateError("gh CLI가 없다")
    if p.returncode != 0:
        raise GateError(f"gh {' '.join(args[:3])} 실패: {p.stderr.strip()}")
    return json.loads(p.stdout or "{}")


def _git(args: list[str]) -> subprocess.CompletedProcess:
    return _run(["git", *args])


def current_login() -> str:
    """지금 gh에 로그인한 계정. 알 수 없으면 빈 문자열."""
    try:
        p = _gh(["api", "user", "-q", ".login"])
    except FileNotFoundError:
        return ""
    return p.stdout.strip().lower() if p.returncode == 0 else ""


def _repo_root() -> Path:
    p = _git(["rev-parse", "--show-toplevel"])
    if p.returncode != 0:
        raise GateError("git 저장소 안에서 실행해야 한다")
    return Path(p.stdout.strip())


# ---------------------------------------------------------------- 입력 읽기

def load_context(root: Path) -> dict:
    f = root / ".jira-context.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def landing_branch(ctx: dict) -> str:
    """승인자를 읽고 머지를 판정하는 브랜치. jira-auto-loop의 하위작업은 baseBranch가 통합 브랜치라 기본 브랜치를 따로 적는다."""
    return ctx.get("landingBranch") or ctx.get("baseBranch") or "main"


def base_agents(root: Path | str, ctx: dict) -> tuple[str, list[str]]:
    """base 브랜치의 AGENTS.md → (본문, 경고). 작업 브랜치에서 고친 승인자 표로 승인하지 못하게 한다."""
    base = landing_branch(ctx)
    for ref in (f"origin/{base}", base):
        if _run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], str(root)).returncode != 0:
            continue
        p = _run(["git", "show", f"{ref}:AGENTS.md"], str(root))
        return (p.stdout if p.returncode == 0 else ""), []
    f = Path(root) / "AGENTS.md"
    return (f.read_text(encoding="utf-8") if f.is_file() else ""), [f"base 브랜치 {base}를 찾지 못해 작업 브랜치의 AGENTS.md로 승인자를 정했다"]


def parse_approver_table(agents_md: str) -> dict[str, list[str]]:
    """AGENTS.md "## 승인자" 표 → {역할: [login...]}. 표가 없으면 {}."""
    m = re.search(r"^##[ \t]+승인자[ \t]*$(.*?)(?=^#{1,2}[ \t]|\Z)", agents_md, re.M | re.S)
    if not m:
        return {}
    table: dict[str, list[str]] = {}
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|") or set(cells[0]) <= set("-: "):
            continue
        logins = re.findall(r"@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)(?![/\w-])", JIRA_ID_RE.sub("", cells[1]))
        if logins:
            table[cells[0]] = [x.lower() for x in logins]
    return table


# 승인자 표 칸의 Jira 계정 병기: `@gh-login (jira: <accountId 또는 email>)` (v0.92.0)
JIRA_ID_RE = re.compile(r"\(\s*jira:\s*([^\s)]+)\s*\)", re.I)
_LOGIN_JIRA_RE = re.compile(r"@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)\s*\(\s*jira:\s*([^\s)]+)\s*\)", re.I)


def parse_approver_jira(agents_md: str) -> list[dict]:
    """승인자 표에서 Jira 계정을 병기한 사람 → [{role, login, jira}]. Jira 코멘트로 받은 답의 작성자 확인용."""
    m = re.search(r"^##[ \t]+승인자[ \t]*$(.*?)(?=^#{1,2}[ \t]|\Z)", agents_md, re.M | re.S)
    out = []
    for line in (m.group(1).splitlines() if m else []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|"):
            continue
        for login, jira in _LOGIN_JIRA_RE.findall(cells[1]):
            out.append({"role": cells[0], "login": login.lower(), "jira": jira.lower()})
    return out


CODEOWNERS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


def _owner_logins(text: str) -> list[str]:
    # @org/team은 개인 계정이 아니라 건너뛴다
    return sorted({x.lower() for x in re.findall(r"@([A-Za-z0-9-]+)(?![/\w-])", re.sub(r"#.*", "", text))})


def parse_codeowners(root: Path) -> list[str]:
    for rel in CODEOWNERS:
        f = root / rel
        if f.is_file():
            return _owner_logins(f.read_text(encoding="utf-8"))
    return []


def base_codeowners(root: Path | str, ctx: dict) -> list[str]:
    """base 브랜치의 CODEOWNERS 계정. 작업 브랜치에서 고친 목록은 쓰지 않는다."""
    base = landing_branch(ctx)
    for ref in (f"origin/{base}", base):
        for rel in CODEOWNERS:
            p = _run(["git", "show", f"{ref}:{rel}"], str(root))
            if p.returncode == 0:
                return _owner_logins(p.stdout)
    return []


def list_prs(branch: str) -> list[dict]:
    """브랜치를 head로 한 PR 전부(열림·머지·닫힘)."""
    out = _gh_json(["pr", "list", "--head", branch, "--state", "all", "--limit", "50",
                    "--json", "number,url,state,createdAt,mergedAt,closedAt"])
    return out if isinstance(out, list) else []


def select_pr(prs: list[dict], superseded: list[int] | None = None) -> dict | None:
    """superseded(재오픈 전 PR 번호)를 빼고 열린 PR, 없으면 가장 최근 PR.

    재오픈된 이슈는 같은 브랜치 이름의 머지된 옛 PR이 남아 있다. 그 PR의 승인·머지 상태를
    새 작업의 것으로 읽지 않게 start가 번호를 context `supersededPrs`에 기록한다.
    """
    skip = {int(n) for n in (superseded or [])}
    cands = [p for p in prs if int(p.get("number") or 0) not in skip]
    if not cands:
        return None
    open_ = [p for p in cands if (p.get("state") or "").upper() == "OPEN"]
    return max(open_ or cands, key=lambda p: (p.get("createdAt") or "", int(p.get("number") or 0)))


def fetch_pr(branch: str, superseded: list[int] | None = None) -> dict | None:
    chosen = select_pr(list_prs(branch), superseded)
    if chosen is None:
        return None
    return _gh_json(["pr", "view", str(chosen["number"]), "--json",
                     "number,url,state,isDraft,mergeable,author,headRefName,baseRefName,mergeCommit,mergedAt,comments,reviews"])


# ---------------------------------------------------------------- Jira 코멘트 (답의 출처 확인)

JIRA_COMMENT_RE = re.compile(r"^(https?://[^/\s]+(?:/[^?\s]*)?)/browse/([A-Z][A-Z0-9_]*-\d+)\?(?:[^#\s]*&)?focusedCommentId=(\d+)")


def _jira_cli():
    spec = importlib.util.spec_from_file_location("jira_cli", Path(__file__).resolve().parent / "jira-cli.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def jira_comment(url: str) -> dict | None:
    """Jira 코멘트 URL → 코멘트. 없으면 None. 이 프로젝트의 Jira가 아니거나 읽지 못하면 GateError."""
    m = JIRA_COMMENT_RE.match(url)
    if not m:
        raise GateError(f"Jira 코멘트 URL이 아니다: {url}")
    cli = _jira_cli()
    try:
        client = cli.Client(cli.load_credentials())
        if client.base != m.group(1):
            raise GateError(f"{url}은 설정된 Jira({client.base})의 주소가 아니다")
        return client.request("GET", f"/rest/api/2/issue/{m.group(2)}/comment/{m.group(3)}")
    except cli.JiraError as e:
        if e.code == 404:
            return None
        raise GateError(f"Jira 코멘트를 읽지 못했다: {url} ({e})")
    except SystemExit as e:
        raise GateError(f"Jira 코멘트를 읽지 못했다: {url} ({e})")


def worker_accounts() -> list[dict]:
    """작업 담당자의 Jira 계정 → [{role, login, jira}]. 설정된 Jira 토큰의 주인이 지금 gh 계정과 같은 사람이라고 본다."""
    cli = _jira_cli()
    try:
        return cli.worker_accounts(cli.Client(cli.load_credentials()), current_login())
    except (cli.JiraError, SystemExit) as e:
        raise GateError(f"Jira 계정을 확인하지 못했다 ({e})")


def jira_login(comment: dict, agents_md: str) -> str | None:
    """코멘트 작성자의 gh login. 승인자 표에서 찾고, 없으면 작업 담당자 본인인지 본다."""
    author = comment.get("author") or {}
    ids = {str(author.get(k) or "").lower() for k in ("accountId", "emailAddress")} - {""}
    found = next((x["login"] for x in parse_approver_jira(agents_md) if x["jira"] in ids), None)
    return found or next((x["login"] for x in worker_accounts() if x["jira"] in ids), None)


def answer_errors(ctx: dict, agents_md: str) -> list[str]:
    """context에 Jira 답으로 적힌 것이 실제 코멘트와 같은지 본다. context는 에이전트도 쓸 수 있는 파일이다."""
    errors = []
    for q in ctx.get("questions") or []:
        a = q.get("answer") or {}
        if a.get("source") not in ("jira", "delegated"):
            continue
        qid, url = q.get("id"), str(a.get("url") or "")
        comment = jira_comment(url) if JIRA_COMMENT_RE.match(url) else None
        if comment is None:
            errors.append(f"{qid}의 답 코멘트가 Jira에 없다: {url or '(URL 없음)'}")
            continue
        login = jira_login(comment, agents_md)
        if login is None or login != a.get("by"):
            errors.append(f"{qid}의 답 {url}의 작성자가 @{a.get('by')}이 아니다")
            continue
        answers, delegated, _ = _jira_cli().parse_answers(comment.get("body") or "")
        labels = [o.get("label") for o in q.get("options") or []]
        if a["source"] == "delegated":
            same = delegated and labels[:1] == [a.get("choice")] and q.get("class") == "defaultable"
        else:
            same = any(i == qid and 1 <= n <= len(labels) and labels[n - 1] == a.get("choice") for i, n, _ in answers)
        if not same:
            errors.append(f"{qid}의 답 '{a.get('choice')}'이 {url}의 내용과 다르다")
    return errors


# ---------------------------------------------------------------- 판정

def approvers_for(artifact: str, risk: bool, table: dict[str, list[str]],
                  pr_author: str, codeowners: list[str]) -> tuple[set[str], list[str]]:
    warnings: list[str] = []
    product = set(table.get(ROLE_PRODUCT, []))
    tech = set(table.get(ROLE_TECH, []))
    if not table:
        warnings.append("AGENTS.md 승인자 표가 없어 PR 작성자·CODEOWNERS 계정의 승인을 인정했다")
        return {pr_author, *codeowners} - {""}, warnings
    if artifact == "plan":
        allowed = tech if risk else {pr_author} | tech
        if risk and not tech:
            warnings.append("위험 신호가 있지만 AGENTS.md에 기술 책임자 계정이 없다")
    else:  # intent, L3 spec
        allowed = product
        if not product:
            warnings.append("AGENTS.md에 제품 책임자 계정이 없다")
    return allowed - {""}, warnings


def answerers(ctx: dict, agents_md: str):
    """질문 → 답할 수 있는 login 집합. 그 산출물의 승인자이고, 제품 질문(intent·spec)은 등급과 관계없이 제품 책임자도 답한다."""
    table, risk, level = parse_approver_table(agents_md), bool(ctx.get("riskSignals")), ctx.get("level")
    worker: list[str] = []   # 승인자 표가 없으면 작업 담당자가 모든 질문에 답한다 (승인 규칙과 같다)

    def allowed(q: dict) -> set[str]:
        product = q.get("artifact") in ("intent", "spec")
        artifact = q["artifact"] if product and level == "L3" else "plan"
        if (not table or (artifact == "plan" and not risk)) and not worker:
            worker.append(current_login())   # 작업 담당자 = 작업을 실행하는 계정 (PR이 아직 없을 수 있다)
        got, _ = approvers_for(artifact, risk, table, worker[0] if worker else "", [])
        return got | (set(table.get(ROLE_PRODUCT, [])) if product else set())
    return allowed


def target_files(key: str, artifact: str, level: str) -> list[str]:
    if artifact == "plan" and level == "L2":
        return [f"work/{key}/spec.md", f"work/{key}/plan.md"]
    return [f"work/{key}/{artifact}.md"]


def check_sha(sha: str, files: list[str]) -> str | None:
    """통과면 None, 아니면 사유."""
    p = _git(["rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"])
    if p.returncode != 0:
        return f"SHA {sha}를 찾을 수 없다"
    full = p.stdout.strip()
    for f in files:
        if _git(["cat-file", "-e", f"{full}:{f}"]).returncode != 0:
            return f"SHA {sha} 시점에 {f}가 없다"
    changed = _git(["diff", "--name-only", full, "HEAD", "--", *files]).stdout.split()
    if changed:
        return f"승인 이후 바뀐 파일: {', '.join(changed)} — 다시 승인받아야 한다"
    return None


def _entries(pr: dict) -> list[dict]:
    out = []
    for c in (pr.get("comments") or []) + (pr.get("reviews") or []):
        out.append({
            "author": ((c.get("author") or {}).get("login") or "").lower(),
            "body": c.get("body") or "",
            "at": c.get("createdAt") or c.get("submittedAt") or "",
            "url": c.get("url") or "",
        })
    return sorted(out, key=lambda e: e["at"], reverse=True)


FIX_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?\**FIX\**(?:[ \t]*:|[ \t])[ \t]*(\S.*)$")
FIX_DONE = "<!-- jira-task:fix-done -->"


def parse_fixes(body: str) -> list[str]:
    """본문의 `FIX <고칠 것>` 목록. 이어진 줄은 같은 요청이다. 인용과 코드 블록 안은 읽지 않는다."""
    out: list[str] = []
    fenced = more = False
    for line in (body or "").splitlines():
        if _FENCE.match(line):
            fenced, more = not fenced, False
            continue
        m = None if fenced else FIX_RE.match(line)
        if m:
            out.append(m.group(1).strip())
            more = True
        elif more and line.strip() and not fenced and not line.lstrip().startswith(">"):
            out[-1] += " " + line.strip()
        else:
            more = False
    return out


def _pr_api(number: int, what: str) -> list[dict]:
    """PR의 코드 줄 코멘트(comments)나 리뷰(reviews). `gh pr view`는 리뷰의 URL을 주지 않아 API로 읽는다."""
    p = _gh(["api", "--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/{what}?per_page=100", "--jq",
             ".[] | {id, body, path, line: (.line // .original_line), url: .html_url, author: .user.login, replyTo: .in_reply_to_id}"])
    if p.returncode != 0:
        raise GateError(f"PR {what}를 읽지 못했다: {p.stderr.strip()}")
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]


def fix_requests(root: Path | str, ctx: dict, pr: dict) -> tuple[list[dict], list[dict]]:
    """열린 PR의 수정 요청 → (아직 끝나지 않은 요청, 인정하지 않은 요청). 코멘트 하나가 한 항목이다."""
    found = [{"id": f"r{c['id']}", "url": c["url"], "author": (c["author"] or "").lower(), "body": c["body"], "thread": c["replyTo"] or c["id"],
              "where": f"{c['path']}:{c['line']}" if c["line"] else c["path"]} for c in _pr_api(pr["number"], "comments")]
    found += [{"id": f"v{c['id']}", "url": c["url"], "author": (c["author"] or "").lower(), "body": c["body"], "thread": None,
               "where": None} for c in _pr_api(pr["number"], "reviews")]
    for e in _entries(pr):
        m = re.search(r"#issuecomment-(\d+)$", e["url"])
        if m:
            found.append({"id": f"c{m.group(1)}", "where": None, "thread": None, **e})
    # 처리한 요청은 context와, context를 잃었을 때를 위해 답글에도 남는다
    done = {f["id"] for f in ctx.get("prFixes") or [] if f.get("doneAt")}
    for c in found:
        if FIX_DONE in (c["body"] or ""):
            done |= set(re.findall(r"#discussion_(r\d+)", c["body"]))
            done |= {("c" if k == "issuecomment" else "v") + n for k, n in re.findall(r"#(issuecomment|pullrequestreview)-(\d+)", c["body"])}
    agents_md = base_agents(root, ctx)[0]
    allowed = {current_login(), ((pr.get("author") or {}).get("login") or "").lower(), *base_codeowners(root, ctx),
               *(x for v in parse_approver_table(agents_md).values() for x in v)} - {""}
    todo, ignored = [], []
    for c in found:
        texts = [] if c["id"] in done or FIX_DONE in (c["body"] or "") else parse_fixes(c["body"])
        if not texts:
            continue
        if c["author"] not in allowed:
            ignored.append({"author": c["author"], "url": c["url"]})
            continue
        todo.append({"id": c["id"], "url": c["url"], "thread": c["thread"],
                     "items": [f"{c['where']} — {t}" if c["where"] else t for t in texts]})
    return todo, ignored


def reply_fix(pr_number: int, fix: dict, text: str) -> None:
    """요청한 코멘트에 답한다. 코드 줄 코멘트면 그 대화에, 아니면 PR 코멘트로."""
    body = f"{text}\n\n요청: {fix['url']}\n{FIX_DONE}"
    path = f"pulls/{pr_number}/comments/{fix['thread']}/replies" if fix.get("thread") else f"issues/{pr_number}/comments"
    p = _run(["gh", "api", "-X", "POST", f"repos/{{owner}}/{{repo}}/{path}", "-f", f"body={body}"])
    if p.returncode != 0:
        raise GateError(f"답글을 달지 못했다: {p.stderr.strip()}")


def decision_errors(spec_text: str, pr: dict, agents_md: str = "") -> tuple[list[str], list[str]]:
    """spec "결정 사항"의 코멘트 URL이 이 PR에서 그 계정이 남긴 코멘트인지 본다 → (오류, 경고).

    Jira 코멘트면 Jira에서 읽어 작성자를 대조한다. 그 밖의 URL(다른 PR, 회의록)은 확인할 수 없어 경고로만 남긴다.
    """
    errors, warns = [], []
    by_id = {}
    for e in _entries(pr):
        m = re.search(r"#issuecomment-(\d+)$", e["url"] or "")
        if m:
            by_id[m.group(1)] = e["author"]
    number = str(pr.get("number") or "")
    for _, item in _items(_section(spec_text, "결정 사항") or []):
        d = DECISION_RE.search(item)
        if not d:
            continue
        login, url = d.group(1).lower(), d.group(2)
        if JIRA_COMMENT_RE.match(url):
            comment = jira_comment(url)
            author = jira_login(comment, agents_md) if comment else None
            if comment is None:
                errors.append(f"결정 기록 {url}이 Jira에 없다")
            elif author is None:
                errors.append(f"결정 기록 {url}의 작성자가 작업 담당자도, AGENTS.md 승인자 표에 Jira 계정이 적힌 사람도 아니다")
            elif author != login:
                errors.append(f"결정 기록 {url}의 작성자는 @{author}인데 @{login}으로 적혀 있다")
            continue
        m = re.search(r"/pull/(\d+)#issuecomment-(\d+)$", url)
        if not m or m.group(1) != number:
            warns.append(f"결정 기록 {url}은 이 PR의 코멘트가 아니라 작성자를 확인하지 못했다")
        elif m.group(2) not in by_id:
            errors.append(f"결정 기록 {url}이 PR #{number}에 없다")
        elif by_id[m.group(2)] != login:
            errors.append(f"결정 기록 {url}의 작성자는 @{by_id[m.group(2)]}인데 @{login}으로 적혀 있다")
    return errors, warns


def check(key: str, artifact: str, level: str | None, risk: bool | None) -> tuple[int, dict]:
    if artifact not in ARTIFACTS:
        raise GateError(f"artifact는 {'|'.join(ARTIFACTS)} 중 하나")
    root = _repo_root()
    ctx = load_context(root)
    level = (level or ctx.get("level") or "").upper()
    if level not in ("L2", "L3"):
        raise GateError(f"승인 게이트는 L2·L3만 있다 (level={level or '없음'})")
    if artifact != "plan" and level == "L2":
        raise GateError("L2는 spec·plan을 함께 승인한다 — check <KEY> plan을 쓴다")
    risk = bool(risk or ctx.get("riskSignals"))

    pr = fetch_pr(ctx.get("branch") or f"feature/{key}", ctx.get("supersededPrs"))
    if pr is None:
        raise GateError(f"feature/{key} 브랜치의 PR이 없다 (재오픈 전 PR {ctx.get('supersededPrs') or []}은 제외)")
    if (pr.get("state") or "").upper() != "OPEN":
        # 머지·닫힌 PR의 승인은 끝난 작업의 것이다. supersededPrs가 없는 재오픈(start를 거치지 않음)도 여기서 막힌다.
        raise GateError(f"열린 PR이 없다 — #{pr.get('number')}은 {(pr.get('state') or '').lower()} 상태다. "
                        f"재오픈된 이슈면 /jira-task start {key}로 재오픈 모드를 거친다")
    pr_author = ((pr.get("author") or {}).get("login") or "").lower()

    agents_md, warnings = base_agents(root, ctx)
    table = parse_approver_table(agents_md)
    allowed, warns = approvers_for(artifact, risk, table, pr_author,
                                   base_codeowners(root, ctx) if ctx.get("landingBranch") else parse_codeowners(root))
    warnings += warns
    files = target_files(key, artifact, level)
    spec_file = next((f for f in files if f.endswith("spec.md")), None)
    errs = answer_errors(ctx, agents_md)
    if spec_file and (root / spec_file).is_file():
        more, warns = decision_errors((root / spec_file).read_text(encoding="utf-8"), pr, agents_md)
        errs += more
        warnings += warns
    if errs:
        return 1, {"ok": False, "artifact": artifact, "level": level, "pr": pr.get("url"),
                   "files": files, "decisionErrors": errs, "warnings": warnings,
                   "howto": "질문의 답과 spec \"결정 사항\"을 실제 답 코멘트와 맞추고 다시 승인받는다. 답이 없으면 다시 묻는다"}

    rejected = []
    for e in _entries(pr):
        for a, sha in parse_approvals(e["body"]):
            if a != artifact:
                continue
            if e["author"] not in allowed:
                rejected.append({"by": e["author"], "sha": sha, "reason": "승인자 목록에 없는 계정"})
                continue
            reason = check_sha(sha, files)
            if reason:
                rejected.append({"by": e["author"], "sha": sha, "reason": reason})
                continue
            return 0, {"ok": True, "artifact": artifact, "level": level, "approver": e["author"],
                       "sha": sha, "at": e["at"], "url": e["url"] or pr.get("url"),
                       "files": files, "warnings": warnings}
    me = current_login()
    if me and me in allowed:
        open_q = [q.get("id") for q in ctx.get("questions") or [] if not q.get("answer")]
        uncommitted = [f for f in files if _git(["cat-file", "-e", f"HEAD:{f}"]).returncode != 0]
        if open_q or uncommitted:
            return 1, {"ok": False, "artifact": artifact, "level": level, "pr": pr.get("url"),
                       "allowed": sorted(allowed), "files": files, "rejected": rejected,
                       "openQuestions": open_q, "uncommitted": uncommitted, "warnings": warnings,
                       "howto": "답 없는 질문에 답하고 산출물을 커밋한다 (/jira-task approach)"}
        sha = _git(["log", "-1", "--format=%h", "--", *files]).stdout.strip()
        return 0, {"ok": True, "mode": "self", "artifact": artifact, "level": level, "approver": me,
                   "sha": sha, "at": None, "url": pr.get("url"), "files": files, "warnings": warnings}
    return 1, {"ok": False, "artifact": artifact, "level": level, "pr": pr.get("url"),
               "allowed": sorted(allowed), "files": files, "rejected": rejected,
               "warnings": warnings, "howto": f"PR에 'APPROVE {artifact} <커밋 SHA>' 코멘트"}


def jira_fix_count(root: Path, key: str) -> int:
    """Jira 코멘트에 남은 수정 요청 수 (형식·인정 범위는 jira-cli.py `fixes pull`). 읽지 못하면 0 — 실행할 때 auto-run.py가 다시 읽고 실패를 알린다."""
    cli = _jira_cli()
    try:
        out = cli.cmd_fixes(cli.Client(cli.load_credentials()), ["pull", key], {"ctx": str(root / ".jira-context.json")})
    except (SystemExit, Exception):
        return 0
    return sum(len(f["items"]) for f in out["fixes"])


def landing_pr(pr: dict, base: str | None) -> dict | None:
    """머지된 PR의 변경을 기본 브랜치로 옮긴 PR. 아직 앞 태스크 브랜치에만 있으면 None.

    앞 태스크 브랜치(feature/*)로 머지된 PR은, 그 뒤에 앞 태스크의 PR이 머지돼야 기본 브랜치에 들어간다.
    """
    seen = set()
    while True:
        target = pr.get("baseRefName") or ""
        if not target.startswith("feature/") or target == base:
            return pr
        if target in seen:
            return None
        seen.add(target)
        parent = fetch_pr(target)
        if (parent is None or (parent.get("state") or "").upper() != "MERGED"
                or (parent.get("mergedAt") or "") < (pr.get("mergedAt") or "")):
            return None
        pr = parent


def pr_state(key: str) -> dict:
    root = _repo_root()
    ctx = load_context(root)
    pr = fetch_pr(ctx.get("branch") or f"feature/{key}", ctx.get("supersededPrs"))
    if pr is None:
        return {"state": "none"}
    st = (pr.get("state") or "").upper()
    state = {"MERGED": "merged", "CLOSED": "closed"}.get(st) or ("draft" if pr.get("isDraft") else "ready")
    landed = landing_pr(pr, ctx.get("landingBranch") or ctx.get("baseBranch")) if state == "merged" else None
    if state == "merged" and landed is None:
        state = "merged_to_stack"
    # 구현 전의 요청은 구현이 끝난 뒤에 읽는다
    todo, ignored = fix_requests(root, ctx, pr) if st == "OPEN" and "impl" in (ctx.get("completedSteps") or []) else ([], [])
    return {"state": state, "number": pr.get("number"), "url": pr.get("url"),
            "fixRequests": sum(len(f["items"]) for f in todo) + (jira_fix_count(root, key) if st == "OPEN" and "impl" in (ctx.get("completedSteps") or []) else 0),
            "fixIgnored": ignored,
            "base": pr.get("baseRefName"), "head": pr.get("headRefName"),
            # MERGEABLE | CONFLICTING | UNKNOWN — 열린 PR이 base와 충돌하는지 (loop sync가 격리 판단에 쓴다)
            "mergeable": pr.get("mergeable"),
            "mergeCommit": ((landed or pr).get("mergeCommit") or {}).get("oid")}


def prior_prs(key: str) -> dict:
    """재오픈 감지용: 이 이슈 브랜치의 머지·닫힌 PR. 열린 PR이 있으면 재오픈으로 보지 않는다."""
    ctx = load_context(_repo_root())
    prs = list_prs(ctx.get("branch") or f"feature/{key}")
    if any((p.get("state") or "").upper() == "OPEN" for p in prs):
        return {"reopened": False, "prs": []}
    done = sorted((p for p in prs if (p.get("state") or "").upper() in ("MERGED", "CLOSED")),
                  key=lambda p: int(p.get("number") or 0))
    return {"reopened": bool(done),
            "prs": [{"number": p.get("number"), "state": (p.get("state") or "").lower(), "url": p.get("url"),
                     "at": p.get("mergedAt") or p.get("closedAt")} for p in done]}


# 목록·인용 안에 들여 쓴 펜스도 잡는다. 인라인 `백틱`은 대상이 아니다.
_FENCE = re.compile(r"^\s*(?:(?:[-*+]|\d+\.|>)\s+)*(`{3,}|~{3,})")


BUG_TYPES = {"bug", "버그"}
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*\S)?\s*$")
_AC_LINE = re.compile(r"^\s*(?:[-*+]\s+|\|\s*)?\**(AC-\d+)")
DECISION_RE = re.compile(r"결정:\s*@([A-Za-z0-9-]+)\s*\(\s*(https?://[^\s,()]+)\s*,\s*\d{4}-\d{2}-\d{2}\s*\)")
_NONE_RE = re.compile(r"^(?:-|(?:해당\s*)?없음(?:\s*[.:,—–(-].*)?)$")


def _section(text: str, title: str) -> list[tuple[int, str]] | None:
    """`## <title>` 절의 (줄 번호, 줄) 목록. 절이 없으면 None. HTML 주석 줄은 뺀다."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(rf"^##[ \t]+{re.escape(title)}[ \t]*$", line):
            out = []
            for j in range(i + 1, len(lines)):
                if re.match(r"^#{1,2}[ \t]", lines[j]):
                    break
                if not lines[j].strip().startswith("<!--"):
                    out.append((j + 1, lines[j]))
            return out
    return None


def _items(section: list[tuple[int, str]]) -> list[tuple[int, str]]:
    out = []
    for n, line in section:
        mm = _BULLET.match(line)
        text = (mm.group(1) or "").strip() if mm else ""
        if mm and text and not _NONE_RE.match(text):
            out.append((n, text))
    return out


def _heading_line(text: str, title: str) -> int:
    for n, line in enumerate(text.splitlines(), 1):
        if re.match(rf"^##[ \t]+{re.escape(title)}[ \t]*$", line):
            return n
    return 1


def lint_spec(spec_path: str, text: str, issuetype: str | None, intent_text: str | None) -> list[dict]:
    """버그 이슈의 재현 수용 조건, intent 미결 질문의 결정 기록을 본다."""
    findings = []
    if (issuetype or "").strip().lower() in BUG_TYPES:
        bug = _section(text, "버그")
        filled = [x for x in _items(bug or [])
                  if x[1].startswith("현재 동작") and not re.search(r":\s*(재현 방법과 실제 결과)?$", x[1])]
        if not filled:
            findings.append({"file": spec_path, "line": _heading_line(text, "버그") if bug is not None else 1,
                             "rule": "bug-section",
                             "message": "버그 이슈다. \"## 버그\" 절의 \"현재 동작:\"에 이슈의 재현 절차와 실제 결과를 옮긴다"})
        ac = _section(text, "수용 조건") or []
        first = next(((n, line) for n, line in ac if _AC_LINE.match(line)), None)
        if first is None or "[재현]" not in first[1]:
            findings.append({"file": spec_path, "line": first[0] if first else _heading_line(text, "수용 조건"),
                             "rule": "repro-ac",
                             "message": "버그 이슈의 첫 수용 조건은 \"AC-01 [재현]: 이슈 재현 절차를 기본 설정 그대로 밟으면 <기대 동작>\"이다. 재현 절차에 없는 설정·사전 조건을 붙이지 않는다"})
    if intent_text is not None:
        questions = _items(_section(intent_text, "미결 질문") or [])
        if questions:
            decisions = _items(_section(text, "결정 사항") or [])
            bad = [(n, x) for n, x in decisions if not DECISION_RE.search(x)]
            for n, _ in bad:
                findings.append({"file": spec_path, "line": n, "rule": "decision-format",
                                 "message": "결정 사항 형식: \"- <내용>. 결정: @<login>(<코멘트 URL>, YYYY-MM-DD)\" — 승인자가 답한 코멘트를 링크한다"})
            if len(decisions) - len(bad) < len(questions):
                findings.append({"file": spec_path, "line": _heading_line(text, "결정 사항"), "rule": "open-questions",
                                 "message": f"intent 미결 질문 {len(questions)}건 중 결정 기록이 {len(decisions) - len(bad)}건이다. "
                                            "에이전트가 정하지 않는다 — 승인 요청 대신 질문(approach Step 2.5)으로 묻고 답을 기록한다"})
    return findings


def lint(paths: list[str], key: str | None = None) -> tuple[int, dict]:
    """산출물(intent·spec·plan)을 커밋 전에 본다.

    - 코드 블록 — 코드는 산출물이 아니라 저장소에 둔다.
    - key를 주고 spec.md가 대상이면: 버그 이슈(cachedIssue.issuetype)의 "버그" 절과 [재현] 수용 조건,
      intent 미결 질문마다 spec "결정 사항"의 결정 기록.
    """
    findings = []
    texts = {}
    for path in paths:
        f = Path(path)
        if not f.is_file():
            raise GateError(f"파일이 없다: {path}")
        texts[path] = f.read_text(encoding="utf-8")
        opened = False
        for n, line in enumerate(texts[path].splitlines(), 1):
            if _FENCE.match(line):
                if not opened:
                    findings.append({"file": path, "line": n})
                opened = not opened
    code_blocks = bool(findings)
    warnings = []
    if key:
        root = _repo_root()
        issuetype = ((load_context(root).get("cachedIssue") or {}).get("issuetype"))
        for path, text in texts.items():
            if Path(path).name == "spec.md" and issuetype is None:
                findings.append({"file": path, "line": 1, "rule": "no-issue-cache",
                                 "message": "context에 cachedIssue.issuetype이 없어 버그 규칙을 판정할 수 없다. "
                                            "approach Step 1(Cache-First Fetch)로 이슈를 캐시한 뒤 다시 실행한다"})
            if Path(path).name == "spec.md":
                intent = Path(path).with_name("intent.md")
                findings += lint_spec(path, text, issuetype, intent.read_text(encoding="utf-8") if intent.is_file() else None)
    if not findings:
        return 0, ({"ok": True, "warnings": warnings} if warnings else {"ok": True})
    out = {"ok": False, "findings": findings}
    if code_blocks:
        out["howto"] = "코드 블록을 지우고 파일·함수 이름과 결론만 문장으로 적는다 (인라인 `백틱`은 된다)"
    if warnings:
        out["warnings"] = warnings
    return 1, out


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "scan-token":
            return 1 if contains_approval_token(sys.stdin.read()) else 0
        if cmd == "pr-state" and len(rest) == 1:
            print(json.dumps(pr_state(rest[0]), ensure_ascii=False))
            return 0
        if cmd == "prior-prs" and len(rest) == 1:
            print(json.dumps(prior_prs(rest[0]), ensure_ascii=False))
            return 0
        if cmd == "lint" and rest:
            key = rest[rest.index("--key") + 1] if "--key" in rest and rest.index("--key") + 1 < len(rest) else None
            files = [x for i, x in enumerate(rest) if x != "--key" and not (i and rest[i - 1] == "--key")]
            code, out = lint(files, key)
            print(json.dumps(out, ensure_ascii=False))
            return code
        if cmd == "check" and len(rest) >= 2:
            level = rest[rest.index("--level") + 1] if "--level" in rest else None
            risk = True if "--risk" in rest else None
            code, out = check(rest[0], rest[1].lower(), level, risk)
            print(json.dumps(out, ensure_ascii=False))
            return code
    except GateError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.exit(main(sys.argv[1:]))
