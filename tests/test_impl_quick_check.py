"""tests/test_impl_quick_check.py — impl 기록 전의 빠른 검사 (context-update.py, 실제 git 저장소)

실행: python -m pytest tests/test_impl_quick_check.py
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


class ImplQuickCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wt = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.wt, check=True)
        (self.wt / ".gitignore").write_text(".greenlight-context.json\n", encoding="utf-8")
        (self.wt / ".greenlight-context.json").write_text(
            json.dumps({"taskId": "K-1", "completedSteps": ["start", "test-write"]}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, quick=None):
        if quick:
            (self.wt / "AGENTS.md").write_text(f"# A\n\n## 프로젝트 정보\n\n- 빠른 검사 명령: `{quick}`\n", encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPTS / "context-update.py"), "K-1", "impl", "-",
                            str(self.wt / ".greenlight-context.json")], capture_output=True, text=True, encoding="utf-8")
        steps = json.loads((self.wt / ".greenlight-context.json").read_text(encoding="utf-8"))["completedSteps"]
        return p, "impl" in steps

    def test_failing_quick_check_refuses_the_record(self):
        p, recorded = self.record("echo src/a.ts 포맷이 어긋남; exit 1")
        self.assertEqual((p.returncode, recorded), (2, False), p.stdout)
        self.assertIn("빠른 검사", p.stderr)
        self.assertIn("src/a.ts", p.stderr)

    def test_passing_quick_check_records(self):
        p, recorded = self.record("true")
        self.assertEqual((p.returncode, recorded), (0, True), p.stderr)

    def test_project_without_a_quick_check_records_as_before(self):
        p, recorded = self.record()
        self.assertEqual((p.returncode, recorded), (0, True), p.stderr)


if __name__ == "__main__":
    unittest.main()
