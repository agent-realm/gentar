"""gentar/run.sh --update and bin/update-subject: an adopter moves to another
gentar release, its scenarios stay its own, and the result is one commit on a
new branch or nothing at all.

Driven for real: a scratch gentar repository holding two releases of this
checkout's kit, and a scratch adopter pinned to the older one.
"""

import importlib.machinery
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "subject-template" / "gentar"
HAVE = (KIT / "run.sh").exists() and (ROOT / "bin" / "update-subject").exists()

SUITE = r"""# why this suite exists
[scenario]
subject = "scratch"
agent = "shell"   # a plain shell

[oracle]
steps = ["echo hello > \"$WORKSPACE_DIR/probe.txt\""]

[[verify.commands]]
command = "cat \"$WORKSPACE_DIR/probe.txt\""
contains = "hello"
"""

TO_2 = """
def migrate(root):
    for p in (root / "gentar/scenarios").glob("*.toml"):
        t = p.read_text()
        if "# format two" not in t:
            p.write_text(t.replace("[oracle]", "[oracle]   # format two"))
    return ["first.toml: decide something"]
"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(HAVE, "needs a checkout (the kit is not in the image build context)")
class UpdateTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.engine = self.tmp / "engine"
        junk = shutil.ignore_patterns("__pycache__", ".arena", "reports", "tests")
        for d in ("subject-template", "coordinator", "bin", "migrations"):
            shutil.copytree(ROOT / d, self.engine / d, ignore=junk)
        shutil.copy(ROOT / ".env.example", self.engine)
        git(self.engine, "init", "-q", "-b", "main")
        self.publish("v0.90.0")
        self.repo = self.tmp / "adopter"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.name", "t")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "commit.gpgsign", "false")
        shutil.copytree(self.engine / "subject-template/gentar", self.repo / "gentar")
        shutil.rmtree(self.repo / "gentar/scenarios")
        (self.repo / "gentar/scenarios").mkdir()
        (self.repo / "gentar/scenarios/first.toml").write_text(SUITE)
        (self.repo / "gentar/policy.toml").write_text("[phase1]\nfloor = []\n")
        (self.repo / "gentar/README.md").write_text("ours; pinned at v0.90.0\n")
        self.save("adopt")
        plan = self.kit("plan.py")
        plan.write_text(plan.read_text() + "\n# a newer kit\n")
        self.publish("v0.91.0")
        self.publish("v0.92.0-rc1")

    def kit(self, name):
        return self.engine / "subject-template/gentar" / name

    def publish(self, tag):
        run = self.kit("run.sh")
        run.write_text(re.sub(r"(?m)^REF=\$\{GENTAR_REF:-[^}]+\}",
                              "REF=${GENTAR_REF:-%s}" % tag.split("-")[0], run.read_text()))
        git(self.engine, "add", "-A")
        git(self.engine, "commit", "-q", "--allow-empty", "-m", tag)
        git(self.engine, "tag", tag)

    def save(self, message):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("GENTAR_", "GITHUB_", "GIT_"))}
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
        env.pop("CI", None)
        env.update(GENTAR_REPO_URL=str(self.engine), TMPDIR=str(self.tmp / "t"),
                   GENTAR_LOCK_DIR=str(self.tmp), **extra)
        (self.tmp / "t").mkdir(exist_ok=True)
        return env

    def update(self, *args, script=None):
        cmd = ([sys.executable, str(script), "--repo", str(self.repo)] if script
               else ["/bin/bash", "gentar/run.sh", "--update"])
        return subprocess.run([*cmd, *args], cwd=self.repo, env=self.env(),
                              capture_output=True, text=True)

    def state(self):
        return (git(self.repo, "for-each-ref"), git(self.repo, "status", "--porcelain"),
                {str(p): p.read_bytes() for p in (self.repo / "gentar").rglob("*") if p.is_file()})

    def assertUntouched(self, before):
        self.assertEqual(self.state(), before)
        self.assertEqual(list((self.tmp / "t").iterdir()), [], "scratch left behind")

    def on(self, branch, path):
        return subprocess.run(["git", "-C", str(self.repo), "show", f"{branch}:{path}"],
                              capture_output=True, check=True).stdout

    # -- the ordinary update

    def test_without_write_it_shows_the_change_and_writes_nothing(self):
        before = self.state()
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("gentar v0.90.0 -> v0.91.0", r.stdout)     # newest release, never the rc
        self.assertIn("your own files: not touched", r.stdout)
        self.assertIn("first: assertions 1 -> 1, ALL PASS", r.stdout)
        self.assertIn("nothing written", r.stdout)
        self.assertIn("gentar/README.md:1:ours; pinned at v0.90.0", r.stdout)
        self.assertUntouched(before)

    def test_a_line_that_names_gentar_with_the_old_version_is_listed_wherever_it_is(self):
        (self.repo / "README.md").write_text("# ours\ntested with gentar v0.90.0\nour own v0.90.0\n")
        self.save("readme")
        said = self.update().stdout
        self.assertIn("README.md:2:tested with gentar v0.90.0", said)
        self.assertNotIn("our own v0.90.0", said)          # another program's version

    def test_write_makes_one_commit_and_leaves_the_working_files(self):
        head, before = git(self.repo, "rev-parse", "HEAD"), self.state()
        r = self.update("--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        new = "gentar/update-v0.91.0"
        self.assertEqual(git(self.repo, "rev-parse", new + "~1"), head)
        for f in ("run.sh", "plan.py", "dryrun.py", "release-gate.sh", "mirror.sh"):
            self.assertEqual(self.on(new, "gentar/" + f), self.kit(f).read_bytes()
                             if f != "run.sh" else subprocess.run(
                                 ["git", "-C", str(self.engine), "show",
                                  "v0.91.0:subject-template/gentar/run.sh"],
                                 capture_output=True, check=True).stdout, f)
        changed = git(self.repo, "diff", "--name-only", head, new).split()
        self.assertEqual(changed, ["gentar/plan.py", "gentar/run.sh"])
        self.assertIn("100755", git(self.repo, "ls-tree", new, "gentar/run.sh"))
        self.assertEqual(self.state()[1:], before[1:])
        git(self.repo, "checkout", "-q", new)
        r = self.update()
        self.assertEqual((r.returncode, "nothing to change" in r.stdout), (0, True), r.stderr)

    def test_an_adopter_without_the_command_is_updated_from_a_checkout(self):
        r = self.update("--to", "v0.91.0", "--write", script=self.engine / "bin/update-subject")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(git(self.repo, "rev-parse", "gentar/update-v0.91.0"))

    def test_an_optional_file_left_out_stays_out_and_a_new_one_is_added(self):
        (self.repo / "gentar/mirror.sh").unlink()
        self.save("no mirror")
        plan = self.kit("plan.py")
        plan.write_text(plan.read_text().replace(
            "KIT_FILES = {", 'KIT_FILES = {\n    "gentar/extra.sh": "subject-template/gentar/extra.sh",', 1))
        self.kit("extra.sh").write_text("#!/bin/sh\n")
        self.publish("v0.93.0")
        r = self.update("--write", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("added gentar/extra.sh", r.stdout)
        files = git(self.repo, "ls-tree", "-r", "--name-only", "gentar/update-v0.93.0").split()
        self.assertIn("gentar/extra.sh", files)
        self.assertNotIn("gentar/mirror.sh", files)

    # -- refusals: exit 2, nothing written

    def refused(self, needle, *args):
        before = self.state()
        r = self.update(*args)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(needle, r.stderr)
        self.assertUntouched(before)

    def test_an_edited_kit_file_is_refused_by_name(self):
        plan = self.repo / "gentar/plan.py"
        plan.write_text(plan.read_text() + "# mine\n")
        self.refused("gentar/plan.py: has uncommitted changes", "--write")
        said = self.update("--write").stderr          # each kind with the advice that fits it
        self.assertIn("Commit or undo the uncommitted changes", said)
        self.assertNotIn("copy back", said)
        self.save("edit")
        self.refused("gentar/plan.py: edited here", "--write")
        said = self.update("--write").stderr
        self.assertIn("copy back", said)
        self.assertNotIn("Commit or undo", said)

    def test_a_declared_edit_is_kept(self):
        gate = self.repo / "gentar/release-gate.sh"
        gate.write_text(gate.read_text() + "# mine\n")
        (self.repo / "gentar/policy.toml").write_text(
            '[check]\nallow_drift = ["gentar/release-gate.sh"]\n')
        self.save("own it")
        r = self.update("--write", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kept gentar/release-gate.sh", r.stdout)
        self.assertTrue(self.on("gentar/update-v0.91.0", "gentar/release-gate.sh").endswith(b"# mine\n"))

    def test_an_unknown_ref_and_a_taken_branch_are_refused(self):
        self.refused("gentar has no ref v9.9.9", "v9.9.9")
        self.refused("bad ref", "a;b")
        git(self.repo, "branch", "gentar/update-v0.91.0")
        self.refused("already exists", "--write")
        git(self.repo, "branch", "-D", "gentar/update-v0.91.0")
        git(self.repo, "branch", "gentar")        # said before the checks run, not after
        self.refused("a branch named gentar exists, so gentar/update-v0.91.0 cannot be made", "--write")
        git(self.repo, "branch", "-m", "gentar", "mine/x")
        self.refused("branches under mine/ exist", "--write", "--branch", "mine")

    def test_a_file_the_kit_gains_does_not_replace_one_of_yours(self):
        (self.repo / "gentar/extra.sh").write_text("#!/bin/sh\n# ours\n")
        self.save("our own extra.sh")
        plan = self.kit("plan.py")
        plan.write_text(plan.read_text().replace(
            "KIT_FILES = {", 'KIT_FILES = {\n    "gentar/extra.sh": "subject-template/gentar/extra.sh",', 1))
        self.kit("extra.sh").write_text("#!/bin/sh\n")
        self.publish("v0.93.0")
        self.refused("gentar/extra.sh\nRename yours", "--write", "--no-check")
        (self.repo / "gentar/extra.sh").write_text("#!/bin/sh\n")     # the same file is no clash
        self.save("the kit's, by chance")
        self.assertEqual(self.update("--write", "--no-check").returncode, 0)

    def test_a_ref_with_no_updater_says_what_to_run(self):
        (self.engine / "bin/update-subject").unlink()
        self.publish("v0.89.0")
        self.refused("bin/update-subject --repo", "v0.89.0")

    # -- a target that does not pass

    def test_a_target_that_breaks_a_suite_writes_nothing(self):
        schema = self.engine / "coordinator/gentar/toml_scenario.py"
        schema.write_text(schema.read_text().replace('_COMMAND_KEYS = {"command", "contains"}',
                                                     '_COMMAND_KEYS = {"command"}'))
        self.publish("v0.93.0")
        before = self.state()
        r = self.update("--write")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("first: ALL PASS -> FAILURE", r.stderr)
        self.assertUntouched(before)

    def test_a_suite_that_already_failed_does_not_block(self):
        suite = self.repo / "gentar/scenarios/first.toml"
        suite.write_text(SUITE.replace('contains = "hello"', 'contains = "bye"'))
        self.save("a red suite")
        r = self.update("--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fails as it did before the update", r.stdout)

    # -- interrupted

    def test_stopped_in_the_middle_there_is_no_branch_and_no_change(self):
        suite = self.repo / "gentar/scenarios/first.toml"
        suite.write_text(SUITE.replace("steps = [", 'steps = ["mkdir -p ~/ro/x", "touch ~/ro/x/f", '
                                                    '"chmod 555 ~/ro/x ~/ro", "sleep 60", '))
        self.save("a slow suite")
        before = self.state()
        p = subprocess.Popen([sys.executable, str(self.engine / "bin/update-subject"),
                              "--repo", str(self.repo), "--write"], env=self.env(),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in p.stdout:
            if line.startswith("checking"):
                break
        time.sleep(1)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 128 + signal.SIGTERM)
        self.assertEqual(self.state(), before)
        self.assertEqual(list((self.tmp / "t").iterdir()), [])

    def test_a_dry_run_removes_read_only_directories_too(self):
        suite = self.repo / "gentar/scenarios/first.toml"
        suite.write_text(SUITE.replace("steps = [", 'steps = ["mkdir -p ~/ro/x", "touch ~/ro/x/f", '
                                                    '"chmod 555 ~/ro/x ~/ro", '))
        r = self.check("v0.90.0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(list((self.tmp / "t").iterdir()), [])

    # -- the format number and its migrations

    def format_two(self, body=TO_2):
        (self.engine / "migrations/FORMAT").write_text("2\n")
        (self.engine / "migrations/to_2.py").write_text(body)
        self.publish("v0.93.0")

    def test_a_new_format_migrates_the_suites_and_keeps_comments(self):
        self.format_two()
        r = self.update("--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("scenario format 1 -> 2", r.stdout)
        self.assertIn("format 2, for a person: first.toml: decide something", r.stdout)
        self.assertIn("first: assertions 1 -> 1, ALL PASS", r.stdout)
        new = "gentar/update-v0.93.0"
        self.assertEqual(self.on(new, "gentar/scenarios/first.toml").decode(),
                         SUITE.replace("[oracle]", "[oracle]   # format two"))
        self.assertIn(b"\nformat = 2\n", self.on(new, "gentar/engine.toml"))
        git(self.repo, "checkout", "-q", new)
        self.refused("There is no way back", "v0.91.0")

    def test_a_missing_or_unsafe_migration_is_refused(self):
        self.format_two("def migrate(root):\n    p = root / 'gentar/policy.toml'\n"
                        "    p.write_text(p.read_text() + '# again\\n')\n")
        self.refused("changes files again when run twice", "--write")
        (self.engine / "migrations/to_2.py").write_text(
            "def migrate(root):\n    p = root / 'gentar/scenarios/first.toml'\n"
            "    p.write_text(p.read_text().replace('# why this suite exists\\n', ''))\n")
        self.publish("v0.94.0")
        self.refused("loses a comment of gentar/scenarios/first.toml", "--write")
        (self.engine / "migrations/to_2.py").unlink()
        self.publish("v0.95.0")
        self.refused("no migration to format 2", "--write")

    def migration_refused(self, needle, body):
        self.format_two("import re\ndef migrate(root):\n    s = root / 'gentar/scenarios/first.toml'\n"
                        "    t = s.read_text()\n" + body)
        self.refused(needle, "--write", "--no-check")

    def test_a_migration_may_not_weaken_a_suite_unsaid(self):
        self.migration_refused("verify.commands[].contains removed",
                               "    s.write_text(re.sub('contains = .*', '', t))\n")

    def test_a_migration_may_not_switch_a_suite_off_unsaid(self):
        self.migration_refused("scenario.bench_only added",
                               "    if 'bench_only' not in t:\n        s.write_text(t.replace("
                               "'[scenario]', '[scenario]\\nbench_only = \"x\"'))\n")

    def test_a_migration_may_not_touch_other_files(self):
        (self.repo / "main.go").write_text("package main\n")
        self.save("code")
        self.migration_refused("touches main.go", "    (root / 'main.go').write_text('x')\n")

    def test_a_migration_may_not_rewrite_a_kit_file(self):
        self.migration_refused("touches gentar/plan.py, which is not its to change",
                               "    (root / 'gentar/plan.py').write_text('x')\n")

    def test_a_migration_may_not_change_a_values_type_unsaid(self):
        suite = self.repo / "gentar/scenarios/first.toml"
        suite.write_text(suite.read_text() + "\n[extra]\nretries = 1\n")
        self.save("a number")
        # python holds 1 and True equal: the documents are compared with their types
        self.migration_refused("changes what gentar/scenarios/first.toml says without declaring it",
                               "    s.write_text(t.replace('retries = 1', 'retries = true'))\n")

    def test_a_migration_may_not_remove_a_file(self):
        self.migration_refused("removes gentar/hooks.py",
                               "    (root / 'gentar/hooks.py').unlink(missing_ok=True)\n")

    def test_a_migration_may_not_lose_one_of_two_equal_comments(self):
        (self.repo / "gentar/policy.toml").write_text(
            "[phase1]\n# same\nfloor = []  # same\n")
        self.save("comments")
        self.migration_refused("loses a comment of gentar/policy.toml",
                               "    p = root / 'gentar/policy.toml'\n"
                               "    p.write_text(p.read_text().replace('  # same', ''))\n")

    def test_a_migration_that_raises_is_a_refusal(self):
        self.migration_refused("failed: KeyError: 'x'", "    {}['x']\n")

    def test_a_declared_change_is_made_and_said(self):
        self.format_two("def migrate(root):\n    s = root / 'gentar/scenarios/first.toml'\n"
                        "    s.write_text(s.read_text().replace('\"hello\"', '\"hell\"'))\n"
                        "def expected(name, doc):\n"
                        "    for c in doc.get('verify', {}).get('commands', []):\n"
                        "        c['contains'] = 'hell'\n    return doc\n")
        r = self.update("--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        line = "changes what your files say: verify.commands[].contains changed (1 places)"
        self.assertIn(line, r.stdout)
        # the reviewer of a pull request sees the commit, not this output
        self.assertIn(line, git(self.repo, "log", "-1", "--format=%B", "gentar/update-v0.93.0"))

    def test_a_format_written_another_way_is_refused_not_broken(self):
        module, pin = self.module(), self.repo / "gentar/engine.toml"
        for line in ('"format" = 1', "  format = 1", "format = 0x1"):
            with self.subTest(line):
                pin.write_text(line + "\n")
                with self.assertRaisesRegex(module.Refuse, "write it as a plain line"):
                    module.set_format(self.repo, 2)
                self.assertEqual(pin.read_text(), line + "\n")
        pin.write_text("# ours\nformat = 1  # kept\n")
        module.set_format(self.repo, 2)
        self.assertEqual(pin.read_text(), "# ours\nformat = 2  # kept\n")

    def test_a_migration_may_not_miss_a_file_it_should_change(self):
        # the text edit looks for one spelling, and this suite uses another
        (self.repo / "gentar/scenarios/second.toml").write_text(
            SUITE.replace('name = "first"', 'name = "second"').replace('contains = "hello"', 'contains="hello"'))
        self.save("another spelling")
        self.format_two("def migrate(root):\n    for s in (root / 'gentar/scenarios').glob('*.toml'):\n"
                        "        s.write_text(s.read_text().replace('contains = \"hello\"', 'contains = \"hell\"'))\n"
                        "def expected(name, doc):\n"
                        "    for c in doc.get('verify', {}).get('commands', []):\n"
                        "        c['contains'] = 'hell'\n    return doc\n")
        self.refused("leaves gentar/scenarios/second.toml as it was", "--write", "--no-check")

    def test_a_dotted_key_is_not_a_table(self):
        mod = self.module()
        a, b = {"scenario": {"name": "x"}}, {"scenario.name": "x"}
        self.assertNotEqual(mod.exact(a), mod.exact(b))
        self.assertEqual(sorted(mod.differences(a, b)),
                         ['"scenario.name" added', "scenario.name removed"])
        self.assertNotEqual(mod.exact({"a": 1}), mod.exact({"a": True}))
        self.assertEqual(mod.exact({"a": 1, "b": 2}), mod.exact({"b": 2, "a": 1}))
        self.migration_refused('"scenario.name" added',
                               "    if 'scenario.name' not in t:\n"
                               "        s.write_text('\"scenario.name\" = \"x\"\\n' + t)\n")

    def test_a_suite_that_passed_and_is_now_unverified_is_worse(self):
        self.format_two("def migrate(root):\n    s = root / 'gentar/scenarios/first.toml'\n"
                        "    t = s.read_text()\n    if 'bench_only' not in t:\n"
                        "        s.write_text(t.replace('[scenario]', '[scenario]\\nbench_only = \"x\"'))\n"
                        "def expected(name, doc):\n    if 'scenario' in doc:\n"
                        "        doc['scenario']['bench_only'] = 'x'\n    return doc\n")
        before = self.state()
        r = self.update("--write")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("first: ALL PASS -> UNVERIFIED", r.stderr)
        self.assertUntouched(before)

    def test_the_migration_is_the_target_refs_own(self):
        self.format_two()
        (self.engine / "migrations/to_2.py").write_text("raise SystemError('the wrong one')\n")
        self.publish("v0.94.0")                 # what is checked out now
        r = self.update("--to", "v0.93.0", "--write", script=self.engine / "bin/update-subject")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(b"# format two", self.on("gentar/update-v0.93.0", "gentar/scenarios/first.toml"))

    # -- the adopter's checkout and configuration

    def test_going_back_needs_to_be_said(self):
        git(self.repo, "merge", "-q", "--ff-only", self.written())
        self.refused("older than v0.91.0", "v0.90.0", "--write")
        r = self.update("v0.90.0", "--back", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_repository_that_signs_never_gets_an_unsigned_commit(self):
        git(self.repo, "config", "commit.gpgsign", "true")
        git(self.repo, "config", "gpg.program", "false")
        self.refused("git commit failed", "--write", "--no-check")

    def test_line_ending_settings_are_not_an_edit(self):
        git(self.repo, "config", "core.autocrlf", "true")
        shutil.rmtree(self.repo / "gentar")
        git(self.repo, "checkout", "-q", "--", "gentar")
        self.assertIn(b"\r\n", (self.repo / "gentar/plan.py").read_bytes())
        r = self.update("--to", "v0.91.0", "--no-check", script=self.engine / "bin/update-subject")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_kit_file_deleted_here_is_restored_not_new(self):
        (self.repo / "gentar/dryrun.py").unlink()
        self.save("lost it")
        r = self.update("--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("restored gentar/dryrun.py: it was missing here", r.stdout)

    def test_a_red_suite_does_not_hide_a_new_failure(self):
        worse = self.module().got_worse
        def ran(verdict, rc=1):
            return {"rc": rc, "problems": set(), "verdicts": {"s": verdict}}
        self.assertEqual(worse(ran("3 FAILURES"), ran("9 FAILURES")), ["s: 3 FAILURES -> 9 FAILURES"])
        self.assertTrue(worse(ran("3 FAILURES"), ran("FAILURE (does not parse: x)")))
        self.assertEqual(worse(ran("3 FAILURES"), ran("3 FAILURES")), [])
        self.assertEqual(worse(ran("3 FAILURES"), ran("UNVERIFIED (x)", 0)), [])
        # nor does a check that was already red hide a new problem of its own
        was, now = ran("ALL PASS"), ran("ALL PASS")
        was["problems"], now["problems"] = {"check: a"}, {"check: a", "check: b"}
        self.assertEqual(worse(was, now), ["check: b"])

    def test_the_callers_settings_do_not_reach_the_checks(self):
        root = self.tmp / "said"
        (root / "gentar").mkdir(parents=True)
        (root / "gentar/run.sh").write_text(
            'echo "check: ${CI-}${GENTAR_ENGINE-}${GENTAR_DRYRUN_UNVERIFIED-}."\necho "plan: refused"\n'
            'echo "dryrun: refusing: x"\nprintf \'    work\\rs.toml: ALL PASS\\n\'\nexit 2\n')
        module = self.module()
        with unittest.mock.patch.dict(os.environ, CI="true", GENTAR_ENGINE="/x", GENTAR_DRYRUN_UNVERIFIED="ok"):
            ran = module.run_check(root, "0" * 40, self.tmp, "x")
        self.assertEqual(ran["problems"], {"check: .", "plan: refused", "dryrun: refusing: x"})
        self.assertEqual(ran["verdicts"], {})           # what a command printed after a \r is none

    def test_a_suite_that_ran_on_neither_side_is_not_called_no_worse(self):
        run = self.engine / "subject-template/gentar/dryrun.py"
        run.write_text("import sys\nsys.exit(2)\n")
        self.publish("v0.95.0")
        for f in ("run.sh", "dryrun.py", "plan.py", "release-gate.sh", "mirror.sh"):
            shutil.copy(self.kit(f), self.repo / "gentar" / f)
        self.save("already there")
        run.write_text("import sys\nsys.exit(2)   # still\n")
        self.publish("v0.96.0")
        r = self.update("--write")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("first: gave no verdict, before or after", r.stderr)

    def test_comments_are_found_where_toml_has_them(self):
        mod = self.module()
        self.assertEqual(mod.toml_comments(
            "# one\na = \"x # no \\\" # no\"  # two\nb = '''\n# no\n'''\nc = '\\' # three\n"
            "d = \"\"\"\\\"\"\" # no\n\"\"\" # four"), ["# one", "# two", "# three", "# four"])
        # a multi-line string may end in quotes of its own
        self.assertEqual(mod.toml_comments("a = '''say 'x''''  # one\nb = \"\"\"\"y\"\"\"\"\" # two\nc = '' # three"),
                         ["# one", "# two", "# three"])

    def module(self):
        path = str(ROOT / "bin" / "update-subject")
        loader = importlib.machinery.SourceFileLoader("update_subject", path)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("update_subject", loader))
        sys.dont_write_bytecode, was = True, sys.dont_write_bytecode
        try:
            loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = was
        return mod

    def check(self, ref):
        return subprocess.run(["/bin/bash", "gentar/run.sh", "--check"], cwd=self.repo,
                              env=self.env(GENTAR_REF=ref), capture_output=True, text=True)

    def test_a_format_mismatch_is_refused_both_ways(self):
        self.format_two()
        r = self.check("v0.93.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("migrate them with gentar/run.sh --update", r.stderr)
        (self.repo / "gentar/engine.toml").write_text("format = 2\n")
        r = self.check("v0.90.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("they need a newer gentar", r.stderr)
        # and a bench run stops there, before any image is built
        r = subprocess.run(["/bin/bash", "gentar/run.sh", "first"], cwd=self.repo,
                           env=self.env(GENTAR_REF="v0.90.0", GENTAR_BENCH_HOST="b",
                                        GENTAR_BENCH_USER="u"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("they need a newer gentar", r.stderr)

    # -- the notice

    def test_check_says_that_a_newer_release_is_out(self):
        r = self.check("v0.90.0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("gentar v0.91.0 is out; this repository pins v0.90.0", r.stderr)
        git(self.repo, "merge", "-q", "--ff-only", self.written())
        r = self.check("v0.91.0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("is out", r.stderr)                      # an rc is not news

    def written(self):
        r = self.update("--write", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return "gentar/update-v0.91.0"



def old_python():
    """An interpreter older than 3.11 on this machine, or None (CI has none)."""
    for name in ("python3.10", "python3.9", "/usr/bin/python3"):
        path = shutil.which(name)
        if path and subprocess.run([path, "-c", "import sys; sys.exit(sys.version_info >= (3, 11))"],
                                   capture_output=True).returncode == 0:
            return path
    return None


@unittest.skipUnless(HAVE and sys.version_info >= (3, 11) and old_python(),
                     "needs a checkout, and a python older than 3.11 beside this one")
class OldPythonTest(unittest.TestCase):
    """`python3` is often an old one (3.9 on macOS) with a newer one beside it:
    the kit's programs restart under the newer one, and so must the update."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def help_under(self, path):
        return subprocess.run([old_python(), str(ROOT / "bin" / "update-subject"), "--help"],
                              env={"PATH": path}, capture_output=True, text=True)

    def test_it_restarts_under_a_newer_python_on_PATH(self):
        os.symlink(sys.executable, self.tmp / "python3.19")      # the newest name it looks for
        r = self.help_under(str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--write", r.stdout)

    def test_alone_it_says_which_python_it_is_and_what_to_install(self):
        if subprocess.run([old_python(), "-c", "import tomli"], capture_output=True).returncode == 0:
            self.skipTest("the old python has tomli: it runs the update itself")
        r = self.help_under(str(self.tmp))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertRegex(r.stderr, r"this is python 3\.\d+ \(.+\), and no python3\.11 or newer is on PATH")


if __name__ == "__main__":
    unittest.main()
