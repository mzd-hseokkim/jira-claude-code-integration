#!/usr/bin/env python3
"""Update jira-context.json files (worktree-local and/or aggregate) for a workflow step.

Usage:
    python3 scripts/jira-context-update.py <TASK-ID> <step> <status> <ctx-file> [<ctx-file>...] [--patch '<json>']
    python3 scripts/jira-context-update.py --migrate-approach <ctx-file> [<ctx-file>...]
    python3 scripts/jira-context-update.py --prune-done <aggregate-ctx-file>

done 단계는 aggregate에서 해당 태스크 항목을 **제거**한다 (생명주기 종료 — 이력은 docs/run-log·review-log가 보유).
--prune-done은 이미 완료된 항목(completedSteps에 done 또는 status가 Done/완료류)을 일괄 제거하는 일회성 정리.

--patch '<json>' (v0.58.0): worktree-local 파일에 top-level 키를 병합한다. implSelfCheck / fixSelfCheck 객체에
    ranAt이 없으면 현재 UTC로 채운다. 값이 null이면 키를 지운다 (v0.70.0).
    aggregate에는 level / riskSignals / stackedOn만 해당 tasks[i]에 반영한다 (v0.70.0; 나머지는 pollution 규칙).
    v0.70.0 필드: level("L1"|"L2"|"L3"), riskSignals(위험 신호 번호 목록), activeRole("test-writer"|"implementer"|"verifier"),
    stackedOn({key, branch, sha} — 앞 태스크 브랜치 위에 쌓은 경우).

--cache-issue <file|-> (v0.70.0): `jira-cli.py get` 출력(JSON)을 worktree-local `cachedIssue`로 기록하고 fetchedAt을
    현재 UTC로 채운다. step "-"와 함께 쓰면 캐시만 갱신한다. aggregate에는 기록하지 않는다.

--ledger '<json>' (v0.77.0, 반복 가능): worktree-local `ledger`(약속 장부, `skills/_shared/ledger.md`)에 항목을 넣거나 고친다.
    객체 하나 또는 배열. `id`가 있으면 같은 id 항목에 필드를 병합하고, 없으면 `D-NN`을 붙여 새로 넣는다.
    status는 open|followed|decided|changed|failed|unverified|filled 중 하나(새 항목 기본 open). updatedAt은 자동.
    step "-"와 함께 쓴다. 갱신 후 `ledger=[D-01:open, ...]`를 출력한다. aggregate에는 기록하지 않는다.

--questions '<json>' (v0.85.0, 반복 가능): worktree-local `questions`(사람에게 묻는 질문과 답)에 항목을 넣거나 고친다.
    객체 하나 또는 배열. `id`가 있으면 같은 id 항목에 필드를 병합하고, 없으면 `Q-NN`을 붙여 새로 넣는다.
    새 항목은 `text`와 `options`(2~4개, 각 `{label, effect}`)가 필요하다. `via`는 session|pr. 답은 `answer: {choice, note}`.
    답 없는 질문이 3건을 넘으면 아무것도 쓰지 않고 exit 2. step "-"와 함께 쓴다.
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
    ctx-file   One or more .jira-context.json paths. Format auto-detected:
               - Aggregate: {"tasks": [...], ...}  → updates the matching tasks[i] entry.
               - Worktree:  {"taskId": ..., ...}   → updates top-level fields.

Behavior:
    - completedSteps: appends `step` (no-op if already present).
    - status: replaced.
    - <step>At: set to current UTC ISO 8601 (Z suffix). TZ-naive timestamps are
      treated as stale by the dashboard reader.
    - cachedIssue.status / cachedIssue.fetchedAt: updated only when status != "-" and cachedIssue exists
      (never created from scratch — leave None as-is).

Exit codes:
    0  All requested files processed.
    1  One or more ctx-files were missing (the others are still processed).
    2  Wrong arg count.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys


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


def _now_utc_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    "supersededPrs", "reopen", "questions",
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


class QuestionError(Exception):
    pass


def _apply_questions(target: dict, entries: list[dict]) -> None:
    """id가 같은 질문은 병합, 없으면 Q-NN을 붙여 추가한다. 규칙에 어긋나면 QuestionError."""
    questions = [dict(q) for q in target.get("questions") or []]
    by_id = {q.get("id"): q for q in questions}
    for entry in entries:
        if entry.get("via", "session") not in ("session", "pr"):
            raise QuestionError(f"via는 session|pr: {entry}")
        qid = entry.get("id")
        if qid in by_id:
            by_id[qid].update(entry)
            continue
        opts = entry.get("options")
        valid_opts = (isinstance(opts, list) and 2 <= len(opts) <= 4
                      and all(isinstance(o, dict) and o.get("label") for o in opts))
        if not entry.get("text") or not valid_opts:
            raise QuestionError(f"새 질문은 text와 options(2~4개, 각 label)가 필요하다: {entry}")
        nums = [int(m.group(1)) for q in questions if (m := re.match(r"^Q-(\d+)$", str(q.get("id", ""))))]
        new = {**entry, "id": qid or f"Q-{(max(nums, default=0) + 1):02d}"}
        questions.append(new)
        by_id[new["id"]] = new
    unanswered = [q["id"] for q in questions if not q.get("answer")]
    if len(unanswered) > MAX_OPEN_QUESTIONS:
        raise QuestionError(f"답 없는 질문은 {MAX_OPEN_QUESTIONS}건까지다 (지금 {len(unanswered)}건). "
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
        target[k] = v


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
    with open(ctx_file, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    if isinstance(ctx.get("tasks"), list):
        removed = _strip_aggregate_pollution(ctx)
        if removed:
            print(
                f"warn: stripped worktree-local fields from aggregate top level: {removed}",
                file=sys.stderr,
            )
        updated = False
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
            with open(ctx_file, "w", encoding="utf-8") as f:
                json.dump(ctx, f, indent=2, ensure_ascii=False)
        if updated and step == "done":
            return f"aggregate pruned ({task_id} done): {ctx_file}"
        if updated:
            return f"aggregate updated ({task_id}): {ctx_file}"
        return f"no {task_id} in aggregate, skipped: {ctx_file}"
    if remove_steps:
        _remove_steps(ctx, remove_steps)
    if step != "-":
        _apply_step(ctx, step, status, ts)
    _apply_patch(ctx, patch or {}, ts)
    if ledger:
        _apply_ledger(ctx, ledger, ts)
    if questions:
        _apply_questions(ctx, questions)
    with open(ctx_file, "w", encoding="utf-8") as f:
        json.dump(ctx, f, indent=2, ensure_ascii=False)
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
    with open(ctx_file, "r", encoding="utf-8") as f:
        ctx = json.load(f)
    migrated = 0
    if isinstance(ctx.get("tasks"), list):
        for t in ctx["tasks"]:
            if _migrate_target(t):
                migrated += 1
    elif _migrate_target(ctx):
        migrated = 1
    if migrated:
        with open(ctx_file, "w", encoding="utf-8") as f:
            json.dump(ctx, f, indent=2, ensure_ascii=False)
    return f"migrated {migrated} task(s): {ctx_file}"


_DONE_STATUSES = frozenset({"Done", "Closed", "완료", "종료"})


def prune_done(ctx_file: str) -> str:
    """aggregate에서 완료된 태스크 항목(completedSteps에 done 또는 status가 완료류)을 제거한다 (일회성 정리)."""
    if not os.path.isfile(ctx_file):
        return f"missing: {ctx_file}"
    with open(ctx_file, "r", encoding="utf-8") as f:
        ctx = json.load(f)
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
        with open(ctx_file, "w", encoding="utf-8") as f:
            json.dump(ctx, f, indent=2, ensure_ascii=False)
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
    argv = [_native_path(a) for a in argv]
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
    ts = _now_utc_iso()
    rc = 0
    for ctx_file in argv[4:]:
        try:
            out = update_context(ctx_file, task_id, step, status, ts, patch, remove_steps, ledger, questions)
        except QuestionError as e:
            print(f"error: --questions {e}", file=sys.stderr)
            return 2
        if out.startswith("missing: "):
            # 경로를 잘못 넘긴 것을 조용히 넘기지 않는다 — 없는 파일은 인자에서 빼고 호출한다
            print(f"error: {out}", file=sys.stderr)
            rc = 1
        else:
            print(out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
