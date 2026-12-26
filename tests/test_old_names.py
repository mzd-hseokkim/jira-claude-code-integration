"""tests/test_old_names.py — 플러그인 이름이 jira-integration이던 때의 이름이 계속 동작하는지 본다 (v1.0.0).

실행: python -m unittest tests.test_old_names
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import greenlight_names as gln  # noqa: E402

OLD, NEW = gln.OLD_CONTEXT, gln.CONTEXT
BASH = shutil.which("bash")   # Windows에서 "bash"만 주면 PATH의 git-bash가 아니라 System32의 WSL을 부른다


def run(args, cwd, env=None, stdin=""):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("JIRA_", "GREENLIGHT_"))}
    return subprocess.run([str(a) for a in args], cwd=cwd, env={**clean, **(env or {})}, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=60)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        self.repo = Path(tmp.name).resolve() / "repo"
        self.home.mkdir()
        self.repo.mkdir()
        run(["git", "init", "-q", "-b", "main"], self.repo)
        self.env = {"HOME": str(self.home), "USERPROFILE": str(self.home)}

    def write(self, name, data):
        (self.repo / name).write_text(json.dumps(data), encoding="utf-8")

    def read(self, name):
        return json.loads((self.repo / name).read_text(encoding="utf-8"))

    def py(self, script, *args, **kw):
        return run([sys.executable, SCRIPTS / script, *args], self.repo, {**self.env, **kw})

    def hook(self, name, payload, **env):
        r = run(["node", ROOT / "hooks" / "scripts" / name], self.repo, {**self.env, "JIRA_GUARD_LOG": "off", **env}, json.dumps({"cwd": str(self.repo), **payload}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class ContextFileTest(Base):
    def test_old_file_is_updated_in_place_for_either_name(self):
        self.write(OLD, {"taskId": "K-1", "completedSteps": []})
        for script, name, step in (("context-update.py", NEW, "init"), ("jira-context-update.py", OLD, "start")):
            r = self.py(script, "K-1", step, "-", name)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read(OLD)["completedSteps"], ["init", "start"])
        self.assertFalse((self.repo / NEW).exists())

    def test_credentials_in_old_file_are_found_even_if_a_new_file_exists(self):
        self.write(OLD, {"jira": {"url": "https://x.atlassian.net", "username": "u", "apiToken": "t"}})
        self.write(NEW, {"tasks": []})
        for script in ("pms-cli.py", "jira-cli.py"):
            r = self.py(script, "url", "K-1")
            self.assertEqual(json.loads(r.stdout or "{}").get("url"), "https://x.atlassian.net/browse/K-1", r.stderr)

    def test_config_keeps_writing_the_old_file_and_ignores_it(self):
        self.write(OLD, {"tasks": [1]})
        r = self.py("pms-cli.py", "config", "set", "https://x.atlassian.net", "u", "secret-token")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read(OLD)["tasks"], [1])
        self.assertFalse((self.repo / NEW).exists())
        self.assertEqual(run(["git", "check-ignore", OLD], self.repo).returncode, 0)

    def test_key_moves_only_when_asked_and_stays_out_of_git(self):
        (self.repo / ".gitignore").write_text(OLD + "\n", encoding="utf-8")
        jira = {"url": "https://x.atlassian.net", "username": "u", "apiToken": "secret-a", "project": "P"}
        self.write(OLD, {"tasks": [1], "jira": jira})
        self.assertEqual(self.py("pms-cli.py", "url", "K-1").returncode, 0)
        self.assertEqual(self.read(OLD)["jira"], jira)   # 조회는 옮기지 않는다 — 옛 버전이 같은 파일을 쓴다
        for moved in (True, False):
            r = self.py("pms-cli.py", "config", "split-key")
            self.assertEqual(json.loads(r.stdout)["moved"], moved, r.stderr)
        self.assertEqual(self.read(OLD), {"tasks": [1], "jira": {k: v for k, v in jira.items() if k != "apiToken"}})
        self.assertEqual(self.read(gln.CREDENTIALS), {"jira": {"apiToken": "secret-a"}})
        self.assertNotIn(gln.CREDENTIALS, run(["git", "status", "--porcelain"], self.repo).stdout)
        if os.name != "nt":
            self.assertEqual((self.repo / gln.CREDENTIALS).stat().st_mode & 0o077, 0)
        self.assertEqual(json.loads(self.py("pms-cli.py", "config", "show").stdout)["apiToken"], "set")
        js = "const c=require(process.argv[1]).loadCredentials({workspaceRoot:process.cwd(),force:true});console.log(c.source,c.apiToken==='secret-a')"
        self.assertEqual(run(["node", "-e", js, SCRIPTS / "dashboard" / "credentials.js"], self.repo, self.env).stdout.strip(), "contextBlock true")
        self.write(OLD, {"jira": {**jira, "apiToken": "secret-new"}})   # 옛 버전이 새로 등록한 키가 우선
        r = run([sys.executable, "-c", "import importlib.util as u,sys;s=u.spec_from_file_location('c',sys.argv[1]);m=u.module_from_spec(s);s.loader.exec_module(m);print(m.load_credentials()['JIRA_API_TOKEN'])",
                 SCRIPTS / "pms-cli.py"], self.repo, self.env)
        self.assertEqual(r.stdout.strip(), "secret-new", r.stderr)

    def test_new_file_is_never_left_untracked(self):
        (self.repo / ".gitignore").write_text(OLD + "\n", encoding="utf-8")   # 옛 이름만 아는 저장소
        self.write(NEW, {"taskId": "K-1", "completedSteps": []})
        self.assertIn(NEW, run(["git", "status", "--porcelain"], self.repo).stdout)
        self.assertEqual(self.py("context-update.py", "K-1", "init", "-", NEW).returncode, 0)
        self.assertNotIn(NEW, run(["git", "status", "--porcelain"], self.repo).stdout)
        self.assertEqual((self.repo / ".gitignore").read_text(encoding="utf-8"), OLD + "\n")

    def test_show_leaves_out_credentials(self):
        self.write(OLD, {"tasks": [{"taskId": "K-1"}], "jira": {"apiToken": "secret-a"}, "easyredmine": {"apiKey": "secret-b"}})
        r = self.py("context-update.py", "--show", NEW)
        self.assertEqual(json.loads(r.stdout), {"tasks": [{"taskId": "K-1"}]}, r.stderr)

    def test_second_context_file_is_refused(self):
        write = {"tool_name": "Write", "tool_input": {"file_path": str(self.repo / NEW), "content": "{}"}}
        self.assertEqual(self.hook("guard-test-files.js", write), "")
        self.write(OLD, {"taskId": "K-1"})
        self.assertIn(OLD, self.hook("guard-test-files.js", write))

    def test_session_start_names_the_old_file(self):
        self.write(OLD, {"taskId": "K-1", "completedSteps": ["init"]})
        out = self.hook("session-start.js", {})
        self.assertIn("Active task: K-1", out)
        self.assertIn(OLD, out)


class GateTest(Base):
    def test_phase_gate_judges_old_and_new_skill_names(self):
        for name in (OLD, NEW):
            for f in (OLD, NEW):
                (self.repo / f).unlink(missing_ok=True)
            self.write(name, {"taskId": "K-1", "level": "L2", "completedSteps": ["init", "start"]})
            for skill in ("greenlight:greenlight-impl", "greenlight-impl", "jira-integration:jira-task-impl", "jira-task-impl", "greenlight:jira-task-impl"):
                call = {"tool_name": "Skill", "tool_input": {"skill": skill, "args": "K-1"}}
                r = run(["node", ROOT / "hooks/scripts/phase-gate.js"], self.repo, {**self.env, "JIRA_GUARD_LOG": "off"}, json.dumps({"cwd": str(self.repo), **call}))
                self.assertTrue(r.returncode == 2 or "deny" in r.stdout, (name, skill, r))
                for var in ("JIRA_PHASE_GATE_BYPASS", "GREENLIGHT_GATE_BYPASS"):
                    r = run(["node", ROOT / "hooks/scripts/phase-gate.js"], self.repo, {**self.env, "JIRA_GUARD_LOG": "off", var: "1"}, json.dumps({"cwd": str(self.repo), **call}))
                    self.assertFalse(r.returncode == 2 or '"deny"' in r.stdout, (var, r))

    def test_approval_guard_covers_both_cli_names(self):
        for cli in ("jira-cli.py", "pms-cli.py"):
            out = self.hook("guard-approval.js", {"tool_name": "Bash", "tool_input": {"command": f'python3 scripts/{cli} comment K-1 "APPROVE plan 3f1b7d5"'}})
            self.assertIn("deny", out, cli)


class EnvAndHomeTest(Base):
    def test_headless_reads_both_names(self):
        for var in ("GREENLIGHT_HEADLESS", "JIRA_TASK_HEADLESS"):
            r = run([sys.executable, "-c", "import greenlight_names as g; print(g.headless())"], SCRIPTS, {var: "1"})
            self.assertEqual(r.stdout.strip(), "True", var)

    def test_old_home_folder_is_kept(self):
        node = ["node", "-e", f"console.log(require({json.dumps(str(SCRIPTS / 'names.js'))}).homeDir())"]
        self.assertTrue(run(node, self.repo, self.env).stdout.strip().endswith("greenlight"))
        (self.home / ".claude" / "jira-integration").mkdir(parents=True)
        self.assertTrue(run(node, self.repo, self.env).stdout.strip().endswith("jira-integration"))


class AliasTest(unittest.TestCase):
    def test_every_skill_and_command_has_its_old_name(self):
        skills = {p.name for p in (ROOT / "skills").iterdir()}
        for name in [s[len("greenlight-"):] for s in skills if s.startswith("greenlight-")]:
            old = f"jira-{name}" if name in ("setup", "dashboard") else f"jira-task-{name}"
            text = (ROOT / "skills" / old / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn(f"skills/greenlight-{name}/SKILL.md", text)
            self.assertIn("disable-model-invocation: true", text)
        for old in ("jira", "jira-task"):
            text = (ROOT / "commands" / f"{old}.md").read_text(encoding="utf-8")
            self.assertIn("commands/greenlight.md", text)
            self.assertIn("user-invocable: false", text)   # 자동완성에 나오지 않는다

    def test_menu_shows_only_the_two_commands(self):
        files = [*(ROOT / "commands").glob("*.md"), *(ROOT / "skills").glob("*/SKILL.md")]
        shown = {f.stem if f.parent.name == "commands" else f.parent.name for f in files if "\nuser-invocable: false\n" not in f.read_text(encoding="utf-8")}
        self.assertEqual(shown, {"greenlight", "dashboard"})

    def test_plugin_is_listed_under_both_names(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual({p["name"]: p["source"] for p in market["plugins"]}, {"greenlight": "./", "jira-integration": "./"})
        self.assertNotIn("renames", market)   # 있으면 옛 이름으로 업데이트할 수 없다
        self.assertEqual(market["name"], "greenlight")   # 옛 이름으로 등록한 PC는 그 이름 그대로 업데이트된다 (2026-12-26 실측)

    def test_script_lookup_picks_the_newest_version_under_either_name(self):
        text = (ROOT / "skills" / "_shared" / "script-lookup.md").read_text(encoding="utf-8")
        single, batch = [b.split("```")[0] for b in text.split("```bash\n")[1:3]]
        clean = (ROOT / "skills" / "greenlight-clean" / "SKILL.md").read_text(encoding="utf-8")
        clean = next(b.split("```")[0] for b in clean.split("```bash\n")[1:] if "SCRIPT=$(find" in b)
        for newest, older in (("greenlight/1.0.10", "jira-integration/1.0.9"), ("jira-integration/1.0.10", "greenlight/1.0.9")):
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp).resolve() / "my home"
                for d in (newest, older):
                    f = home / ".claude/plugins/cache/m" / d / "scripts/clean-worktree.py"
                    f.parent.mkdir(parents=True)
                    f.touch()
                want = f"/my home/.claude/plugins/cache/m/{newest}/scripts/clean-worktree.py"   # git-bash는 C:를 /c로 쓴다
                blocks = (
                    re.sub(r'"<[^>]*>"', '""', single).replace('SCRIPT_NAME=""', 'SCRIPT_NAME=clean-worktree.py').replace('OUT_VAR=""', 'OUT_VAR=OUT') + '\necho "$OUT"',
                    re.sub(r'(SCRIPT_NAMES|PLUGIN_ROOT)="<[^\n]*>[^"\n]*"', lambda m: 'SCRIPT_NAMES=clean-worktree.py' if m[1] == "SCRIPT_NAMES" else 'PLUGIN_ROOT=""', batch),
                    clean + '\necho "$SCRIPT"',
                )
                for block in blocks:
                    r = run([BASH, "-c", block], home, {"HOME": str(home), "CODEX_HOME": str(home / "none"), "CLAUDE_PLUGIN_ROOT": ""})
                    got = r.stdout.strip().split("RESOLVED clean-worktree.py=")[-1].replace("\\", "/")
                    self.assertTrue(got.endswith(want), f"{got!r} != {want!r}\n{r.stderr}")


if __name__ == "__main__":
    unittest.main()
