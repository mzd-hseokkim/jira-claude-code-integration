"""tests/test_jira_context_update_questions.py — --questions(사람에게 묻는 질문과 답) 단위 테스트.

실행: python -m unittest tests.test_jira_context_update_questions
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


def question(text="재현 조건이 A가 맞습니까?", **extra):
    return {"artifact": "spec", "text": text, "via": "session",
            "options": [{"label": "A", "effect": "기본 설정에서 고친다"}, {"label": "B", "effect": "설정을 켠 경우만"}],
            **extra}


class QuestionsTest(unittest.TestCase):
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

    def questions(self):
        return json.loads(self.wt.read_text(encoding="utf-8")).get("questions")

    def test_add_assigns_ids_and_reports_open(self):
        rc, out, _ = self.run_cli(str(self.wt), "--questions", json.dumps([question(), question("범위 밖 X도 고칩니까?")]))
        self.assertEqual(rc, 0)
        self.assertEqual([q["id"] for q in self.questions()], ["Q-01", "Q-02"])
        self.assertIn("questions=[Q-01:open, Q-02:open]", out)

    def test_answer_merges_by_id(self):
        self.run_cli(str(self.wt), "--questions", json.dumps(question()))
        rc, out, _ = self.run_cli(str(self.wt), "--questions",
                                  json.dumps({"id": "Q-01", "answer": {"choice": "A", "note": "운영도 같음"}}))
        self.assertEqual(rc, 0)
        q = self.questions()[0]
        self.assertEqual((q["text"], q["answer"]["choice"]), ("재현 조건이 A가 맞습니까?", "A"))
        self.assertIn("questions=[Q-01:answered]", out)

    def test_new_question_needs_text_and_two_to_four_options(self):
        for bad in ({"text": "선택지 없음"},
                    question(options=[{"label": "하나뿐"}]),
                    question(options=[{"label": str(i)} for i in range(5)]),
                    question(options=[{"effect": "label 없음"}, {"label": "B"}]),
                    {"options": question()["options"]}):
            rc, _, err = self.run_cli(str(self.wt), "--questions", json.dumps(bad))
            self.assertEqual(rc, 2, bad)
            self.assertIn("options", err)
        self.assertIsNone(self.questions())

    def test_more_than_three_unanswered_rejected_without_writing(self):
        self.run_cli(str(self.wt), "--questions", json.dumps([question("1"), question("2"), question("3")]))
        rc, _, err = self.run_cli(str(self.wt), "--questions", json.dumps(question("4")))
        self.assertEqual(rc, 2)
        self.assertIn("3건", err)
        self.assertEqual(len(self.questions()), 3)

    def test_answered_questions_do_not_count_toward_limit(self):
        self.run_cli(str(self.wt), "--questions", json.dumps([question("1"), question("2"), question("3")]))
        self.run_cli(str(self.wt), "--questions", json.dumps({"id": "Q-01", "answer": {"choice": "A"}}))
        rc, out, _ = self.run_cli(str(self.wt), "--questions", json.dumps(question("4")))
        self.assertEqual(rc, 0)
        self.assertIn("Q-04:open", out)

    def test_invalid_via_rejected(self):
        rc, _, err = self.run_cli(str(self.wt), "--questions", json.dumps(question(via="slack")))
        self.assertEqual(rc, 2)
        self.assertIn("via", err)

    def test_aggregate_never_gets_questions(self):
        rc, _, _ = self.run_cli(str(self.wt), str(self.agg), "--questions", json.dumps(question()))
        self.assertEqual(rc, 0)
        agg = json.loads(self.agg.read_text(encoding="utf-8"))
        self.assertNotIn("questions", agg["tasks"][0])
        self.assertNotIn("questions", agg)


if __name__ == "__main__":
    unittest.main()
