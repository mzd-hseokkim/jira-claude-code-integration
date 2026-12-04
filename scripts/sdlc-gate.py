#!/usr/bin/env python3
"""sdlc-gate.py — 산출물 승인과 PR 상태를 GitHub·git의 사실로 판정한다 (v0.70.0+).

"승인됐는지"를 LLM이 판단하지 않게 하려는 스크립트다 (SD-COM-AUT-004, GAT-005).

Usage (작업 worktree에서 실행):
    python3 sdlc-gate.py check <KEY> <intent|spec|plan> [--level L1|L2|L3] [--risk|--no-risk]
    python3 sdlc-gate.py pr-state <KEY>         {state, number, url, base, head, mergeable, mergeCommit}
    python3 sdlc-gate.py prior-prs <KEY>        {reopened, prs:[{number, state, url, at}]} (재오픈 감지)
    python3 sdlc-gate.py scan-token < text      승인 토큰이 있으면 exit 1 (코멘트 작성 경로 차단용)
    python3 sdlc-gate.py lint [--key <KEY>] <파일>...
                                                산출물 커밋 전 확인. 코드 블록이 있으면 exit 1.
                                                --key: spec.md가 대상이면 버그 이슈의 "버그" 절·AC-01 [재현],
                                                intent 미결 질문마다 spec "결정 사항"의 결정 기록도 본다

승인 코멘트 형식 (PR 코멘트나 리뷰 본문의 한 줄):
    APPROVE <intent|spec|plan> <커밋 SHA 7자 이상>

check 판정 — 아래를 모두 만족하는 코멘트가 하나라도 있으면 통과:
    1. 작성자가 그 산출물의 승인자다
         intent             제품 책임자
         spec (L3)          제품 책임자
         plan               작업 담당자(PR 작성자) 또는 기술 책임자. 위험 신호가 있으면 기술 책임자만
       L2는 spec과 plan을 함께 승인하므로 `APPROVE plan`이 spec.md·plan.md 둘 다를 덮는다.
       승인자 목록은 프로젝트 AGENTS.md "## 승인자" 표의 @계정. 표가 없거나 비었으면
       PR 작성자 또는 CODEOWNERS 계정을 인정하고 warnings에 남긴다.
    2. SHA 커밋이 저장소에 있다.
    3. 그 SHA 시점의 대상 파일(work/<KEY>/<artifact>.md)과 HEAD의 대상 파일이 같다.
       승인은 산출물 내용에 대한 것이라, stacked 재정렬이나 base 충돌 해결 rebase로 SHA가 이력에서 빠져도
       내용이 같으면 승인은 유효하다. 내용이 바뀌었으면 재승인이 필요하다.

본인 승인 (v0.86.0): 유효한 승인 코멘트가 없어도, 승인자 목록에 지금 gh 계정(`gh api user`)이 있고
    worktree context `questions`에 답 없는 질문이 없고 대상 파일이 HEAD에 커밋돼 있으면 통과한다.
    출력에 `mode: "self"`가 붙는다. 승인자가 작업을 실행하는 본인이면 승인 코멘트는 형식일 뿐이라,
    사람의 판단은 질문의 답(approach Step 2.5)으로 받는다. 답 없는 질문이 있으면 exit 1과 `openQuestions`.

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

import json
import re
import subprocess
import sys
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


def _gh_json(args: list[str]) -> dict:
    try:
        p = _run(["gh", *args])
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
        p = _run(["gh", "api", "user", "-q", ".login"])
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
        logins = re.findall(r"@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)(?![/\w-])", cells[1])
        if logins:
            table[cells[0]] = [x.lower() for x in logins]
    return table


def parse_codeowners(root: Path) -> list[str]:
    for rel in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
        f = root / rel
        if f.is_file():
            text = re.sub(r"#.*", "", f.read_text(encoding="utf-8"))
            # @org/team은 개인 계정이 아니라 건너뛴다
            return sorted({x.lower() for x in re.findall(r"@([A-Za-z0-9-]+)(?![/\w-])", text)})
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
                     "number,url,state,isDraft,mergeable,author,headRefName,baseRefName,mergeCommit,comments,reviews"])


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


def decision_errors(spec_text: str, pr: dict) -> tuple[list[str], list[str]]:
    """spec "결정 사항"의 코멘트 URL이 이 PR에서 그 계정이 남긴 코멘트인지 본다 → (오류, 경고).

    이 PR 밖의 URL(다른 PR, Jira, 회의록)은 확인할 수 없어 경고로만 남긴다.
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
    if risk is None:
        risk = bool(ctx.get("riskSignals"))

    pr = fetch_pr(ctx.get("branch") or f"feature/{key}", ctx.get("supersededPrs"))
    if pr is None:
        raise GateError(f"feature/{key} 브랜치의 PR이 없다 (재오픈 전 PR {ctx.get('supersededPrs') or []}은 제외)")
    if (pr.get("state") or "").upper() != "OPEN":
        # 머지·닫힌 PR의 승인은 끝난 작업의 것이다. supersededPrs가 없는 재오픈(start를 거치지 않음)도 여기서 막힌다.
        raise GateError(f"열린 PR이 없다 — #{pr.get('number')}은 {(pr.get('state') or '').lower()} 상태다. "
                        f"재오픈된 이슈면 /jira-task start {key}로 재오픈 모드를 거친다")
    pr_author = ((pr.get("author") or {}).get("login") or "").lower()

    agents = root / "AGENTS.md"
    table = parse_approver_table(agents.read_text(encoding="utf-8")) if agents.is_file() else {}
    allowed, warnings = approvers_for(artifact, risk, table, pr_author, parse_codeowners(root))
    files = target_files(key, artifact, level)
    spec_file = next((f for f in files if f.endswith("spec.md")), None)
    if spec_file and (root / spec_file).is_file():
        errs, warns = decision_errors((root / spec_file).read_text(encoding="utf-8"), pr)
        warnings += warns
        if errs:
            return 1, {"ok": False, "artifact": artifact, "level": level, "pr": pr.get("url"),
                       "files": files, "decisionErrors": errs, "warnings": warnings,
                       "howto": "spec \"결정 사항\"의 결정자·코멘트 URL을 실제 답 코멘트로 고치고 다시 승인받는다"}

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


def pr_state(key: str) -> dict:
    ctx = load_context(_repo_root())
    pr = fetch_pr(ctx.get("branch") or f"feature/{key}", ctx.get("supersededPrs"))
    if pr is None:
        return {"state": "none"}
    st = (pr.get("state") or "").upper()
    state = {"MERGED": "merged", "CLOSED": "closed"}.get(st) or ("draft" if pr.get("isDraft") else "ready")
    return {"state": state, "number": pr.get("number"), "url": pr.get("url"),
            "base": pr.get("baseRefName"), "head": pr.get("headRefName"),
            # MERGEABLE | CONFLICTING | UNKNOWN — 열린 PR이 base와 충돌하는지 (loop sync가 격리 판단에 쓴다)
            "mergeable": pr.get("mergeable"),
            "mergeCommit": (pr.get("mergeCommit") or {}).get("oid")}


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
            risk = True if "--risk" in rest else False if "--no-risk" in rest else None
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
