#!/usr/bin/env python3
"""test-failure-check.py — test-write가 커밋할 테스트의 실패가 올바른 이유인지 판정한다 (v0.89.0+).

실패 원인을 LLM이 표만 보고 판단하면 시드 SQL 오류 같은 환경 실패를 「올바른 실패」로 커밋하고,
테스트를 고칠 수 없는 구현 세션이 멈춘다. 언어를 모른다 — 테스트 러너의 JUnit XML 보고서에서
실패·오류마다 아래 표지 중 하나가 있는지 본다.
    - 껍데기 표지: 미구현 예외의 "not implemented" (NotImplementedError 등 이름 포함)
    - 단언 표지: ASSERT_MARKERS(주요 러너의 단언 실패) + AGENTS.md "## 프로젝트 정보"의
      `- 단언 실패 표지: `<정규식>`, `<정규식>`` 줄 (프로젝트가 덧붙인다)
표지는 실패의 type·message 속성과 본문 첫 줄에서만 찾는다 — 본문의 코드 발췌·스택은 보지 않는다.

Usage (작업 worktree에서 실행):
    python3 test-failure-check.py <report.xml>... [--guards-only] --tests <테스트 파일>...
    --guards-only  이번에 쓴 것이 지금도 통과해야 하는 회귀 방지 테스트뿐일 때. 없으면 실패 0건은 exit 3이다

Output: JSON 한 줄 {ok, total, failed, bad: [{test, head}], error?}
Exit:   0 모든 실패가 올바른 이유 — --tests 파일의 내용 해시를 git 디렉터리 test-failure-check.json에
          남긴다. guard-task-commands.js가 test-writer의 커밋에서 테스트 파일마다 대조한다
        1 올바른 이유가 아닌 실패가 있다
        2 보고서를 읽을 수 없거나, 실행된 테스트가 없거나, 보고서가 테스트 파일보다 오래됐다
        3 실패한 테스트가 하나도 없다 (구현 전이므로 새 동작의 테스트는 실패해야 한다)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RECORD_NAME = "test-failure-check.json"
STUB_MARKER = r"not[ _]?implemented"
# vitest·chai·node·pytest(AssertionError), JUnit 5·AssertJ(AssertionFailedError), JUnit 4(ComparisonFailure),
# jest(expect(received)…), Rust(assertion failed / assertion `left == right` failed)
ASSERT_MARKERS = [r"AssertionError", r"AssertionFailedError", r"ComparisonFailure", r"expect\(", r"assertion\b.*\bfailed"]


def project_markers(root: Path) -> list[str]:
    agents = root / "AGENTS.md"
    if not agents.is_file():
        return []
    text = agents.read_text(encoding="utf-8")
    info = re.search(r"^##[ \t]+프로젝트 정보[ \t]*$(.*?)(?=^##[ \t]|\Z)", text, re.M | re.S)
    m = re.search(r"^[ \t]*[-*][ \t]*단언 실패 표지[^:\n]*:[ \t]*(.+)$", info.group(1) if info else "", re.M)
    return re.findall(r"`([^`\n]+)`", m.group(1)) if m else []


def judge(reports: list[str], markers: list[str]) -> dict:
    pattern = re.compile("|".join(f"(?:{p})" for p in [STUB_MARKER, *markers]), re.I)
    total, bad, failed = 0, [], 0
    for report in reports:
        try:
            root = ET.parse(report).getroot()
        except (OSError, ET.ParseError) as e:
            return {"ok": False, "error": f"보고서를 읽을 수 없다: {report} ({e})"}
        for parent in root.iter():
            tag = parent.tag.rsplit("}", 1)[-1]
            total += tag == "testcase"
            for child in parent:
                if child.tag.rsplit("}", 1)[-1] not in ("failure", "error"):
                    continue
                failed += 1
                first = next((x.strip() for x in (child.text or "").splitlines() if x.strip()), "")
                head = " ".join(x for x in (child.get("type", ""), child.get("message", ""), first) if x)
                if not pattern.search(head):
                    name = ".".join(x for x in (parent.get("classname"), parent.get("name")) if x) or tag
                    bad.append({"test": name, "head": head[:200]})
    if total == 0:
        return {"ok": False, "error": "보고서에 실행된 테스트가 없다 — 테스트 파일이 로드되지 않았을 수 있다"}
    return {"ok": not bad, "total": total, "failed": failed, "bad": bad}


def stale(reports: list[str], tests: list[str]) -> dict | None:
    """테스트를 고친 뒤 다시 돌리지 않은 보고서면 오류. 파일이 없는 경우는 뒤의 판정이 알린다."""
    files = [Path(t) for t in tests if Path(t).is_file()]
    for r in (Path(x) for x in reports):
        newer = next((t for t in files if r.is_file() and t.stat().st_mtime > r.stat().st_mtime), None)
        if newer:
            return {"ok": False, "error": f"보고서 {r}가 테스트 파일 {newer}보다 오래됐다. 테스트를 다시 실행한다"}
    return None


def record(tests: list[str]) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout.strip()

    top = Path(git("rev-parse", "--show-toplevel"))
    files = {Path(t).resolve().relative_to(top.resolve()).as_posix(): git("hash-object", "--", t) for t in tests}
    (Path(git("rev-parse", "--absolute-git-dir")) / RECORD_NAME).write_text(json.dumps({"files": files}), encoding="utf-8")


def main(argv: list[str]) -> int:
    if "--tests" not in argv:
        print(json.dumps({"ok": False, "error": "--tests <테스트 파일...>이 필요하다"}, ensure_ascii=False))
        return 2
    i = argv.index("--tests")
    guards_only = "--guards-only" in argv
    reports, tests = [a for a in argv[:i] if a != "--guards-only"], [a for a in argv[i + 1:] if a != "--guards-only"]
    out = stale(reports, tests) or judge(reports, ASSERT_MARKERS + project_markers(Path(".")))
    if out.get("ok") and not out["failed"] and not guards_only:
        out = {**out, "ok": False, "noFailure": "실패한 테스트가 없다. 새 동작의 테스트가 실행됐는지 확인한다. "
                                                "회귀 방지 테스트만 썼으면 --guards-only를 붙인다"}
    if out.get("ok"):
        try:
            record(tests)
        except (subprocess.CalledProcessError, ValueError) as e:
            out = {"ok": False, "error": f"판정 기록을 남기지 못했다: {e}"}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 2 if "error" in out else 3 if "noFailure" in out else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.exit(main(sys.argv[1:]))
