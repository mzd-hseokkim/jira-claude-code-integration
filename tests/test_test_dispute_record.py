"""tests/test_test_dispute_record.py — 테스트 이견으로 다시 온 test-write의 기록 조건 (jira-context-update.py, 실제 git 저장소)

실행: python -m pytest tests/test_test_dispute_record.py
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


class TestDisputeRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wt = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.commit("a.test.ts", "old\n")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.wt, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, rel, text):
        (self.wt / rel).write_text(text, encoding="utf-8")
        self.git("add", rel)
        self.git("commit", "-q", "-m", rel)

    def ctx(self, **extra):
        f = self.wt / ".jira-context.json"
        if extra:
            f.write_text(json.dumps({"taskId": "K-1", "completedSteps": ["start", "approach"], **extra}), encoding="utf-8")
        return json.loads(f.read_text(encoding="utf-8"))

    def record(self):
        return subprocess.run([sys.executable, str(SCRIPTS / "jira-context-update.py"), "K-1", "test-write", "-",
                               str(self.wt / ".jira-context.json")], capture_output=True, text=True, encoding="utf-8")

    def test_no_commit_since_ruling_is_refused(self):
        self.ctx(pendingTestDispute={"items": ["a.test.ts가 옛 모델을 전제로 한다"], "head": self.git("rev-parse", "HEAD")})
        p = self.record()
        self.assertEqual(p.returncode, 2, p.stdout)
        self.assertIn("테스트를 고친 커밋이 없다", p.stderr)
        self.assertNotIn("test-write", self.ctx()["completedSteps"])

    def test_commit_since_ruling_records_and_clears(self):
        self.ctx(pendingTestDispute={"items": ["a.test.ts가 옛 모델을 전제로 한다"], "head": self.git("rev-parse", "HEAD")})
        self.commit("a.test.ts", "new\n")
        p = self.record()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("test-write", self.ctx()["completedSteps"])
        self.assertNotIn("pendingTestDispute", self.ctx())

    def test_without_pending_dispute_records_as_before(self):
        self.ctx(level="L1")
        self.assertEqual(self.record().returncode, 0)


if __name__ == "__main__":
    unittest.main()
