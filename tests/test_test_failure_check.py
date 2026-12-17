"""tests/test_test_failure_check.py — test-failure-check.py 단위 테스트 (임시 git 저장소에 JUnit XML 보고서를 두고 실행)

실행: python -m unittest tests.test_test_failure_check
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "test-failure-check.py"


def suite(*cases: str) -> str:
    return f'<?xml version="1.0"?><testsuites><testsuite name="s">{"".join(cases)}</testsuite></testsuites>'


def case(name: str, body: str = "") -> str:
    return f'<testcase classname="tests/a.test.ts" name="{name}">{body}</testcase>'


class TestFailureCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "a.test.ts").write_text("test('AC-01', () => {})\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, xml: str, agents: str | None = None):
        (self.root / "report.xml").write_text(xml, encoding="utf-8")
        if agents is not None:
            (self.root / "AGENTS.md").write_text(agents, encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), "report.xml", "--tests", "tests/a.test.ts"],
                           cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        return p.returncode, json.loads(p.stdout)

    def record(self):
        git_dir = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=self.root,
                                 capture_output=True, text=True).stdout.strip()
        f = Path(git_dir) / "test-failure-check.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def test_assertion_and_stub_failures_pass_and_record_hash(self):
        xml = suite(
            case("AC-01", '<failure message="expected 1 to be 2" type="AssertionError">AssertionError: expected 1 to be 2</failure>'),
            case("AC-02", '<failure message="not implemented" type="Error">Error: not implemented\n at stub.ts:3</failure>'),
            case("AC-03"),  # 회귀 방지 테스트는 통과
        )
        code, out = self.run_check(xml)
        self.assertEqual((code, out["ok"], out["total"], out["failed"]), (0, True, 3, 2))
        hashed = subprocess.run(["git", "hash-object", "tests/a.test.ts"], cwd=self.root,
                                capture_output=True, text=True).stdout.strip()
        self.assertEqual(self.record(), {"files": {"tests/a.test.ts": hashed}})

    def test_sql_error_in_seed_is_rejected(self):
        # CLAR-780: 시드 헬퍼의 SQL 오류를 「올바른 실패」로 커밋했다
        xml = suite(case("AC-03 목록과 같은 조건", '<failure message="column a.config_version does not exist" type="error">'
                                                 "error: column a.config_version does not exist\n at seed.ts:12</failure>"))
        code, out = self.run_check(xml)
        self.assertEqual((code, out["ok"]), (1, False))
        self.assertEqual(out["bad"][0]["test"], "tests/a.test.ts.AC-03 목록과 같은 조건")
        self.assertIsNone(self.record())

    def test_marker_only_in_code_frame_does_not_count(self):
        # jest는 본문에 코드 발췌를 넣는다 — expect( 가 발췌에만 있으면 단언 실패가 아니다
        body = "<failure>TypeError: Cannot read properties of undefined\n  10 | expect(rows).toEqual([])</failure>"
        self.assertEqual(self.run_check(suite(case("AC-01", body)))[0], 1)

    def test_major_runner_markers(self):
        for body in [
            "<failure>Error: expect(received).toBe(expected) // Object.is equality</failure>",          # jest
            '<failure message="AssertionError: assert 1 == 2"/>',                                         # pytest
            '<failure message="NotImplementedError" type="NotImplementedError"/>',                        # pytest 껍데기
            '<failure message="expected: &lt;1&gt; but was: &lt;2&gt;" type="org.opentest4j.AssertionFailedError"/>',  # JUnit 5
            '<failure message="not implemented" type="java.lang.UnsupportedOperationException"/>',      # JUnit 껍데기
            "<failure>thread 'x' panicked at src/a.rs:3: assertion `left == right` failed</failure>",    # Rust
        ]:
            self.assertEqual(self.run_check(suite(case("AC-01", body)))[0], 0, body)

    def test_no_failure_is_rejected_unless_guards_only(self):
        self.assertEqual(self.run_check(suite(case("AC-01")))[0], 3)
        self.assertIsNone(self.record())
        p = subprocess.run([sys.executable, str(SCRIPT), "report.xml", "--guards-only", "--tests", "tests/a.test.ts"],
                           cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIsNotNone(self.record())

    def test_report_older_than_test_file_is_rejected(self):
        test_file = self.root / "tests" / "a.test.ts"
        later = test_file.stat().st_mtime + 60
        os.utime(test_file, (later, later))
        code, out = self.run_check(suite(case("AC-01", '<failure message="AssertionError"/>')))
        self.assertEqual(code, 2)
        self.assertIn("오래됐다", out["error"])

    def test_collection_error_is_rejected(self):
        # pytest: import 실패는 <error>로 남는다
        xml = suite(case("tests.test_a", '<error message="collection failure">ModuleNotFoundError: No module named \'app.x\'</error>'))
        self.assertEqual(self.run_check(xml)[0], 1)

    def test_project_marker_from_agents_md(self):
        xml = suite(case("AC-01", '<failure message="Mismatch: 1 != 2" type="CustomMismatch"/>'))
        self.assertEqual(self.run_check(xml)[0], 1)
        agents = "# AGENTS\n\n## 프로젝트 정보\n\n- 단언 실패 표지: `CustomMismatch`, `Mismatch:`\n\n## 검사\n"
        self.assertEqual(self.run_check(xml, agents)[0], 0)

    def test_no_testcases_or_unreadable_report(self):
        code, out = self.run_check(suite())
        self.assertEqual(code, 2)
        self.assertIn("실행된 테스트가 없다", out["error"])
        self.assertEqual(self.run_check("not xml")[0], 2)


if __name__ == "__main__":
    unittest.main()
