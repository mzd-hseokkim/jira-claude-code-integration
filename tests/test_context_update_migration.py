"""tests/test_context_update_migration.py — MAE-357 migration 모드 단위 테스트.

실행: python -m unittest tests.test_context_update_migration
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

spec = importlib.util.spec_from_file_location(
    "jira_context_update",
    REPO_ROOT / "scripts" / "context-update.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)  # type: ignore[union-attr]


class MigrateApproachTest(unittest.TestCase):
    def _write(self, content: dict) -> Path:
        f = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(content, f, ensure_ascii=False)
        f.close()
        return Path(f.name)

    def test_worktree_context_with_plan_and_design_inserts_approach(self):
        path = self._write(
            {"taskId": "T-1", "completedSteps": ["init", "start", "plan", "design", "impl"]}
        )
        result = module.migrate_approach(str(path))
        self.assertIn("migrated 1", result)
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertEqual(
            ctx["completedSteps"],
            ["init", "start", "plan", "design", "approach", "impl"],
        )

    def test_idempotent_when_approach_already_present(self):
        path = self._write(
            {
                "taskId": "T-1",
                "completedSteps": ["init", "start", "plan", "design", "approach"],
            }
        )
        result = module.migrate_approach(str(path))
        self.assertIn("migrated 0", result)

    def test_skips_when_only_one_legacy_step(self):
        path = self._write(
            {"taskId": "T-1", "completedSteps": ["init", "start", "plan"]}
        )
        module.migrate_approach(str(path))
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertNotIn("approach", ctx["completedSteps"])

    def test_aggregate_context_migrates_per_task(self):
        path = self._write(
            {
                "tasks": [
                    {"taskId": "T-1", "completedSteps": ["plan", "design"]},
                    {"taskId": "T-2", "completedSteps": ["start"]},
                    {"taskId": "T-3", "completedSteps": ["plan", "design", "approach"]},
                ]
            }
        )
        result = module.migrate_approach(str(path))
        self.assertIn("migrated 1", result)
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertIn("approach", ctx["tasks"][0]["completedSteps"])
        self.assertNotIn("approach", ctx["tasks"][1]["completedSteps"])
        # T-3 already had approach — preserved order
        self.assertEqual(
            ctx["tasks"][2]["completedSteps"], ["plan", "design", "approach"]
        )


class StripAggregatePollutionTest(unittest.TestCase):
    def _write(self, content: dict) -> Path:
        f = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(content, f, ensure_ascii=False)
        f.close()
        return Path(f.name)

    def test_patch_applies_to_worktree_only_and_fills_ranAt(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["start"]})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}]})
        patch = {"implSelfCheck": {"planMatched": "1/1", "lint": {"tool": "none"}}}
        out = module.update_context(str(wt), "T-1", "impl", "-", "2026-01-02T00:00:00Z", patch)
        self.assertIn('completedSteps=["start", "impl"]', out)
        module.update_context(str(agg), "T-1", "impl", "-", "2026-01-02T00:00:00Z", patch)
        with open(wt, encoding="utf-8") as f:
            w = json.load(f)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(w["implSelfCheck"]["ranAt"], "2026-01-02T00:00:00Z")
        self.assertNotIn("implSelfCheck", a)
        self.assertNotIn("implSelfCheck", a["tasks"][0])

    def test_record_only_step_dash_patches_without_step(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["start", "impl", "test", "review"]})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}]})
        patch = {"completedSteps": ["start", "impl"], "fixSelfCheck": {"iterations": 2}}
        module.update_context(str(wt), "T-1", "-", "-", "2026-01-02T00:00:00Z", patch)
        module.update_context(str(agg), "T-1", "-", "-", "2026-01-02T00:00:00Z", patch)
        with open(wt, encoding="utf-8") as f:
            w = json.load(f)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(w["completedSteps"], ["start", "impl"])
        self.assertNotIn("-At", json.dumps(w))
        self.assertEqual(a["tasks"][0]["completedSteps"], ["init"])

    def test_level_goes_to_both_active_role_worktree_only_and_null_deletes(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["init"]})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}]})
        patch = {"level": "L2", "riskSignals": [1], "activeRole": "implementer"}
        module.update_context(str(wt), "T-1", "start", "-", "2026-01-02T00:00:00Z", patch)
        module.update_context(str(agg), "T-1", "start", "-", "2026-01-02T00:00:00Z", patch)
        module.update_context(str(wt), "T-1", "-", "-", "2026-01-02T00:00:00Z", {"activeRole": None})
        with open(wt, encoding="utf-8") as f:
            w = json.load(f)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(w["level"], "L2")
        self.assertNotIn("activeRole", w)
        self.assertEqual(a["tasks"][0]["level"], "L2")
        self.assertEqual(a["tasks"][0]["riskSignals"], [1])
        self.assertNotIn("activeRole", a["tasks"][0])

    def test_dash_step_with_aggregate_key_updates_aggregate(self):
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}]})
        stacked = {"key": "T-0", "branch": "feature/T-0", "sha": "abc1234"}
        out = module.update_context(str(agg), "T-1", "-", "-", "2026-01-02T00:00:00Z", {"stackedOn": stacked})
        self.assertIn("aggregate updated", out)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual(a["tasks"][0]["stackedOn"], stacked)
        self.assertEqual(a["tasks"][0]["completedSteps"], ["init"])

    def test_missing_ctx_file_exits_1_but_processes_others(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["init"]})
        rc = module.main(["x", "T-1", "start", "진행 중", str(wt), str(wt) + ".nope"])
        self.assertEqual(rc, 1)
        with open(wt, encoding="utf-8") as f:
            self.assertIn("start", json.load(f)["completedSteps"])

    def test_remove_step_from_both_files(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["impl", "verify", "pr"], "verifyAt": "x"})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["impl", "verify", "pr"], "verifyAt": "x"}]})
        rc = module.main(["x", "T-1", "-", "-", str(wt), str(agg), "--remove-step", "verify"])
        self.assertEqual(rc, 0)
        for p in (wt, agg):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            t = d["tasks"][0] if "tasks" in d else d
            self.assertEqual(t["completedSteps"], ["impl", "pr"])
            self.assertNotIn("verifyAt", t)

    def test_cache_issue_sets_fetched_at_worktree_only(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["init"]})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}]})
        issue = self._write({"key": "T-1", "summary": "s", "labels": ["sdlc-L1"], "attachments": []})
        rc = module.main(["x", "T-1", "-", "-", str(wt), str(agg), "--cache-issue", str(issue)])
        self.assertEqual(rc, 0)
        with open(wt, encoding="utf-8") as f:
            ci = json.load(f)["cachedIssue"]
        self.assertEqual(ci["labels"], ["sdlc-L1"])
        self.assertTrue(ci["fetchedAt"].endswith("Z"))
        with open(agg, encoding="utf-8") as f:
            self.assertNotIn("cachedIssue", json.dumps(json.load(f)))

    def test_done_step_prunes_aggregate_entry_but_updates_worktree(self):
        wt = self._write({"taskId": "T-1", "completedSteps": ["merge"]})
        agg = self._write({"initialized": "x", "tasks": [{"taskId": "T-1", "completedSteps": ["merge"]}, {"taskId": "T-2"}]})
        out_w = module.update_context(str(wt), "T-1", "done", "완료", "2026-01-02T00:00:00Z")
        out_a = module.update_context(str(agg), "T-1", "done", "완료", "2026-01-02T00:00:00Z")
        self.assertIn('completedSteps=["merge", "done"]', out_w)
        self.assertIn("pruned", out_a)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual([t["taskId"] for t in a["tasks"]], ["T-2"])

    def test_prune_done_removes_completed_entries(self):
        agg = self._write({"initialized": "x", "tasks": [
            {"taskId": "A", "status": "완료", "completedSteps": ["done"]},
            {"taskId": "B", "status": "Done"},
            {"taskId": "C", "status": "진행 중", "completedSteps": ["start"]}]})
        out = module.prune_done(str(agg))
        self.assertIn("pruned 2", out)
        with open(agg, encoding="utf-8") as f:
            a = json.load(f)
        self.assertEqual([t["taskId"] for t in a["tasks"]], ["C"])

    def test_polluted_aggregate_is_self_healed_on_update(self):
        path = self._write(
            {
                "initialized": "2026-01-01T00:00:00Z",
                "repoRoot": "/repo",
                "baseBranch": "main",
                "worktreeBase": "/repo_worktree",
                # worktree-local pollution at top level
                "status": "In Progress",
                "completedSteps": ["start", "design"],
                "startedAt": "2026-01-01T00:00:00Z",
                "cachedIssue": {"key": "T-1"},
                "parentEpic": "T-0",
                "implSelfCheck": {"planMatched": "1/1"},
                "fixSelfCheck": {"iterations": 2},
                "tasks": [{"taskId": "T-1", "completedSteps": ["init"]}],
            }
        )
        result = module.update_context(str(path), "T-1", "start", "In Progress", "2026-01-02T00:00:00Z")
        self.assertIn("aggregate updated", result)
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
        for key in ("status", "completedSteps", "startedAt", "cachedIssue", "parentEpic",
                    "implSelfCheck", "fixSelfCheck"):
            self.assertNotIn(key, ctx)
        # legit aggregate fields preserved, task entry updated normally
        self.assertEqual(ctx["initialized"], "2026-01-01T00:00:00Z")
        self.assertEqual(ctx["tasks"][0]["completedSteps"], ["init", "start"])

    def test_pollution_stripped_even_when_task_id_not_found(self):
        path = self._write(
            {
                "repoRoot": "/repo",
                "cachedIssue": {"key": "T-9"},
                "tasks": [{"taskId": "T-1"}],
            }
        )
        result = module.update_context(str(path), "T-9", "start", "-", "2026-01-02T00:00:00Z")
        self.assertIn("skipped", result)
        with open(path, encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertNotIn("cachedIssue", ctx)

    def test_clean_aggregate_and_worktree_files_untouched_by_strip(self):
        agg = self._write(
            {"repoRoot": "/repo", "tasks": [{"taskId": "T-1", "deferred": True, "deferredReason": "x"}]}
        )
        module.update_context(str(agg), "T-1", "start", "-", "2026-01-02T00:00:00Z")
        with open(agg, encoding="utf-8") as f:
            ctx = json.load(f)
        # loop's per-task deferred fields survive (unknown-key preservation)
        self.assertTrue(ctx["tasks"][0]["deferred"])
        # worktree-local file: top-level step fields are the schema, never stripped
        wt = self._write({"taskId": "T-1", "status": "To Do", "completedSteps": []})
        module.update_context(str(wt), "T-1", "start", "In Progress", "2026-01-02T00:00:00Z")
        with open(wt, encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertEqual(ctx["status"], "In Progress")
        self.assertEqual(ctx["completedSteps"], ["start"])


if __name__ == "__main__":
    unittest.main()
