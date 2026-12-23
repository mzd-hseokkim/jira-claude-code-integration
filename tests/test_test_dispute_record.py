"""tests/test_test_dispute_record.py — 테스트 이견으로 다시 온 test-write의 기록 조건 (context-update.py, 실제 git 저장소)

실행: python -m pytest tests/test_test_dispute_record.py
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import importlib.util
import os

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
spec = importlib.util.spec_from_file_location("auto_run_dispute", SCRIPTS / "auto-run.py")
auto_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auto_run)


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
        f = self.wt / ".greenlight-context.json"
        if extra:
            f.write_text(json.dumps({"taskId": "K-1", "completedSteps": ["start", "approach"], **extra}), encoding="utf-8")
        return json.loads(f.read_text(encoding="utf-8"))

    def record(self):
        return subprocess.run([sys.executable, str(SCRIPTS / "context-update.py"), "K-1", "test-write", "-",
                               str(self.wt / ".greenlight-context.json")], capture_output=True, text=True, encoding="utf-8")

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

    def test_fix_committed_before_the_answer_counts(self):
        # 이견이 올라온 뒤, 답을 반영하기 전에 사람이 직접 고쳐 커밋했다. 다시 도는 test-write는 고칠 것이 없어도 기록된다
        old = {**os.environ, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
        subprocess.run(["git", "commit", "-q", "--amend", "--no-edit"], cwd=self.wt, check=True, env=old)
        asked_head = self.git("rev-parse", "HEAD")
        opts = [{"label": "테스트를 고친다"}, {"label": "테스트가 맞다"}]
        self.ctx(completedSteps=["start", "approach", "test-write"], questions=[{
            "id": "Q-01", "artifact": "test-dispute", "stage": "impl", "text": "a.test.ts가 옛 모델을 전제로 한다", "options": opts,
            "askedAt": "2021-01-01T00:00:00Z", "answer": {"choice": "테스트를 고친다"}}])
        self.commit("a.test.ts", "fixed by hand\n")
        f = str(self.wt / ".greenlight-context.json")
        auto_run.apply_rulings("K-1", [f], self.ctx())
        self.assertEqual(self.ctx()["pendingTestDispute"]["head"], asked_head)
        self.assertNotIn("test-write", self.ctx()["completedSteps"])
        self.assertEqual(self.record().returncode, 0)

    def test_without_pending_dispute_records_as_before(self):
        self.ctx(level="L1")
        self.assertEqual(self.record().returncode, 0)


if __name__ == "__main__":
    unittest.main()
