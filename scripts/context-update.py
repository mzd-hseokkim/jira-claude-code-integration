#!/usr/bin/env python3
"""Update jira-context.json files (worktree-local and/or aggregate) for a workflow step.

Usage:
    python3 scripts/context-update.py <TASK-ID> <step> <status> <ctx-file> [<ctx-file>...] [--patch '<json>']
    python3 scripts/context-update.py --migrate-approach <ctx-file> [<ctx-file>...]
    python3 scripts/context-update.py --prune-done <aggregate-ctx-file>
    python3 scripts/context-update.py --show <ctx-file> [<ctx-file>...]

--show는 접속 정보(jira·easyredmine 블록)를 뺀 내용을 출력한다. 메인 레포의 context에는 API 키가 들어 있어 통째로 읽지 않는다.
done 단계는 aggregate에서 해당 태스크 항목을 **제거**한다 (생명주기 종료 — 이력은 docs/run-log·review-log가 보유).
--prune-done은 이미 완료된 항목(completedSteps에 done 또는 status가 Done/완료류)을 일괄 제거하는 일회성 정리.

--patch '<json>' (v0.58.0): worktree-local 파일에 top-level 키를 병합한다. implSelfCheck / fixSelfCheck 객체에
    ranAt이 없으면 현재 UTC로 채운다. 값이 null이면 키를 지운다 (v0.70.0).
    aggregate에는 level / riskSignals / stackedOn만 해당 tasks[i]에 반영한다 (v0.70.0; 나머지는 pollution 규칙).
    v0.70.0 필드: level("L1"|"L2"|"L3"), riskSignals(위험 신호 번호 목록), activeRole("test-writer"|"implementer"|"verifier"),
    stackedOn({key, branch, sha} — 앞 태스크 브랜치 위에 쌓은 경우).
    v0.94.0: refinedAt(값과 관계없이 현재 UTC로 기록), pendingFix(검증 뒤 수정 요청. auto-run.py가 쓰고,
    수정 커밋 뒤 fix 단계가 null로 지운다), fixAttempts(검증 미통과로 고친 횟수. 실행이 끊겨도 이어서 센다).
    pendingFix와 fixAttempts는 verify를 기록하면 함께 지워진다.

--cache-issue <file|-> (v0.70.0): `pms-cli.py get` 출력(JSON)을 worktree-local `cachedIssue`로 기록하고 fetchedAt을
    현재 UTC로 채운다. step "-"와 함께 쓰면 캐시만 갱신한다. aggregate에는 기록하지 않는다.

--ledger '<json>' (v0.77.0, 반복 가능): worktree-local `ledger`(약속 장부, `skills/_shared/ledger.md`)에 항목을 넣거나 고친다.
    객체 하나 또는 배열. `id`가 있으면 같은 id 항목에 필드를 병합하고, 없으면 `D-NN`을 붙여 새로 넣는다.
    status는 open|followed|decided|changed|failed|unverified|filled 중 하나(새 항목 기본 open). updatedAt은 자동.
    step "-"와 함께 쓴다. 갱신 후 `ledger=[D-01:open, ...]`를 출력한다. aggregate에는 기록하지 않는다.

--questions '<json>' (v0.85.0, 반복 가능): worktree-local `questions`(사람에게 묻는 질문과 답)에 항목을 넣거나 고친다.
    객체 하나 또는 배열. `id`가 있으면 같은 id 항목에 필드를 병합하고, 없으면 `Q-NN`을 붙여 새로 넣는다.
    새 항목은 `text`와 `options`(2~4개, 각 `{label, effect}`)가 필요하다. `via`는 session|jira.
    `class`는 blocking|defaultable(v0.94.0). 답은 `answer: {choice, note, source, url, by}` — source는 session|jira|delegated.
    새 항목에 askedAt, 답이 처음 달리면 answeredAt을 채운다(v0.90.0).
    source가 jira·delegated인 답은 `pms-cli.py answers pull`만 쓴다 — 이 옵션으로 넣으면 거부한다(v0.94.0).
    무인 실행(GREENLIGHT_HEADLESS=1)에서는 답을 이 옵션으로 넣을 수 없다. 이미 물은 질문의 text·options·artifact는
    바꾸지 못하고, class는 blocking으로만 바꿀 수 있다.
    답 없는 질문이 3건을 넘으면 아무것도 쓰지 않고 exit 2. `origin: "refine"` 질문(실행 전 수확)은 따로 6건까지.
    step "-"와 함께 쓴다.
    갱신 후 `questions=[Q-01:open, Q-02:answered]`를 출력한다. aggregate에는 기록하지 않는다.

--remove-step <step> (v0.70.0, 반복 가능): worktree-local과 aggregate 둘 다에서 completedSteps의 그 단계와 <step>At을 지운다.
    step "-"와 함께 쓴다 (예: base 충돌을 풀고 재검증하기 전에 verify를 지움).

ctx-file이 없으면 stderr에 error를 내고 exit 1 (v0.70.0 — 잘못된 경로로 aggregate 갱신이 조용히 빠지는 것을 막는다).
    용도: impl/fix 단계가 self-check 기록과 completedSteps 갱신을 Bash 1회로 끝내기.
    step에 "-"를 주면 completedSteps 추가·타임스탬프 기록 없이 patch만 적용한다 (fix loop의 test/review 제거용).
    갱신 후 worktree 파일의 completedSteps를 `completedSteps=[...]`로 출력하므로 재-Read가 필요 없다.

The --migrate-approach mode is a one-shot migration (MAE-357): for each task
that has both 'plan' and 'design' in completedSteps but is missing 'approach',
inserts 'approach' after the later of the two. No-op if already migrated.

Args:
    TASK-ID    Jira issue key (e.g. MAE-279).
    step       Workflow step name to append to completedSteps (e.g. "verify", "done").
               Must be one of: discover, create, init, start, approach, test-write,
               impl, verify, pr, done. Also drives the timestamp field name:
               "<step>At" (e.g. mergedAt, doneAt).
    status     Value to set as top-level `status` and (if present) `cachedIssue.status`.
               **Must be a Jira-verified value** — caller is responsible for fetching
               the post-transition status from Jira (`jira_get_issue` after
               `jira_transition_issue`) and passing the actual `fields.status.name`.
               Do NOT pass the transition target name (e.g. "Done") as-is, since the
               resulting status may differ ("완료", "검토중", etc. depending on workflow).
               Pass "-" to keep the existing status fields untouched (used by
               record-only steps like approach/impl/review that don't transition Jira).
    ctx-file   One or more .greenlight-context.json paths. Format auto-detected:
               - Aggregate: {"tasks": [...], ...}  → updates the matching tasks[i] entry.
               - Worktree:  {"taskId": ..., ...}   → updates top-level fields.

Behavior:
    - completedSteps: appends `step` (no-op if already present).
    - status: replaced.
    - <step>At: set to current UTC ISO 8601 (Z suffix). TZ-naive timestamps are
      treated as stale by the dashboard reader.
    - cachedIssue.status / cachedIssue.fetchedAt: updated only when status != "-" and cachedIssue exists
      (never created from scratch — leave None as-is).

verify 기록 조건 (v0.94.0): worktree context에 step `verify`를 쓰려면 같은 호출의 `verifyResult`가 통과 수치이고,
    `impl`이 기록돼 있고, 커밋하지 않은 파일이 없고, push가 끝났고, 지금 코드로 검사 명령을 통과한 기록이 있어야 한다.
    `verifyResult.warnings`(경고 한 줄씩, 없으면 [])도 있어야 한다 — auto-run.py가 이 목록으로 사람에게 묻는다.
    어긋나면 아무것도 쓰지 않고 exit 2. worktree context를 aggregate보다 먼저 넘긴다.

동시 쓰기 (v0.94.0): 읽기부터 쓰기까지 파일 잠금 안에서 하고, 다 쓴 파일로 바꿔 끼운다. JSON이 깨진 파일은
    덮어쓰지 않고 exit 2.

Exit codes:
    0  All requested files processed.
    1  One or more ctx-files were missing (the others are still processed).
    2  Wrong arg count, 또는 규칙 위반(질문 상한, verify 기록 조건 등).
"""

from __future__ import annotations

import datetime
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import greenlight_names as gln  # noqa: E402


# Valid workflow step whitelist. Keep in sync with skill SKILL.md Progress lines
# and dashboard SDLC_STEPS. `plan`/`design`은 통합되어 `approach`로 대체됨.
# v0.70.0: test → test-write + verify, review → verify, merge(local) 폐지.
VALID_STEPS = frozenset({
    "discover", "create", "init", "start", "approach",
    "test-write", "impl", "verify", "pr", "done",
})

# --patch에서 aggregate의 해당 tasks[i]에도 반영하는 키 (loop가 큐 전체를 보고 판단하는 값).
# activeRole 등 나머지는 worktree-local에만 둔다.
_AGGREGATE_PATCH_KEYS = frozenset({"level", "riskSignals", "stackedOn"})


class ContextError(Exception):
    pass


def _now_utc_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextlib.contextmanager
def file_lock(path: str, timeout: float = 30):
    """path를 잠금 파일로 쓰는 프로세스 간 잠금. 잡고 있던 프로세스가 죽으면 OS가 푼다. 파일은 지우지 않는다."""
    with open(path, "a+b") as f:
        deadline = time.monotonic() + timeout
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{timeout:.0f}초 동안 잠금을 잡지 못했다: {path}")
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def lock_file(ctx_file: str) -> str:
    """context 파일의 잠금 경로. 작업 트리를 더럽히지 않게 git 디렉터리에 둔다."""
    real = os.path.realpath(ctx_file)
    git = os.path.join(os.path.dirname(real), ".git")
    if os.path.isfile(git):   # worktree의 .git은 "gitdir: <경로>" 한 줄이다
        with open(git, encoding="utf-8") as f:
            git = os.path.join(os.path.dirname(real), f.read().partition(":")[2].strip())
    if os.path.isdir(git):
        return os.path.join(git, "jira-context.lock")
    name = hashlib.sha1(os.path.normcase(real).encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"jira-context-{name}.lock")


def read_text(ctx_file: str) -> str:
    """Windows는 파일을 교체하는 순간의 읽기를 거부하므로 잠깐 기다렸다 다시 읽는다."""
    for left in range(10, -1, -1):
        try:
            with open(ctx_file, "r", encoding="utf-8") as f:
                return f.read()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)
    raise AssertionError("unreachable")


CREDENTIAL_BLOCKS = ("jira", "easyredmine")   # --show가 빼는 블록. API 키가 들어 있다


def read_ctx(ctx_file: str) -> dict:
    try:
        ctx = json.loads(read_text(ctx_file))
    except ValueError as e:
        raise ContextError(f"{ctx_file}을 읽지 못해 덮어쓰지 않았다 ({e}). 파일을 고친 뒤 다시 실행한다")
    if not isinstance(ctx, dict):
        raise ContextError(f"{ctx_file}이 JSON 객체가 아니어서 덮어쓰지 않았다")
    return ctx


def write_ctx(ctx_file: str, ctx: dict) -> None:
    """다 쓴 임시 파일로 바꿔 끼운다 — 읽는 쪽이 쓰다 만 파일을 보지 않고, 중간에 죽어도 이전 내용이 남는다."""
    real = os.path.realpath(ctx_file)
    where = os.path.dirname(lock_file(real))
    if not os.path.exists(real) or os.stat(where).st_dev != os.stat(real).st_dev:
        where = os.path.dirname(real)
    fd, tmp = tempfile.mkstemp(prefix="jira-context-", suffix=".tmp", dir=where)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ctx, f, indent=2, ensure_ascii=False)
            f.write("\n")
        for left in range(40, -1, -1):
            try:
                os.replace(tmp, real)
                break
            except PermissionError:   # Windows: 다른 프로세스가 읽는 동안에는 바꿀 수 없다
                if not left:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _apply_step(target: dict, step: str, status: str, ts: str) -> None:
    steps = target.get("completedSteps", [])
    if step not in steps:
        steps.append(step)
    target["completedSteps"] = steps
    target[f"{step}At"] = ts
    keep_status = status == "-"
    if not keep_status:
        target["status"] = status
    ci = target.get("cachedIssue")
    if isinstance(ci, dict) and not keep_status:
        # status는 transition 출력(Jira 확인값)이므로 그때만 신선도를 갱신한다 — record-only 단계가 fetchedAt을 덮으면 캐시가 실제보다 새것처럼 보인다
        ci["status"] = status
        ci["fetchedAt"] = ts


# Worktree-local fields that must never appear at the aggregate top level.
# A skill running with main-repo cwd can leak these into the aggregate
# (schema pollution); stripped on every aggregate update (self-healing).
# Step timestamps ("<step>At") are covered by the endswith check — the
# aggregate's own timestamp is "initialized" (no "At" suffix).
_AGGREGATE_POLLUTION_KEYS = frozenset({
    "taskId", "branch", "worktreePath", "summary", "priority",
    "status", "completedSteps", "cachedIssue", "parentEpic", "parentStory",
    "implSelfCheck", "fixSelfCheck",
    "level", "riskSignals", "stackedOn", "activeRole", "ledger",
    "supersededPrs", "reopen", "questions", "pendingFix", "fixAttempts", "prFixes",
})

LEDGER_STATUSES = frozenset({"open", "followed", "decided", "changed", "failed", "unverified", "filled"})


def _apply_ledger(target: dict, entries: list[dict], ts: str) -> None:
    """id가 같은 항목은 병합, 없으면 D-NN을 붙여 추가한다."""
    ledger = target.get("ledger") or []
    by_id = {e.get("id"): e for e in ledger}
    for entry in entries:
        eid = entry.get("id")
        if eid in by_id:
            by_id[eid].update(entry)
            by_id[eid]["updatedAt"] = ts
            continue
        nums = [int(m.group(1)) for e in ledger if (m := re.match(r"^D-(\d+)$", str(e.get("id", ""))))]
        new = {"status": "open", **entry, "id": eid or f"D-{(max(nums, default=0) + 1):02d}", "updatedAt": ts}
        ledger.append(new)
        by_id[new["id"]] = new
    target["ledger"] = ledger


def _ledger_summary(ctx: dict) -> str:
    return "ledger=[" + ", ".join(f"{e.get('id')}:{e.get('status')}" for e in ctx.get("ledger") or []) + "]"


MAX_OPEN_QUESTIONS = 3
MAX_OPEN_REFINE_QUESTIONS = 6   # refine이 실행 전에 모은 질문 — 실행을 막지 않아 상한이 넉넉하다
QUESTION_VIA = ("session", "jira")
QUESTION_CLASS = ("blocking", "defaultable")
ANSWER_SOURCES = ("session", "jira", "delegated")


class QuestionError(Exception):
    pass


class VerifyError(Exception):
    pass


class GuardError(Exception):
    pass


def _headless() -> bool:
    return gln.headless()


def _check_human_input(step: str, patch: dict, questions: list[dict]) -> None:
    """사람의 결정을 에이전트가 대신 써 넣는 명령을 거부한다 (answers pull은 이 검사를 거치지 않는다)."""
    for q in questions:
        a = q.get("answer")
        if not a:
            continue
        source = a.get("source", "session") if isinstance(a, dict) else None
        if source in ("jira", "delegated"):
            raise GuardError("Jira 답과 위임은 `pms-cli.py answers pull <KEY>`만 기록한다")
        if _headless():
            raise GuardError("무인 실행에서는 답을 직접 기록할 수 없다. 사람이 Jira에 답하면 `pms-cli.py answers pull <KEY>`가 반영한다")
    if "questions" in patch:
        raise GuardError("questions는 --patch로 바꿀 수 없다. --questions를 쓴다")
    if patch.get("planApproval") and step != "test-write":
        raise GuardError("planApproval은 test-write 단계를 기록할 때만 쓴다")


def _check_risk_kept(ctx: dict, patch: dict) -> None:
    """무인 실행에서 승인 조건을 낮추지 못하게 한다. 등급과 위험 신호는 사람이 확정한 값이다."""
    if not _headless():
        return
    if "riskSignals" in patch and set(map(str, ctx.get("riskSignals") or [])) - set(map(str, patch["riskSignals"] or [])):
        raise GuardError("무인 실행에서는 위험 신호를 뺄 수 없다. 사람이 세션에서 다시 확정한다")
    if ctx.get("level") and "level" in patch and (patch["level"] or "") < ctx["level"]:
        raise GuardError("무인 실행에서는 등급을 내릴 수 없다. 사람이 세션에서 다시 확정한다")


def _verify_errors(ctx: dict, ctx_file: str, task_id: str, patch: dict | None) -> list[str]:
    """verify를 기록해도 되는지 — 검증 세션의 보고가 아니라 수치와 저장소 상태로 본다."""
    errors = []
    if "impl" not in (ctx.get("completedSteps") or []):
        errors.append("impl이 기록되지 않았다")
    r = (patch or {}).get("verifyResult")
    nums = [r.get(k) for k in ("acMet", "acTotal", "acUnverified", "acUnmet", "criticalCount")] if isinstance(r, dict) else []
    if not nums or not all(isinstance(n, int) for n in nums):
        errors.append("--patch verifyResult에 acMet·acTotal·acUnverified·acUnmet·criticalCount(정수)가 필요하다")
    else:
        met, total, unverified, unmet, critical = nums
        if (unmet or critical or met + unverified < total or r.get("issueResolved") == "unresolved"
                or not str(r.get("result", "")).startswith("검증 통과")):
            errors.append("verifyResult가 통과가 아니다. 미통과면 step 자리에 -를 쓴다")
    warnings = r.get("warnings") if isinstance(r, dict) else None
    if not isinstance(warnings, list) or not all(isinstance(w, str) and w.strip() for w in warnings):
        errors.append("--patch verifyResult에 warnings(경고 한 줄씩 적은 문자열 배열, 없으면 [])가 필요하다")
    else:
        # 검증 세션이 센 건수보다 적게 적으면 빠진 경고를 사람에게 묻지 못한다 (findings는 상위 10건까지 적는다)
        evidence = Path(os.path.abspath(ctx_file)).parent / "work" / task_id / "evidence" / "verification.md"
        m = re.search(r"^warningCount:\s*(\d+)", evidence.read_text(encoding="utf-8"), re.M) if evidence.is_file() else None
        if m and len(warnings) < min(int(m.group(1)), 10):
            errors.append(f"verifyResult.warnings가 {len(warnings)}건인데 verification.md의 warningCount는 {m.group(1)}건이다. 빠진 경고를 적는다")
    return errors + _verify_checks().verify_record_errors(Path(os.path.abspath(ctx_file)).parent, task_id)


def _verify_checks():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify-checks.py")
    spec = importlib.util.spec_from_file_location("verify_checks", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _apply_questions(target: dict, entries: list[dict], ts: str) -> None:
    """id가 같은 질문은 병합, 없으면 Q-NN을 붙여 추가한다. 규칙에 어긋나면 QuestionError.

    새 질문에는 askedAt, 답이 처음 달리면 answeredAt을 채운다 (질문 응답 시간 계측).
    """
    questions = [dict(q) for q in target.get("questions") or []]
    by_id = {q.get("id"): q for q in questions}
    for entry in entries:
        if entry.get("via", "session") not in QUESTION_VIA:
            raise QuestionError(f"via는 {'|'.join(QUESTION_VIA)}: {entry}")
        if "class" in entry and entry["class"] not in QUESTION_CLASS:
            raise QuestionError(f"class는 {'|'.join(QUESTION_CLASS)}: {entry}")
        ans = entry.get("answer")
        if ans is not None and (not isinstance(ans, dict) or not ans.get("choice")
                                or ans.get("source", "session") not in ANSWER_SOURCES):
            raise QuestionError(f"answer는 {{choice, note, source: {'|'.join(ANSWER_SOURCES)}}}: {entry}")
        qid = entry.get("id")
        if qid in by_id:
            cur = by_id[qid]
            for k in ("text", "options", "artifact", "askedAt"):
                if k in entry and k in cur and entry[k] != cur[k]:
                    raise QuestionError(f"이미 물은 질문의 {k}는 바꿀 수 없다. 새 질문으로 묻는다: {qid}")
            if entry.get("class") == "defaultable" and cur.get("class", "blocking") != "defaultable":
                raise QuestionError(f"{qid}의 class는 blocking으로만 바꿀 수 있다")
            if ans and not cur.get("answer"):
                entry = {**entry, "answeredAt": ts}
            cur.update(entry)
            continue
        opts = entry.get("options")
        valid_opts = (isinstance(opts, list) and 2 <= len(opts) <= 4
                      and all(isinstance(o, dict) and o.get("label") for o in opts))
        if not entry.get("text") or not valid_opts:
            raise QuestionError(f"새 질문은 text와 options(2~4개, 각 label)가 필요하다: {entry}")
        nums = [int(m.group(1)) for q in questions if (m := re.match(r"^Q-(\d+)$", str(q.get("id", ""))))]
        new = {**entry, "id": qid or f"Q-{(max(nums, default=0) + 1):02d}", "askedAt": ts}
        if ans:
            new["answeredAt"] = ts
        questions.append(new)
        by_id[new["id"]] = new
    unanswered = [q for q in questions if not q.get("answer")]
    refine = [q for q in unanswered if q.get("origin") == "refine"]
    if len(unanswered) - len(refine) > MAX_OPEN_QUESTIONS:
        raise QuestionError(f"답 없는 질문은 {MAX_OPEN_QUESTIONS}건까지다 (지금 {len(unanswered) - len(refine)}건). "
                         "틀렸을 때 가장 비싼 것만 묻고 나머지는 가정으로 적는다")
    if len(refine) > MAX_OPEN_REFINE_QUESTIONS:
        raise QuestionError(f"refine의 답 없는 질문은 {MAX_OPEN_REFINE_QUESTIONS}건까지다 (지금 {len(refine)}건). "
                         "틀렸을 때 가장 비싼 것만 묻고 나머지는 가정으로 적는다")
    target["questions"] = questions


def _questions_summary(ctx: dict) -> str:
    return "questions=[" + ", ".join(
        f"{q.get('id')}:{'answered' if q.get('answer') else 'open'}" for q in ctx.get("questions") or []) + "]"


def _strip_aggregate_pollution(ctx: dict) -> list[str]:
    removed = sorted(
        k for k in ctx
        if k in _AGGREGATE_POLLUTION_KEYS or k.endswith("At")
    )
    for k in removed:
        del ctx[k]
    return removed


def _apply_patch(target: dict, patch: dict, ts: str) -> None:
    """top-level 키 병합. 값이 null이면 키를 지운다 (activeRole·stackedOn 해제용)."""
    for k, v in patch.items():
        if v is None:
            target.pop(k, None)
            continue
        if k in ("implSelfCheck", "fixSelfCheck") and isinstance(v, dict) and not v.get("ranAt"):
            v = {**v, "ranAt": ts}
        target[k] = ts if k == "refinedAt" else v


def _remove_steps(target: dict, steps: list[str]) -> bool:
    cur = target.get("completedSteps") or []
    if not any(st in cur for st in steps):
        return False
    target["completedSteps"] = [st for st in cur if st not in steps]
    for st in steps:
        target.pop(f"{st}At", None)
    return True


def update_context(ctx_file: str, task_id: str, step: str, status: str, ts: str,
                   patch: dict | None = None, remove_steps: list[str] | None = None,
                   ledger: list[dict] | None = None, questions: list[dict] | None = None) -> str:
    if not os.path.isfile(ctx_file):
        return f"missing: {ctx_file}"
    with file_lock(lock_file(ctx_file)):   # 읽기부터 쓰기까지 잠가 동시에 쓴 기록이 사라지지 않게 한다
        return _update_locked(ctx_file, task_id, step, status, ts, patch, remove_steps, ledger, questions)


def _update_locked(ctx_file: str, task_id: str, step: str, status: str, ts: str, patch: dict | None,
                   remove_steps: list[str] | None, ledger: list[dict] | None, questions: list[dict] | None) -> str:
    ctx = read_ctx(ctx_file)
    if isinstance(ctx.get("tasks"), list):
        removed = _strip_aggregate_pollution(ctx)
        if removed:
            print(
                f"warn: stripped worktree-local fields from aggregate top level: {removed}",
                file=sys.stderr,
            )
        updated = False
        _check_risk_kept(next((t for t in ctx["tasks"] if t.get("taskId") == task_id), {}), patch or {})
        if step == "done":
            # done = 생명주기 종료 → aggregate에서 항목 제거 (이력은 run-log/review-log가 보유).
            # worktree-local 파일은 clean이 worktree와 함께 정리한다.
            before = len(ctx["tasks"])
            ctx["tasks"] = [t for t in ctx["tasks"] if t.get("taskId") != task_id]
            updated = len(ctx["tasks"]) < before
        else:
            agg_patch = {k: v for k, v in (patch or {}).items() if k in _AGGREGATE_PATCH_KEYS}
            if step == "-" and not agg_patch and not remove_steps and not removed:
                return f"aggregate unchanged (worktree-only patch): {ctx_file}"
            for t in ctx["tasks"]:
                if t.get("taskId") == task_id and (step != "-" or agg_patch or remove_steps):
                    if remove_steps:
                        _remove_steps(t, remove_steps)
                    if step != "-":
                        _apply_step(t, step, status, ts)
                    _apply_patch(t, agg_patch, ts)
                    updated = True
                    break
        if updated or removed:
            write_ctx(ctx_file, ctx)
        if updated and step == "done":
            return f"aggregate pruned ({task_id} done): {ctx_file}"
        if updated:
            return f"aggregate updated ({task_id}): {ctx_file}"
        return f"no {task_id} in aggregate, skipped: {ctx_file}"
    _check_risk_kept(ctx, patch or {})
    if step == "verify":
        errors = _verify_errors(ctx, ctx_file, task_id, patch)
        if errors:
            raise VerifyError("verify를 기록할 수 없다: " + " / ".join(errors))
    if step == "impl":
        # 포맷처럼 값싼 검사는 여기서 잡는다 — verify까지 가서 떨어지면 검증 한 바퀴가 통째로 든다
        code, out = _verify_checks().run_quick(Path(os.path.abspath(ctx_file)).parent)
        if code == 1:
            raise GuardError(f"impl을 기록할 수 없다: 빠른 검사({out.get('command')})가 실패했다. 고쳐서 커밋한 뒤 다시 기록한다. "
                             "테스트 파일이 원인이면 고치지 말고 testDispute로 올린다\n" + (out.get("outputTail") or "")[-1500:])
    if step == "test-write" and ctx.get("pendingTestDispute"):
        # 테스트 이견으로 다시 온 test-write: 그 뒤로 커밋이 없으면 아무것도 고치지 않은 것이다
        head = (ctx["pendingTestDispute"] or {}).get("head")
        now = subprocess.run(["git", "rev-parse", "HEAD"], cwd=os.path.dirname(os.path.abspath(ctx_file)),
                             capture_output=True, text=True).stdout.strip()
        if head and now == head:
            raise GuardError("test-write를 기록할 수 없다: 테스트 이견으로 다시 온 실행인데 테스트를 고친 커밋이 없다. "
                             "context `pendingTestDispute.items`에 적힌 테스트를 고치거나 지워 커밋한다")
        ctx.pop("pendingTestDispute", None)
    if remove_steps:
        _remove_steps(ctx, remove_steps)
    if step != "-":
        _apply_step(ctx, step, status, ts)
    if step == "verify":
        ctx.pop("pendingFix", None)
        ctx.pop("fixAttempts", None)
    _apply_patch(ctx, patch or {}, ts)
    if ledger:
        _apply_ledger(ctx, ledger, ts)
    if questions:
        _apply_questions(ctx, questions, ts)
    write_ctx(ctx_file, ctx)
    steps = json.dumps(ctx.get("completedSteps", []), ensure_ascii=False)
    out = f"worktree updated: {ctx_file}\ncompletedSteps={steps}"
    if ledger:
        out = f"{out}\n{_ledger_summary(ctx)}"
    return f"{out}\n{_questions_summary(ctx)}" if questions else out


def _migrate_target(t: dict) -> bool:
    """MAE-357 one-shot: insert 'approach' after plan+design when missing."""
    steps = t.get("completedSteps")
    if not isinstance(steps, list):
        return False
    if "plan" in steps and "design" in steps and "approach" not in steps:
        idx = max(steps.index("plan"), steps.index("design"))
        steps.insert(idx + 1, "approach")
        t["completedSteps"] = steps
        return True
    return False


def migrate_approach(ctx_file: str) -> str:
    if not os.path.isfile(ctx_file):
        return f"missing: {ctx_file}"
    with file_lock(lock_file(ctx_file)):
        return _migrate_locked(ctx_file)


def _migrate_locked(ctx_file: str) -> str:
    ctx = read_ctx(ctx_file)
    migrated = 0
    if isinstance(ctx.get("tasks"), list):
        for t in ctx["tasks"]:
            if _migrate_target(t):
                migrated += 1
    elif _migrate_target(ctx):
        migrated = 1
    if migrated:
        write_ctx(ctx_file, ctx)
    return f"migrated {migrated} task(s): {ctx_file}"


_DONE_STATUSES = frozenset({"Done", "Closed", "완료", "종료"})


def prune_done(ctx_file: str) -> str:
    """aggregate에서 완료된 태스크 항목(completedSteps에 done 또는 status가 완료류)을 제거한다 (일회성 정리)."""
    if not os.path.isfile(ctx_file):
        return f"missing: {ctx_file}"
    with file_lock(lock_file(ctx_file)):
        return _prune_locked(ctx_file)


def _prune_locked(ctx_file: str) -> str:
    ctx = read_ctx(ctx_file)
    if not isinstance(ctx.get("tasks"), list):
        return f"not an aggregate, skipped: {ctx_file}"
    keep, pruned = [], []
    for t in ctx["tasks"]:
        if "done" in (t.get("completedSteps") or []) or t.get("status") in _DONE_STATUSES:
            pruned.append(t.get("taskId"))
        else:
            keep.append(t)
    if pruned:
        ctx["tasks"] = keep
        write_ctx(ctx_file, ctx)
    return f"pruned {len(pruned)} done task(s) [{', '.join(str(p) for p in pruned)}]: {ctx_file}"


def _native_path(p: str) -> str:
    """Git Bash의 `$(pwd)`가 주는 MSYS 경로(`/c/...`, `/tmp/...`)를 Windows Python이 여는 경로로 바꾼다."""
    if os.name != "nt" or not p.startswith("/"):
        return p
    if shutil.which("cygpath"):
        r = subprocess.run(["cygpath", "-m", p], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    m = re.match(r"^/([a-zA-Z])(/.*)?$", p)
    return f"{m.group(1).upper()}:{m.group(2) or '/'}" if m else p


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):   # Windows 기본 인코딩(cp949)이면 거부 사유가 깨져 전달된다
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    argv = [gln.resolve(_native_path(a)) for a in argv]
    if len(argv) >= 3 and argv[1] == "--show":
        for ctx_file in argv[2:]:
            try:
                ctx = read_ctx(ctx_file)
            except (ContextError, OSError) as e:
                print(f"error: {e}", file=sys.stderr)
                return 1
            print(json.dumps({k: v for k, v in ctx.items() if k not in CREDENTIAL_BLOCKS}, ensure_ascii=False, indent=2))
        return 0
    if len(argv) >= 3 and argv[1] == "--prune-done":
        for ctx_file in argv[2:]:
            print(prune_done(ctx_file))
        return 0
    if len(argv) >= 3 and argv[1] == "--migrate-approach":
        for ctx_file in argv[2:]:
            print(migrate_approach(ctx_file))
        return 0
    patch = None
    if "--patch" in argv:
        i = argv.index("--patch")
        if i + 1 >= len(argv):
            print("error: --patch requires a JSON argument", file=sys.stderr)
            return 2
        try:
            patch = json.loads(argv[i + 1])
        except ValueError as e:
            print(f"error: --patch JSON 파싱 실패: {e}", file=sys.stderr)
            return 2
        argv = argv[:i] + argv[i + 2:]
    remove_steps = []
    while "--remove-step" in argv:
        i = argv.index("--remove-step")
        if i + 1 >= len(argv) or argv[i + 1] not in VALID_STEPS:
            print(f"error: --remove-step requires a valid step: {sorted(VALID_STEPS)}", file=sys.stderr)
            return 2
        remove_steps.append(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    if "--cache-issue" in argv:
        i = argv.index("--cache-issue")
        if i + 1 >= len(argv):
            print("error: --cache-issue requires a file path (or -)", file=sys.stderr)
            return 2
        src = argv[i + 1]
        try:
            text = sys.stdin.read() if src == "-" else open(src, encoding="utf-8").read()
            issue = json.loads(text)
        except (OSError, ValueError) as e:
            print(f"error: --cache-issue 읽기 실패: {e}", file=sys.stderr)
            return 2
        patch = {**(patch or {}), "cachedIssue": {**issue, "fetchedAt": _now_utc_iso()}}
        argv = argv[:i] + argv[i + 2:]
    ledger = []
    while "--ledger" in argv:
        i = argv.index("--ledger")
        try:
            val = json.loads(argv[i + 1]) if i + 1 < len(argv) else None
        except ValueError as e:
            print(f"error: --ledger JSON 파싱 실패: {e}", file=sys.stderr)
            return 2
        items = val if isinstance(val, list) else [val]
        bad = [it for it in items if not isinstance(it, dict)
               or ("status" in it and it["status"] not in LEDGER_STATUSES)]
        if bad:
            print(f"error: --ledger 항목은 객체이고 status는 {sorted(LEDGER_STATUSES)} 중 하나: {bad}", file=sys.stderr)
            return 2
        ledger.extend(items)
        argv = argv[:i] + argv[i + 2:]
    questions = []
    while "--questions" in argv:
        i = argv.index("--questions")
        try:
            val = json.loads(argv[i + 1]) if i + 1 < len(argv) else None
        except ValueError as e:
            print(f"error: --questions JSON 파싱 실패: {e}", file=sys.stderr)
            return 2
        items = val if isinstance(val, list) else [val]
        if not all(isinstance(it, dict) for it in items):
            print(f"error: --questions 항목은 객체여야 한다: {items}", file=sys.stderr)
            return 2
        questions.extend(items)
        argv = argv[:i] + argv[i + 2:]
    if len(argv) < 5:
        print(__doc__, file=sys.stderr)
        return 2
    task_id, step, status = argv[1], argv[2], argv[3]
    if step == "-" and not patch and not remove_steps and not ledger and not questions:
        print("error: step '-' (record-only)는 --patch·--ledger와 함께만 쓸 수 있다", file=sys.stderr)
        return 2
    if step != "-" and step not in VALID_STEPS:
        print(
            f"error: invalid step '{step}'. Valid steps: {sorted(VALID_STEPS)}",
            file=sys.stderr,
        )
        return 2
    try:
        _check_human_input(step, patch or {}, questions)
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    ts = _now_utc_iso()
    rc = 0
    for ctx_file in argv[4:]:
        try:
            out = update_context(ctx_file, task_id, step, status, ts, patch, remove_steps, ledger, questions)
        except QuestionError as e:
            print(f"error: --questions {e}", file=sys.stderr)
            return 2
        except (VerifyError, GuardError, ContextError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        if out.startswith("missing: "):
            # 경로를 잘못 넘긴 것을 조용히 넘기지 않는다 — 없는 파일은 인자에서 빼고 호출한다
            print(f"error: {out}", file=sys.stderr)
            rc = 1
        else:
            print(out)
            gln.keep_untracked(ctx_file)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
