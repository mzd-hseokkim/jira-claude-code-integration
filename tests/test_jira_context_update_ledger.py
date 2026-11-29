"""tests/test_jira_context_update_ledger.py — --ledger(약속 장부) 단위 테스트.

실행: python -m unittest tests.test_jira_context_update_ledger
"""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "jira_context_update", REPO_ROOT / "scripts" / "jira-context-update.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)  # type: ignore[union-attr]


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.wt = Path(self.dir.name) / "wt.json"
        self.agg = Path(self.dir.name) / "agg.json"
        self.wt.write_text(json.dumps({"taskId": "T-1", "completedSteps": ["start"]}), encoding="utf-8")
        self.agg.write_text(json.dumps({"tasks": [{"taskId": "T-1", "completedSteps": ["start"]}]}), encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = module.main(["x", "T-1", "-", "-", *args])
        return rc, out.getvalue(), err.getvalue()

    def ledger(self):
        return json.loads(self.wt.read_text(encoding="utf-8")).get("ledger")

    def test_add_assigns_ids_and_default_open(self):
        rc, out, _ = self.run_cli(str(self.wt), "--ledger",
                                  json.dumps([{"source": "user:approach", "text": "짧게"},
                                              {"source": "user:approach", "text": "src/order/ 밖 수정 금지"}]))
        self.assertEqual(rc, 0)
        led = self.ledger()
        self.assertEqual([e["id"] for e in led], ["D-01", "D-02"])
        self.assertEqual(led[0]["status"], "open")
        self.assertIn("updatedAt", led[0])
        self.assertIn("ledger=[D-01:open, D-02:open]", out)

    def test_update_by_id_merges_fields(self):
        self.run_cli(str(self.wt), "--ledger", json.dumps({"source": "user:approach", "text": "짧게"}))
        rc, out, _ = self.run_cli(str(self.wt), "--ledger",
                                  json.dumps({"id": "D-01", "status": "followed", "evidence": "PR 4줄"}))
        self.assertEqual(rc, 0)
        e = self.ledger()[0]
        self.assertEqual((e["text"], e["status"], e["evidence"]), ("짧게", "followed", "PR 4줄"))
        self.assertIn("ledger=[D-01:followed]", out)

    def test_next_id_follows_max(self):
        self.run_cli(str(self.wt), "--ledger", json.dumps([{"text": "a"}, {"text": "b"}, {"text": "c"}]))
        self.run_cli(str(self.wt), "--ledger", json.dumps({"text": "d"}))
        self.assertEqual(self.ledger()[-1]["id"], "D-04")

    def test_invalid_status_rejected(self):
        rc, _, err = self.run_cli(str(self.wt), "--ledger", json.dumps({"text": "a", "status": "done"}))
        self.assertEqual(rc, 2)
        self.assertIn("status", err)
        self.assertIsNone(self.ledger())

    def test_aggregate_never_gets_ledger(self):
        rc, _, _ = self.run_cli(str(self.wt), str(self.agg), "--ledger", json.dumps({"text": "a"}))
        self.assertEqual(rc, 0)
        agg = json.loads(self.agg.read_text(encoding="utf-8"))
        self.assertNotIn("ledger", agg["tasks"][0])
        self.assertNotIn("ledger", agg)

    def test_ledger_alone_allowed_with_record_only_step(self):
        rc, _, err = self.run_cli(str(self.wt))
        self.assertEqual(rc, 2)
        self.assertIn("--ledger", err)


if __name__ == "__main__":
    unittest.main()
