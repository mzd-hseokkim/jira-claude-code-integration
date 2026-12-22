#!/usr/bin/env python3
"""auto-loop.py — 부모 이슈의 하위작업을 의존 순서대로 무인 실행하고 통합 브랜치에 합친다 (experimental, v0.102.0+).

Usage (메인 레포나 worktree에서):
    python3 auto-loop.py <부모 KEY> [--once] [--interval <초>] [--wait-hours <시간>] [--budget <USD>] [--total-budget <USD>]
                         [--permission-mode <모드>] [--json]
    --once          지금 할 수 있는 작업까지만 하고 끝낸다(답·승인을 기다리지 않는다)
    --interval      재개 신호를 확인하는 간격(기본 120초)
    --wait-hours    신호를 기다리는 최대 시간(기본 12)
    --budget        claude 실행 한 번의 비용 상한(기본 20)
    --total-budget  이번 명령 전체의 상한. 닿으면 새 실행을 시작하지 않는다. 실행 중인 것은 끊지 않으므로 --budget만큼 넘을 수 있다
    --json          stdout에는 JSON 이벤트만 쓴다. 형식은 docs/run-log/README.md "jira-auto-loop --json"

통합 브랜치 feature/<부모 KEY>를 기본 브랜치에서 만든다. 하위작업은 여기서 시작하고, 검증을 통과하면 fast-forward로 합쳐진다.
그사이 다른 작업이 먼저 합쳐졌으면 rebase하고 다시 검증한다. 모두 합쳐지면 기본 브랜치로 가는 draft PR을 만든다.
draft 해제와 그 PR의 머지는 사람이 한다. 머지 뒤 다시 실행하면 하위작업을 Jira 완료로 옮긴다.
하위작업 하나의 실행은 auto-claude.js --once --json이 한다. 진행 상태는 context·Jira·GitHub에서 다시 계산한다.
설계: tasks/sequential-subtasks-design.md

worktree context에 쓰는 키
    하위작업  baseBranch(통합 브랜치), landingBranch(기본 브랜치), loopReady(검증을 마친 커밋), loopConflict {head, onto, files}, integrated {sha, at, pr, url}
    부모      integration: true, finalized {head}

환경변수: CLAUDE_BIN(기본 claude), NODE_BIN(기본 node)
Exit: 0 완료, 기다리다 끝냄 / 1 사람이 봐야 하는 중단 / 2 실행 전 중단(인자, 순서, 등급)
"""

from __future__ import annotations

import contextlib
import datetime
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "auto-claude.js"
MAX_RETRY = 3       # 진행 없이 비용만 든 재시도, 수정 요청 재실행의 상한
MAX_BACKOFF = 900   # 초
CHECK_TIMEOUT = 3600
RISKS = "①②③④⑤"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py"), HERE / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run, gate, cli, checks = _load("auto-run.py"), _load("sdlc-gate.py"), _load("jira-cli.py"), _load("verify-checks.py")
upd = run.upd


class Stop(Exception):
    """전체를 끝낸다. outcome은 finished 이벤트의 값이다."""

    def __init__(self, message: str, code: int = 1, outcome: str = "needs_human", error: str | None = None):
        super().__init__(message)
        self.code, self.outcome, self.error = code, outcome, error


# ---------------------------------------------------------------- 순서

def parse_issue(raw: dict) -> dict:
    f = raw.get("fields") or {}

    def is_done(x: dict) -> bool:
        return (((x.get("fields") or {}).get("status") or {}).get("statusCategory") or {}).get("key") == "done"

    blockers = {}
    for link in f.get("issuelinks") or []:
        t, other = link.get("type") or {}, link.get("inwardIssue")
        if other and (t.get("name") == "Blocks" or t.get("inward") == "is blocked by"):
            blockers[other["key"]] = is_done(other)
    level = next((x[5:] for x in f.get("labels") or [] if x in ("sdlc-L1", "sdlc-L2", "sdlc-L3")), None)
    return {"key": raw["key"], "summary": f.get("summary") or "", "done": is_done(raw), "level": level,
            "blockers": blockers, "nested": [s["key"] for s in f.get("subtasks") or [] if not is_done(s)]}


def plan(issues: list[dict]) -> tuple[list[dict], list[str]]:
    """(실행 순서, 시작할 수 없는 이유). issues는 우선순위 순이고, 의존이 없으면 그 순서를 지킨다."""
    todo = [i for i in issues if not i["done"]]
    keys = {i["key"] for i in todo}
    errors = []
    for i in todo:
        outside = [k for k, done in i["blockers"].items() if not done and k not in keys]
        if outside:
            errors.append(f"{i['key']}: 이 부모 밖의 끝나지 않은 작업에 막혀 있다 ({', '.join(outside)})")
        if not i["level"]:
            errors.append(f"{i['key']}: 등급이 확정되지 않았다. 대화 세션에서 /jira-task start {i['key']}로 확정한다")
        if i["nested"]:
            errors.append(f"{i['key']}: 끝나지 않은 하위작업이 있다 ({', '.join(i['nested'])}). 그 작업을 부모로 따로 실행한다")
    order, placed = [], set()
    while len(order) < len(todo):
        nxt = next((i for i in todo if i["key"] not in placed and not ((set(i["blockers"]) & keys) - placed)), None)
        if nxt is None:
            errors.append(f"의존이 순환한다: {', '.join(i['key'] for i in todo if i['key'] not in placed)}")
            break
        order.append(nxt)
        placed.add(nxt["key"])
    return order, errors


def risk_signals(comments: list[dict]) -> list[int] | None:
    """등급을 확정한 마지막 코멘트의 위험 신호. 읽을 수 없으면 None(없다고 짐작하지 않는다)."""
    for c in reversed(comments):
        body = str(c.get("body") or "")
        m = re.search(r"위험 신호[*\s]*:[ \t]*(.+)", body)
        if "SDLC Level" not in body or not m:
            continue
        found = [RISKS.index(ch) + 1 for ch in RISKS if ch in m.group(1)]
        return found if found or m.group(1).strip().startswith("없음") else None
    return None


def manual_checks(text: str) -> list[str]:
    m = re.search(r"\*\*직접 확인할 것\*\*:([^\n]*\n?(?:[ \t]*\S[^\n]*\n?)*)", text)
    return [x for line in (m.group(1) if m else "").splitlines() if (x := line.strip().lstrip("- ")) and x.rstrip(".") != "없음"]


# ---------------------------------------------------------------- 실행

@contextlib.contextmanager
def cwd(path: Path):
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


def ancestor(root: Path, a: str, b: str) -> bool:
    return run._gitp(root, "merge-base", "--is-ancestor", a, b).returncode == 0


class Loop:
    def __init__(self, parent: str, opt: dict):
        self.parent, self.opt = parent, opt
        self.branch = f"feature/{parent}"
        self.cost, self.child, self.finished = 0.0, None, False
        self.last_fail, self.told = None, set()
        self.backoff, self.paused_since = 0, None

    # ---- 출력

    def say(self, text: str) -> None:
        print(text, file=sys.stderr if self.opt["json"] else sys.stdout, flush=True)

    def emit(self, type_: str, task: str | None = None, **data) -> None:
        if not self.opt["json"] or self.finished:
            return
        self.finished = type_ == "finished"
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        print(json.dumps({"schemaVersion": 1, "type": type_, "taskId": task or self.parent, "parentId": self.parent,
                          "timestamp": now, **data}, ensure_ascii=False), flush=True)

    # ---- 준비

    def setup(self) -> None:
        common = run._git(Path.cwd(), "rev-parse", "--path-format=absolute", "--git-common-dir")
        if not common:
            raise Stop("git 저장소 안에서 실행한다", 2, "error", "invalid_arguments")
        self.root = Path(common).parent
        os.chdir(self.root)
        try:
            agg = json.loads(upd.read_text(".jira-context.json"))
        except (OSError, ValueError):
            agg = {}
        self.known = {t.get("taskId"): t.get("worktreePath") for t in agg.get("tasks") or []}
        self.wt_base = Path(agg.get("worktreeBase") or self.root.parent / f"{self.root.name}_worktree")
        self.base = agg.get("baseBranch") or next(
            (b for b in ("develop", "main", "master") if run._git(self.root, "rev-parse", "--verify", f"origin/{b}")), None)
        if not self.base:
            raise Stop("origin의 기본 브랜치를 찾지 못했다", 2, "error", "invalid_arguments")
        self.fetch(self.base)
        self.jira = cli.Client(cli.load_credentials())

    def fetch(self, *branches: str) -> None:
        for b in branches:
            p = run._gitp(self.root, "fetch", "origin", f"+refs/heads/{b}:refs/remotes/origin/{b}")
            if p.returncode:
                raise Stop(f"origin/{b}를 가져오지 못했다: {p.stderr.strip()[-300:]}")

    def on_remote(self, branch: str) -> bool:
        p = run._gitp(self.root, "ls-remote", "--heads", "origin", f"refs/heads/{branch}")
        if p.returncode:
            raise Stop(f"원격 저장소를 읽지 못했다: {p.stderr.strip()[-300:]}")
        return bool(p.stdout.strip())

    def sha(self, ref: str, root: Path | None = None) -> str:
        return run._git(root or self.root, "rev-parse", "--verify", f"{ref}^{{commit}}")

    @property
    def tip(self) -> str:
        return self.sha(f"origin/{self.branch}")

    def load_issues(self) -> list[dict]:
        fields = "summary,labels,issuelinks,subtasks"
        found = cli.cmd_search(self.jira, [f"parent = {self.parent} ORDER BY priority DESC, created ASC"],
                               {"limit": 200, "fields": fields, "raw": True})
        return [parse_issue(i) for i in found]

    def worktree(self, key: str, start: str, ctx: dict) -> Path:
        """worktree와 context를 만든다. 있으면 그대로 쓴다."""
        path = Path(self.known.get(key) or self.wt_base / key)
        if (path / ".jira-context.json").is_file():
            return path
        branch = f"feature/{key}"
        if path.exists():
            raise Stop(f"{path}가 있지만 작업 기록(.jira-context.json)이 없다. 확인하고 정리한 뒤 다시 실행한다", 2, "error", "worktree_conflict")
        if self.sha(f"refs/heads/{branch}"):
            args = [path.as_posix(), branch]
        elif self.on_remote(branch):
            raise Stop(f"{branch}가 원격에 있는데 이 컴퓨터에는 작업 기록이 없다. 다른 곳에서 하던 작업인지 확인한다", 2, "error", "worktree_conflict")
        else:
            args = ["--no-track", "-b", branch, path.as_posix(), start]
        path.parent.mkdir(parents=True, exist_ok=True)
        p = run._gitp(self.root, "worktree", "add", *args)
        if p.returncode:
            raise Stop(f"{key}의 worktree를 만들지 못했다: {p.stderr.strip()[-300:]}")
        self.ignore(path)
        file = str(path / ".jira-context.json")
        with upd.file_lock(upd.lock_file(file)):
            upd.write_ctx(file, {"taskId": key, "branch": branch, "worktreePath": path.as_posix(), "repoRoot": self.root.as_posix(),
                                 "completedSteps": [], "initializedAt": upd._now_utc_iso(), **ctx})
        return path

    def ignore(self, path: Path) -> None:
        """context가 커밋되지 않게 한다. 저장소의 .gitignore는 고치지 않는다."""
        if run._gitp(path, "check-ignore", "-q", ".jira-context.json").returncode == 0:
            return
        exclude = Path(run._git(path, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as f:
            f.write("\n.jira-context.json\n")

    def ctx(self, key: str) -> dict:
        return run.read_ctx(self.wt[key] / ".jira-context.json")

    def merging(self, key: str) -> bool:
        file = Path(self.known.get(key) or self.wt_base / key) / ".jira-context.json"
        ctx = run.read_ctx(file) if file.is_file() else {}
        return bool(ctx.get("integrated")) and "done" not in ctx["completedSteps"]

    def patch(self, key: str, patch: dict, step: str = "-", status: str = "-", remove: list[str] | None = None) -> None:
        file = self.wt[key] / ".jira-context.json"
        for f in run.ctx_files(self.wt[key], self.ctx(key), file):
            upd.update_context(f, key, step, status, upd._now_utc_iso(), patch, remove)

    def prepare_parent(self) -> None:
        path = Path(self.known.get(self.parent) or self.wt_base / self.parent)
        existed = (path / ".jira-context.json").is_file()
        if existed and not run.read_ctx(path / ".jira-context.json").get("integration"):
            raise Stop(f"{self.parent}는 이미 단일 작업으로 시작했다({path}). 하위작업 실행과 같이 쓸 수 없다", 2, "error", "worktree_conflict")
        if not existed and self.sha(f"refs/heads/{self.branch}"):
            raise Stop(f"{self.branch} 브랜치가 이미 있다. 통합 브랜치로 쓸 수 있는지 확인하고 정리한 뒤 다시 실행한다", 2, "error", "worktree_conflict")
        self.wt = {self.parent: self.worktree(self.parent, f"origin/{self.base}", {"baseBranch": self.base, "integration": True})}

    def prepare_branch(self) -> None:
        root = self.wt[self.parent]
        if not self.on_remote(self.branch):
            p = run._gitp(root, "push", "origin", f"HEAD:refs/heads/{self.branch}")
            if p.returncode:
                raise Stop(f"통합 브랜치를 push하지 못했다: {p.stderr.strip()[-300:]}")
        self.fetch(self.branch)
        self.follow()

    def follow(self) -> None:
        """부모 worktree를 원격 통합 브랜치에 맞춘다."""
        p = run._gitp(self.wt[self.parent], "merge", "--ff-only", f"origin/{self.branch}")
        if p.returncode:
            raise Stop(f"{self.wt[self.parent]}를 origin/{self.branch}에 맞추지 못했다. 직접 고친 것이 있는지 확인한다: {p.stderr.strip()[-300:]}")

    def prepare_child(self, t: dict) -> None:
        key = t["key"]
        self.wt[key] = self.worktree(key, f"origin/{self.branch}", {"summary": t["summary"]})
        ctx = self.ctx(key)
        patch = {k: v for k, v in (("baseBranch", self.branch), ("landingBranch", self.base)) if ctx.get(k) != v}
        if not ctx.get("level"):
            risks = risk_signals(cli._all_comments(self.jira, key))
            if risks is None:
                raise Stop(f"{key}: 등급 라벨은 있는데 위험 신호를 적은 코멘트가 없다. Jira에 `## SDLC Level` 제목과 "
                           "`- 위험 신호: 없음`(있으면 번호) 줄이 든 코멘트를 남긴 뒤 다시 실행한다", 2, "error", "level_unconfirmed")
            patch.update(level=t["level"], riskSignals=risks)
        if patch:
            self.patch(key, patch)

    def refine(self, t: dict) -> None:
        """실행 전에 질문을 모아 Jira에 올린다. 실패해도 계획 단계가 다시 묻는다."""
        ctx = self.ctx(t["key"])
        if ctx["level"] == "L1" or ctx.get("refinedAt") or ctx.get("questions") or "approach" in ctx["completedSteps"] or self.over_budget():
            return
        self.say(f"\n▶ {t['key']} 질문 모으기")
        exe = os.environ.get("CLAUDE_BIN") or "claude"
        cmd = [os.environ.get("NODE_BIN") or "node", exe] if exe.endswith(".js") else [shutil.which(exe) or exe]
        cmd += ["-p", f"/jira-task refine {t['key']}", "--permission-mode", self.opt["permission_mode"], "--allowedTools", "Skill,Agent,Bash",
                "--output-format", "json", "--max-budget-usd", str(self.opt["budget"])]
        env = {**os.environ, "JIRA_TASK_HEADLESS": "1", "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0"}
        self.child = subprocess.Popen(cmd, cwd=self.wt[t["key"]], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        out = self.child.communicate()[0]
        self.child = None
        try:
            self.cost += float(json.loads(out).get("total_cost_usd") or 0)
        except (ValueError, AttributeError):
            pass
        n = len(run.open_questions(self.ctx(t["key"])))
        if not self.ctx(t["key"]).get("refinedAt"):
            self.say("  ⚠ 질문을 모으지 못했다. 계획 단계에서 다시 묻는다")
        elif n:
            self.say(f"  질문 {n}건을 Jira에 올렸다")

    def begin_task(self, t: dict) -> None:
        """Jira 담당자·상태와 시작 기록. 등급은 이미 확정돼 있어 LLM이 필요 없다."""
        key = t["key"]
        if "start" in self.ctx(key)["completedSteps"]:
            return
        if gate.prior_prs(key)["reopened"]:
            raise TaskFailed("start", f"재오픈된 이슈다. 대화 세션에서 /jira-task start {key}로 원인을 기록한 뒤 다시 실행한다")
        status = "-"
        try:
            cli.cmd_assign(self.jira, [key], {})
            to = next((x for x in cli.cmd_transitions(self.jira, [key], {}) if re.search(r"in progress|진행 ?중", f"{x['name']} {x['to']}", re.I)), None)
            if to:
                status = cli.cmd_transition(self.jira, [key, to["id"]], {})["status"]
        except cli.JiraError as e:
            self.say(f"  ⚠ 담당자나 상태를 바꾸지 못했다: {e}")
        cli.cmd_comment(self.jira, [key, f"## Start Work\n브랜치 `feature/{key}`에서 개발을 시작했습니다. "
                                         f"검증을 통과하면 통합 브랜치 `{self.branch}`에 합칩니다."], {})
        issue = cli.cmd_get(self.jira, [key], {"fields": "subtasks,issuelinks"})
        self.patch(key, {"cachedIssue": {**issue, "fetchedAt": upd._now_utc_iso()}}, "start", status)

    # ---- 하위작업 하나

    def over_budget(self) -> bool:
        return self.opt["total_budget"] is not None and self.cost >= self.opt["total_budget"]

    def run_task(self, key: str) -> dict:
        """auto-claude.js를 한 번 실행하고 finished 이벤트를 돌려준다."""
        cmd = [os.environ.get("NODE_BIN") or "node", str(RUNNER), key, "--once", "--json", "--interval", str(self.opt["interval"]),
               "--budget", str(self.opt["budget"]), "--permission-mode", self.opt["permission_mode"]]
        self.child = subprocess.Popen(cmd, cwd=self.wt[key], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        last = {}
        for line in self.child.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "finished":
                last = e
            data = {k: v for k, v in e.items() if k not in ("schemaVersion", "type", "taskId", "timestamp")}
            self.emit("task_finished" if e.get("type") == "finished" else e.get("type"), key, **data)
        code = self.child.wait()
        self.child = None
        self.cost += float(last.get("totalCostUsd") or 0)
        return last or {"outcome": "error", "error": "no_result", "message": f"실행기가 결과 없이 끝났다 (exit {code})"}

    def step(self, t: dict) -> None:
        """실행할 수 있는 하위작업 하나를 한 단계 진행한다. 결과는 t["state"]에 남는다."""
        key, root = t["key"], self.wt[t["key"]]
        ctx = self.ctx(key)
        if ctx.get("loopConflict") and not self.resolved(t):
            self.wait(t, "conflict", f"통합 브랜치와 충돌: {', '.join(ctx['loopConflict']['files'])}")
            return
        if run.open_questions(ctx) and not self.answered(t):
            self.wait(t, "answers", "답을 기다리는 질문이 있다")
            return
        if ctx.get("loopReady") and ctx["loopReady"] == self.sha("HEAD", root):
            self.integrate(t)
            return
        if self.over_budget():
            raise Stop(f"전체 비용 상한(${self.opt['total_budget']})에 닿아 새 실행을 시작하지 않는다", 0, "waiting", "total_budget")
        self.say(f"\n━━ {key} {t['summary']} ({ctx['level']})")
        self.begin_task(t)
        s = run.sync_base(key, root / ".jira-context.json", self.branch, None)
        if s["status"] == "already_running":
            self.wait(t, "time", s["reason"])
            return
        if s["status"] not in ("synced", "skipped"):
            raise TaskFailed("sync-base", s.get("reason") or s["status"])
        before = (self.sha("HEAD", root), self.ctx(key)["completedSteps"])
        r = self.run_task(key)
        self.handle(t, r, before != (self.sha("HEAD", root), self.ctx(key)["completedSteps"]))

    def handle(self, t: dict, r: dict, progressed: bool) -> None:
        key, outcome = t["key"], r.get("outcome")
        if outcome == "interrupted":
            raise KeyboardInterrupt
        if outcome == "done":
            t["retries"] = 0
            self.patch(key, {"loopReady": self.sha("HEAD", self.wt[key])})
            self.integrate(t)
        elif outcome == "waiting" and r.get("signal") == "retry" and r.get("retryAt"):
            # 사용량 한도와 서버 오류는 다른 작업에도 해당하므로 전체가 기다린다
            t["retries"] = 0 if progressed else t.get("retries", 0) + (1 if r.get("totalCostUsd") else 0)
            if t["retries"] >= MAX_RETRY:
                raise TaskFailed(r.get("failedStage") or "retry", f"진행 없이 {MAX_RETRY}번 끊겼다: {r.get('reason')}")
            if progressed:
                self.paused_since, self.backoff = None, 0
            else:
                self.backoff += 1
            at = datetime.datetime.fromisoformat(r["retryAt"].replace("Z", "+00:00")).timestamp()
            self.pause(max(at, time.time() + min(self.opt["interval"] * 2 ** self.backoff, max(MAX_BACKOFF, self.opt["interval"]))), r.get("reason"))
        elif outcome == "waiting":
            sig = {"answers": "answers", "approval": "approval"}.get(r.get("signal"), "time")
            t["artifacts"] = r.get("artifacts") or ["plan"]
            self.wait(t, sig, r.get("reason") or r.get("status"))
        else:
            raise TaskFailed(r.get("failedStage") or r.get("error") or r.get("status") or "unknown",
                             r.get("reason") or r.get("message") or r.get("status") or "원인을 알 수 없다", r.get("status") == "handed_over")

    def wait(self, t: dict, sig: str, why: str | None) -> None:
        t.update(state="waiting", signal=sig, why=why)
        if sig == "time":
            t["at"] = time.time() + self.opt["interval"]

    def pause(self, at: float, why: str | None) -> None:
        since = self.paused_since = self.paused_since or time.time()
        when = datetime.datetime.fromtimestamp(at).strftime("%m-%d %H:%M")
        if self.opt["once"] or at > since + self.opt["wait_hours"] * 3600:
            raise Stop(f"{when} 이후 같은 명령으로 이어 간다: {why}", 0, "waiting", "retry")
        self.say(f"… {when}에 다시 실행한다: {why}")
        self.emit("waiting", signal="retry", retryAt=datetime.datetime.fromtimestamp(at, datetime.timezone.utc).isoformat(), reason=why)
        time.sleep(max(0, at - time.time()))

    # ---- 통합 브랜치

    def integrate(self, t: dict) -> None:
        """검증을 마친 하위작업을 통합 브랜치에 합친다."""
        key, root, branch = t["key"], self.wt[t["key"]], f"feature/{t['key']}"
        lock = run.lock_path(root)
        token, _ = run.acquire(lock, key, os.getpid(), False, [lock.parent / "logs" / "HEAD"])
        if not token:
            self.wait(t, "time", "다른 실행이 이 worktree를 쓰고 있다")
            return
        try:
            if run._git(root, "status", "--porcelain", "--untracked-files=no"):
                raise TaskFailed("integrate", f"커밋하지 않은 변경이 있다: {root}")
            self.fetch(self.branch, branch)
            head = self.sha("HEAD", root)
            if head != self.sha(f"origin/{branch}"):
                raise TaskFailed("integrate", f"{branch}의 로컬과 원격이 다르다. 검증한 커밋이 어느 쪽인지 확인하고 맞춘다")
            with cwd(root):
                pr = gate.pr_state(key)
            if pr["state"] not in ("draft", "ready"):
                raise TaskFailed("integrate", f"열린 PR이 없다 (상태: {pr['state']})")
            if pr["fixRequests"]:
                t["fixes"] = t.get("fixes", 0) + 1
                if t["fixes"] > MAX_RETRY:
                    raise TaskFailed("integrate", f"수정 요청을 {MAX_RETRY}번 처리했지만 남아 있다: {pr['url']}")
                self.patch(key, {"loopReady": None})   # 다음 실행이 요청을 읽어 고친다
                return
            if pr["base"] != self.branch:
                p = gate._run(["gh", "pr", "edit", str(pr["number"]), "--base", self.branch], str(root))
                if p.returncode:
                    raise TaskFailed("integrate", f"PR base를 {self.branch}로 바꾸지 못했다: {p.stderr.strip()[-200:]}")
            if not ancestor(root, self.tip, head):
                self.restack(t, head)
                return
            p = run._gitp(root, "push", "origin", f"{head}:refs/heads/{self.branch}")
            if p.returncode:
                raise Stop(f"통합 브랜치에 push하지 못했다. 브랜치 보호 규칙을 확인한다: {p.stderr.strip()[-300:]}")
            self.patch(key, {"loopReady": None, "integrated": {"sha": head, "at": upd._now_utc_iso(), "pr": pr["number"], "url": pr["url"]}})
        finally:
            run.release(lock, token)
        t["state"] = "integrated"
        self.fetch(self.branch)
        self.follow()
        self.say(f"✅ {key}를 {self.branch}에 합쳤다 ({head[:7]}) — {pr['url']}")
        self.emit("task_integrated", key, sha=head, branch=self.branch, prUrl=pr["url"])

    def restack(self, t: dict, head: str) -> None:
        """먼저 합쳐진 작업 위로 옮기고 다시 검증하게 한다. 부르는 쪽이 worktree 잠금을 잡고 있다."""
        key, root, branch, onto = t["key"], self.wt[t["key"]], f"feature/{t['key']}", self.tip
        p = run._gitp(root, "rebase", onto)
        if p.returncode:
            files = run._git(root, "-c", "core.quotepath=off", "diff", "--name-only", "--diff-filter=U").splitlines()
            run._gitp(root, "rebase", "--abort")
            if not files:
                raise TaskFailed("integrate", f"통합 브랜치 위로 옮기지 못했다: {p.stderr.strip()[-300:]}")
            self.patch(key, {"loopReady": None, "loopConflict": {"head": head, "onto": onto, "files": files}})
            self.wait(t, "conflict", f"통합 브랜치와 충돌: {', '.join(files)}")
            listed = "\n".join(f"- `{f}`" for f in files)
            self.comment(key, f"## Merge Conflict\n먼저 합쳐진 작업과 충돌해 멈췄습니다. 사람이 풀어야 이어서 진행합니다.\n\n{listed}\n\n"
                              f"worktree `{root.as_posix()}`에서 `git rebase origin/{self.branch}`로 충돌을 풀고 `git push --force-with-lease`까지 하면 "
                              "실행기가 다시 검증한 뒤 합칩니다.")
            return
        p = run._gitp(root, "push", f"--force-with-lease={branch}:{head}", "origin", f"HEAD:refs/heads/{branch}")
        if p.returncode:
            run._gitp(root, "reset", "--keep", head)
            raise TaskFailed("integrate", f"옮긴 브랜치를 push하지 못했다: {p.stderr.strip()[-300:]}")
        self.unverify(key, head)
        self.say(f"↻ {key}: 먼저 합쳐진 작업 위로 옮겼다. 다시 검증한다")
        self.emit("task_restacked", key, onto=onto)

    def unverify(self, key: str, old: str) -> None:
        """코드가 바뀌었으므로 검증 기록을 지우고, 새 SHA의 테스트·껍데기 커밋을 다시 적는다."""
        root = self.wt[key]
        tw = dict(self.ctx(key).get("testWrite") or {})
        new = dict(reversed(x.split("\0", 1)) for x in run._git(root, "log", "--format=%h%x00%s", f"origin/{self.branch}..HEAD").splitlines())
        for k in ("commit", "stubCommit"):
            if tw.get(k) and (sha := new.get(run._git(root, "log", "-1", "--format=%s", tw[k]))):
                tw[k] = sha
        self.patch(key, {"loopReady": None, "loopConflict": None, "verifyResult": None, **({"testWrite": tw} if tw else {})}, remove=["verify"])

    # ---- 재개 신호

    def comment(self, key: str, text: str) -> None:
        try:
            cli.cmd_comment(self.jira, [key, text], {})
        except (cli.JiraError, SystemExit) as e:
            self.say(f"  ⚠ {key}에 코멘트를 남기지 못했다: {e}")

    def answered(self, t: dict) -> bool:
        key = t["key"]
        try:
            out = cli.cmd_answers(self.jira, ["pull", key], {"ctx": str(self.wt[key] / ".jira-context.json")})
        except (cli.JiraError, SystemExit) as e:
            self.say(f"  ⚠ {key}의 답을 읽지 못했다: {e}")
            return False
        for g in out["ignored"]:
            if g["url"] not in self.told:
                self.told.add(g["url"])
                self.say(f"  ⚠ {key}에 반영하지 않은 답: {g['reason']} — {g['url']}")
                self.emit("answer_ignored", key, reason=g["reason"], url=g["url"], openQuestions=out["open"])
        # 아직 Jira에 올리지 않은 질문은 실행해야 올라간다
        return out["all_answered"] or any(not q.get("commentUrl") for q in run.open_questions(self.ctx(key)))

    def resolved(self, t: dict) -> bool:
        """사람이 충돌을 풀었는지. 풀었으면 검증을 다시 하게 한다."""
        key, root = t["key"], self.wt[t["key"]]
        c, head = self.ctx(key)["loopConflict"], self.sha("HEAD", root)
        if (head == c["head"] or run._git(root, "branch", "--show-current") != f"feature/{key}" or not ancestor(root, c["onto"], head)
                or run._git(root, "status", "--porcelain", "--untracked-files=no")):
            return False
        self.fetch(self.branch, f"feature/{key}")
        if self.sha(f"origin/feature/{key}") != head:
            return False
        self.unverify(key, c["head"])
        return True

    def signaled(self, t: dict) -> bool:
        if t["signal"] == "answers":
            return self.answered(t)
        if t["signal"] == "conflict":
            return self.resolved(t)
        if t["signal"] == "approval":
            return all(subprocess.run([sys.executable, str(HERE / "sdlc-gate.py"), "check", t["key"], a], cwd=self.wt[t["key"]],
                                      capture_output=True).returncode == 0 for a in t["artifacts"])
        return time.time() >= t["at"]

    # ---- 마무리

    def final_pr(self) -> dict | None:
        with cwd(self.root):
            pr = gate.fetch_pr(self.branch)
        return pr if pr and pr.get("baseRefName") == self.base else None

    def finalize(self, tasks: list[dict]) -> dict:
        """통합 브랜치를 기본 브랜치 최신 위에서 검사하고 최종 PR을 만든다."""
        root = self.wt[self.parent]
        self.fetch(self.base, self.branch)
        pr = self.final_pr()
        if pr and (self.ctx(self.parent).get("finalized") or {}).get("head") == self.tip:
            return pr
        before = self.tip
        if not ancestor(root, f"origin/{self.base}", before):
            p = run._gitp(root, "rebase", f"origin/{self.base}")
            if p.returncode:
                files = run._git(root, "-c", "core.quotepath=off", "diff", "--name-only", "--diff-filter=U")
                run._gitp(root, "rebase", "--abort")
                raise Stop(f"통합 브랜치가 {self.base}와 충돌한다: {', '.join(files.split()) or p.stderr.strip()[-200:]}\n"
                           f"{root}에서 `git rebase origin/{self.base}`로 풀고 `git push --force-with-lease origin HEAD:{self.branch}`를 한 뒤 다시 실행한다")
            p = run._gitp(root, "push", f"--force-with-lease={self.branch}:{before}", "origin", f"HEAD:refs/heads/{self.branch}")
            if p.returncode:
                run._gitp(root, "reset", "--keep", before)
                raise Stop(f"통합 브랜치를 push하지 못했다: {p.stderr.strip()[-300:]}")
            self.fetch(self.branch)
        if any((self.ctx(t["key"]).get("integrated") or {}).get("sha") == self.tip for t in tasks):
            code, result = 0, "마지막 하위작업의 검증에서 같은 코드로 전체 검사를 통과했다"
        else:
            self.say("\n▶ 통합 브랜치 전체 검사")
            code, out = checks.run(root, CHECK_TIMEOUT)
            result = {0: f"통과: `{out.get('command')}`", 2: "AGENTS.md에 검사 명령이 없어 실행하지 못했다"}.get(
                code, f"통과하지 못했다: `{out.get('command')}`\n\n```text\n{out.get('outputTail') or ''}\n```")
        url = self.write_pr(pr, tasks, result)
        if code in (1, 3):
            raise Stop(f"통합 브랜치의 전체 검사를 통과하지 못했다. {root}에 의존성이 설치돼 있는지부터 확인한다\n최종 PR: {url}\n{(out.get('outputTail') or '')[-1500:]}")
        self.patch(self.parent, {"finalized": {"head": self.tip}})
        return self.final_pr() or {"url": url}

    def pr_body(self, tasks: list[dict], result: str) -> str:
        rows, todo = [], []
        for t in tasks:
            ctx = self.ctx(t["key"])
            v, i = ctx.get("verifyResult") or {}, ctx.get("integrated") or {}
            rows.append(f"{len(rows) + 1}. #{i.get('pr')} {t['key']} {t['summary']} ({ctx.get('level')}) — 수용 조건 {v.get('acTotal', '?')}건 중 "
                        f"충족 {v.get('acMet', '?')}, 미확인 {v.get('acUnverified', '?')}")
            f = self.wt[self.parent] / "work" / t["key"] / "evidence" / "verification.md"
            if f.is_file():
                todo += [f"- {t['key']}: {x}" for x in manual_checks(f.read_text(encoding="utf-8"))]
        command = checks.find_command((self.wt[self.parent] / "AGENTS.md").read_text(encoding="utf-8")) if (self.wt[self.parent] / "AGENTS.md").is_file() else None
        if command and checks.base_command(self.wt[self.parent], command[0]):
            todo.insert(0, f"- 이 PR이 AGENTS.md의 검사 명령을 바꾼다: `{command[0]}`")
        return "\n".join([
            "## 작업", "", f"- 이슈: [{self.parent}]({self.jira.base}/browse/{self.parent})", f"- 하위작업 {len(tasks)}건을 의존 순서대로 합쳤다. 사람의 리뷰는 아직 받지 않았다.", "",
            "## 변경 내용", "", "아래 PR을 순서대로 읽으면 작업 단위로 나눠 볼 수 있다.", "", *rows, "",
            "## 검증", "", f"- 통합 브랜치 전체 검사: {result}", "",
            "직접 확인할 것:", "", *(todo or ["- 없음"]), ""])

    def write_pr(self, pr: dict | None, tasks: list[dict], result: str) -> str:
        fd, name = tempfile.mkstemp(suffix=".md")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(self.pr_body(tasks, result))
            if pr:
                args = ["pr", "edit", str(pr["number"]), "--body-file", name]
            else:
                args = ["pr", "create", "--draft", "--base", self.base, "--head", self.branch, "--title", f"{self.parent} {self.summary}", "--body-file", name]
            p = gate._run(["gh", *args], str(self.root))
        finally:
            os.unlink(name)
        if p.returncode:
            raise Stop(f"최종 PR을 만들거나 고치지 못했다: {p.stderr.strip()[-300:]}")
        return pr["url"] if pr else p.stdout.strip().splitlines()[-1]

    def complete(self, t: dict, pr: dict) -> bool:
        """최종 PR이 머지된 하위작업을 Jira 완료로 옮긴다."""
        key, i = t["key"], self.ctx(t["key"])["integrated"]
        try:
            to = None if t["done"] else next((x for x in cli.cmd_transitions(self.jira, [key], {})
                       if any(re.fullmatch(r"done|closed|resolved|완료(됨)?|해결됨|종료", str(x[f] or "").strip(), re.I) for f in ("to", "name"))), None)
            if not to and not t["done"]:
                raise SystemExit("완료로 가는 전이가 없다")
            status = cli.cmd_transition(self.jira, [key, to["id"]], {})["status"] if to else "-"
        except (cli.JiraError, SystemExit) as e:
            self.say(f"⚠ {key}를 완료로 옮기지 못했다: {e}")
            return False
        self.comment(key, f"## Task Completed\n- PR: {i['url']}\n- 최종 PR: {pr['url']} (머지됨)\n- 머지 커밋: {(pr.get('mergeCommit') or {}).get('oid')}")
        self.patch(key, {}, "done", status)
        self.say(f"✅ {key} 완료")
        self.emit("task_done", key, status=status)
        return True

    # ---- 전체 흐름

    def main(self) -> dict:
        self.setup()
        issue = cli.cmd_get(self.jira, [self.parent], {})
        self.summary = issue["summary"]
        issues = self.load_issues()
        if not issues:
            raise Stop(f"{self.parent}에 하위작업이 없다. 단일 작업이면 jira-auto를 쓴다", 2, "error", "no_subtasks")
        order, errors = plan(issues)
        if errors:
            raise Stop("시작할 수 없다:\n" + "\n".join(f"- {e}" for e in errors), 2, "error", "not_ready")
        # PR이 머지되면 Jira 자동화가 이슈를 먼저 닫기도 한다. 합쳐졌지만 최종 PR이 머지되지 않은 작업은 계속 다룬다
        order = [i for i in issues if i["done"] and self.merging(i["key"])] + order
        if not order:
            self.say(f"✅ {self.parent}의 하위작업이 모두 끝나 있다")
            return {"outcome": "done", "exitCode": 0, "tasks": []}
        self.prepare_parent()
        lock = run.lock_path(self.wt[self.parent])
        token, _ = run.acquire(lock, self.parent, os.getpid(), False, [])
        if not token:
            raise Stop(f"{self.parent}를 이미 실행하고 있다", 2, "error", "already_running")
        try:
            return self.drive(order)
        finally:
            run.release(lock, token)

    def drive(self, tasks: list[dict]) -> dict:
        pr = self.final_pr()
        if pr and pr["state"] != "OPEN":
            return self.after_merge(tasks, pr)
        self.prepare_branch()
        for t in tasks:
            self.prepare_child(t)
            t["state"] = "integrated" if self.ctx(t["key"]).get("integrated") else "todo"
        self.say(f"🔁 {self.parent} {self.summary} — 하위작업 {len(tasks)}건을 {self.branch}에 차례로 합친다 (experimental)")
        for n, t in enumerate(tasks, 1):
            after = [k for k, done in t["blockers"].items() if not done]
            self.say(f"  {n}. {t['key']} {t['summary']} ({t['level']}){' ← ' + ', '.join(after) if after else ''}{' ✓' if t['state'] == 'integrated' else ''}")
        self.emit("started", branch=self.branch, baseBranch=self.base, worktree=self.wt[self.parent].as_posix(),
                  tasks=[{"taskId": t["key"], "level": t["level"], "blockedBy": [k for k, d in t["blockers"].items() if not d], "state": t["state"]} for t in tasks])
        for t in tasks:
            if t["state"] == "todo":
                self.refine(t)
        self.work(tasks)
        if any(t["state"] != "integrated" for t in tasks):
            failed = any(t["state"] == "failed" for t in tasks)
            return self.report(tasks, "needs_human" if failed else "waiting", 1 if failed else 0)
        pr = self.finalize(tasks)
        self.say(f"\n✅ 하위작업 {len(tasks)}건을 모두 합쳤다. 최종 PR을 확인하고 리뷰를 요청한다: {pr['url']}\n"
                 "고칠 것은 이 부모 아래에 하위작업으로 추가하고 같은 명령을 다시 실행한다. 머지한 뒤에도 다시 실행하면 하위작업을 완료로 옮긴다.")
        return self.report(tasks, "done", 0, pr["url"], quiet=True)

    def work(self, tasks: list[dict]) -> None:
        by = {t["key"]: t for t in tasks}
        since = None
        while True:
            ready = next((t for t in tasks if t["state"] == "todo"
                          and all(by[k]["state"] == "integrated" if k in by else done for k, done in t["blockers"].items())), None)
            if ready:
                since = None
                try:
                    self.step(ready)
                    if ready["state"] == "integrated":
                        self.last_fail = self.paused_since = None
                        self.backoff = 0
                except (TaskFailed, gate.GateError, run.RunError, upd.ContextError, cli.JiraError) as e:
                    self.fail(ready, e if isinstance(e, TaskFailed) else TaskFailed(type(e).__name__, str(e)))
                if ready["state"] == "waiting":
                    self.say(f"⏸ {ready['key']}: {ready['why']}")
                continue
            waiting = [t for t in tasks if t["state"] == "waiting"]
            if not waiting or self.opt["once"]:
                return
            if since is None:
                since = time.time()
                self.say(f"\n… {', '.join(t['key'] for t in waiting)}의 신호를 기다린다 ({self.opt['interval']}초 간격). Ctrl+C로 끝내도 같은 명령으로 이어 간다")
                self.emit("waiting", signal="tasks", tasks=self.states(waiting), intervalSec=self.opt["interval"])
            if time.time() >= since + self.opt["wait_hours"] * 3600:
                self.say(f"⏸ {self.opt['wait_hours']}시간 동안 신호가 없어 끝낸다. 같은 명령으로 이어 간다")
                return
            time.sleep(self.opt["interval"])
            for t in waiting:
                if self.signaled(t):
                    t["state"] = "todo"
                    self.emit("resumed", t["key"], signal=t["signal"])

    def fail(self, t: dict, e: "TaskFailed") -> None:
        t.update(state="failed", why=str(e))
        self.say(f"⛔ {t['key']} 중단 ({e.stage}): {e}")
        self.emit("task_failed", t["key"], stage=e.stage, reason=str(e))
        if e.chosen:
            return
        if self.last_fail and self.last_fail[1] == e.stage and self.last_fail[0] != t["key"]:
            raise Stop(f"서로 다른 작업이 같은 단계({e.stage})에서 연속으로 실패해 전체를 멈춘다. 환경 문제인지 확인한다: {e}")
        self.last_fail = (t["key"], e.stage)

    def states(self, tasks: list[dict]) -> list[dict]:
        out = []
        for t in tasks:
            ctx = self.ctx(t["key"])
            out.append({"taskId": t["key"], "state": t["state"], "signal": t.get("signal") if t["state"] == "waiting" else None,
                        "reason": t.get("why") if t["state"] in ("waiting", "failed") else None,
                        "prUrl": (ctx.get("integrated") or {}).get("url"),
                        "questions": [{"id": q["id"], "text": q["text"], "commentUrl": q.get("commentUrl")} for q in run.open_questions(ctx)]})
        return out

    def report(self, tasks: list[dict], outcome: str, code: int, url: str | None = None, quiet: bool = False) -> dict:
        states = self.states(tasks)
        if not quiet:
            mark = {"integrated": "✅ 합침", "waiting": "⏸ 대기", "failed": "⛔ 중단", "todo": "· 시작 전"}
            self.say(f"\n🔁 {self.parent} 진행 상태")
            for s in states:
                self.say(f"  {mark[s['state']]}  {s['taskId']}{' — ' + s['reason'] if s['reason'] else ''}")
                for q in s["questions"]:
                    self.say(f"      {q['id']}. {q['text']}{' — ' + q['commentUrl'] if q['commentUrl'] else ''}")
            self.say("같은 명령으로 이어 간다.")
        return {"outcome": outcome, "exitCode": code, "tasks": states, "prUrl": url}

    def after_merge(self, tasks: list[dict], pr: dict) -> dict:
        if pr["state"] != "MERGED":
            raise Stop(f"최종 PR이 머지되지 않고 닫혔다: {pr['url']}")
        left, ok = [], True
        for t in tasks:
            path = Path(self.known.get(t["key"]) or self.wt_base / t["key"])
            i = run.read_ctx(path / ".jira-context.json").get("integrated") if (path / ".jira-context.json").is_file() else None
            if not i or i["at"] > (pr.get("mergedAt") or ""):
                left.append(t["key"])
                continue
            self.wt[t["key"]] = path
            ok = self.complete(t, pr) and ok
        if left:
            raise Stop(f"최종 PR이 이미 머지돼 통합 브랜치에 더 합칠 수 없다: {pr['url']}\n남은 하위작업은 jira-auto로 따로 실행한다: {', '.join(left)}", 1)
        return {"outcome": "done" if ok else "needs_human", "exitCode": 0 if ok else 1, "tasks": [], "prUrl": pr["url"]}


class TaskFailed(Exception):
    """하위작업 하나의 실패. chosen이면 사람이 직접 보기로 한 것이라 환경 문제로 세지 않는다."""

    def __init__(self, stage: str, message: str, chosen: bool = False):
        super().__init__(message)
        self.stage, self.chosen = stage, chosen


def parse_args(argv: list[str]) -> tuple[str, dict]:
    opt = {"once": False, "json": False, "interval": 120.0, "wait_hours": 12.0, "budget": 20.0, "total_budget": None, "permission_mode": "acceptEdits"}
    key, args = None, list(argv)
    while args:
        a = args.pop(0)
        name = a[2:].replace("-", "_")
        if a in ("--once", "--json"):
            opt[name] = True
        elif a in ("--interval", "--wait-hours", "--budget", "--total-budget"):
            try:
                opt[name] = float(args.pop(0))
            except (IndexError, ValueError):
                raise Stop(f"{a}은 숫자다", 2, "error", "invalid_arguments")
            if not opt[name] >= 0:
                raise Stop(f"{a}은 0 이상이다", 2, "error", "invalid_arguments")
        elif a == "--permission-mode" and args:
            opt[name] = args.pop(0)
        elif a.startswith("-"):
            raise Stop(f"알 수 없는 옵션: {a}", 2, "error", "invalid_arguments")
        elif key:
            raise Stop(f"부모 키는 하나만 받는다: {key}, {a}", 2, "error", "invalid_arguments")
        else:
            key = a
    if not key or not re.fullmatch(r"[A-Z][A-Z0-9_]*-\d+", key):
        raise Stop("부모 이슈 키를 인자로 넘긴다 (예: PROJ-100)", 2, "error", "invalid_arguments")
    return key, opt


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    os.environ["JIRA_TASK_HEADLESS"] = "1"
    loop = Loop("", {"json": "--json" in argv})
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        key, opt = parse_args(argv)
        loop = Loop(key, opt)
        result = loop.main()
    except KeyboardInterrupt:
        if loop.child:
            loop.child.terminate()
            loop.child.wait()
        result = {"outcome": "interrupted", "exitCode": 130}
    except Stop as e:
        print(f"{'⏸' if e.outcome == 'waiting' else '❌'} {e}", file=sys.stderr)
        result = {"outcome": e.outcome, "exitCode": e.code, "error": e.error, "message": str(e)}
    except (gate.GateError, run.RunError, upd.ContextError, cli.JiraError, OSError, SystemExit) as e:
        print(f"❌ {e}", file=sys.stderr)
        result = {"outcome": "error", "exitCode": 1, "error": "internal_error", "message": str(e)}
    if loop.cost:
        loop.say(f"비용 ${loop.cost:.2f}")
    loop.emit("finished", **result, totalCostUsd=loop.cost)
    return result["exitCode"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
