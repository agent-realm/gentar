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
HAVE = (ROOT / "kit" / "run.sh").exists() and (ROOT / "bin" / "update-subject").exists()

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

TO_3 = """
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
        for d in ("kit", "subject-template", "coordinator", "bin", "migrations"):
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
        self.pin("v0.90.0")
        self.save("adopt")
        run = self.kit("run.sh")
        run.write_text(run.read_text() + "\n# a newer kit\n")
        self.publish("v0.91.0")
        self.publish("v0.92.0-rc1")

    def kit(self, name):
        return self.engine / "subject-template/gentar" / name

    def pin(self, tag, fmt=2):
        (self.repo / "gentar/engine.toml").write_text(
            f'# ours\nref = "{tag}"\ncommit = "{git(self.engine, "rev-parse", tag)}"\nformat = {fmt}\n')

    def publish(self, tag):
        own = self.kit("engine.toml")
        own.write_text(re.sub(r'(?m)^ref = .*', f'ref = "{tag.split("-")[0]}"', own.read_text()))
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
                {str(p): p.read_bytes() for p in (self.repo / "gentar").rglob("*")
                 if p.is_file() and ".engine" not in p.parts})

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
        for f in ("run.sh", "release-gate.sh", "mirror.sh"):
            self.assertEqual(self.on(new, "gentar/" + f), self.kit(f).read_bytes(), f)
        self.assertEqual(self.on(new, "gentar/engine.toml").decode(),
                         f'# ours\nref = "v0.91.0"\ncommit = "{git(self.engine, "rev-parse", "v0.91.0")}"\n'
                         "format = 2\n")
        changed = git(self.repo, "diff", "--name-only", head, new).split()
        self.assertEqual(changed, ["gentar/engine.toml", "gentar/run.sh"])
        self.assertIn("100755", git(self.repo, "ls-tree", new, "gentar/run.sh"))
        self.assertEqual(self.state()[1:], before[1:])
        git(self.repo, "checkout", "-q", new)
        r = self.update()
        self.assertEqual((r.returncode, "nothing to change" in r.stdout), (0, True), r.stderr)

    def test_an_update_to_a_branch_pins_its_commit_not_its_name(self):
        # A branch moves: pinned by name, every later run would stop at "is now commit".
        r = self.update("main", "--write", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tip = git(self.engine, "rev-parse", "main")
        self.assertIn(f'\nref = "{tip}"\ncommit = "{tip}"\n',
                      self.on("gentar/update-main", "gentar/engine.toml").decode())

    def test_a_pin_in_single_quotes_is_moved_too(self):
        pin = self.repo / "gentar/engine.toml"
        pin.write_text(pin.read_text().replace('"', "'"))
        self.save("single quotes")
        r = self.update("--write", "--no-check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('# ours\nref = "v0.91.0"\ncommit = "', self.on("gentar/update-v0.91.0", "gentar/engine.toml").decode())

    def test_an_uncommitted_pin_is_refused(self):
        pin = self.repo / "gentar/engine.toml"
        pin.write_text(pin.read_text().replace("# ours", "# ours, edited"))
        self.refused("gentar/engine.toml: has uncommitted changes", "--write")
        said = self.update("--write").stderr           # the pin is the repository's own:
        self.assertIn("Commit or undo the uncommitted changes", said)
        self.assertNotIn("copy back", said)            # there is no gentar copy to put back

    def test_an_adopter_without_the_command_is_updated_from_a_checkout(self):
        r = self.update("--to", "v0.91.0", "--write", script=self.engine / "bin/update-subject")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(git(self.repo, "rev-parse", "gentar/update-v0.91.0"))

    def test_an_optional_file_left_out_stays_out_and_a_new_one_is_added(self):
        (self.repo / "gentar/mirror.sh").unlink()
        self.save("no mirror")
        plan = self.engine / "kit/plan.py"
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
        gate = self.repo / "gentar/release-gate.sh"
        gate.write_text(gate.read_text() + "# mine\n")
        self.refused("gentar/release-gate.sh: has uncommitted changes", "--write")
        said = self.update("--write").stderr          # each kind with the advice that fits it
        self.assertIn("Commit or undo the uncommitted changes", said)
        self.assertNotIn("copy back", said)
        self.save("edit")
        self.refused("gentar/release-gate.sh: edited here", "--write")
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
        plan = self.engine / "kit/plan.py"
        plan.write_text(plan.read_text().replace(
            "KIT_FILES = {", 'KIT_FILES = {\n    "gentar/extra.sh": "subject-template/gentar/extra.sh",', 1))
        self.kit("extra.sh").write_text("#!/bin/sh\n")
        self.publish("v0.93.0")
        self.refused("gentar/extra.sh\nRename yours", "--write", "--no-check")
        (self.repo / "gentar/extra.sh").write_text("#!/bin/sh\n")     # the same file is no clash
        self.save("the kit's, by chance")
        self.assertEqual(self.update("--write", "--no-check").returncode, 0)

    def test_a_ref_with_no_updater_says_how_to_go_back(self):
        (self.engine / "bin/update-subject").unlink()
        self.publish("v0.89.0")
        self.refused("revert the commit that moved this repository", "v0.89.0")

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

    # -- out of the repository: format 1 to 2

    def copied_layout(self):
        """A release of the layout before format 2, and an adopter of it."""
        at = self.engine / "subject-template/gentar"
        for p in (self.engine / "kit").iterdir():
            if p.is_file():
                shutil.copy(p, at / p.name)
        shutil.move(self.engine / "kit", self.tmp / "kit")
        (at / "engine.toml").rename(self.tmp / "engine.toml")
        run, plan = at / "run.sh", at / "plan.py"
        run.write_text(run.read_text().replace(
            "REF=${GENTAR_KIT_REF:-${GENTAR_REF:-}}\n", "REF=${GENTAR_REF:-v0.80.0}\n"))
        plan.write_text(plan.read_text().replace(
            "KIT_FILES = {", 'KIT_FILES = {\n    "gentar/plan.py": "subject-template/gentar/plan.py",\n'
            '    "gentar/dryrun.py": "subject-template/gentar/dryrun.py",', 1))
        (self.engine / "migrations/FORMAT").write_text("1\n")
        git(self.engine, "add", "-A")
        git(self.engine, "commit", "-q", "-m", "v0.80.0")
        git(self.engine, "tag", "v0.80.0")
        for f in ("run.sh", "plan.py", "dryrun.py", "release-gate.sh", "mirror.sh"):
            shutil.copy(at / f, self.repo / "gentar" / f)
        (self.repo / "gentar/engine.toml").unlink()
        (self.repo / "ci.yml").write_text("run: python3 gentar/plan.py plan\n")
        self.save("the copied layout")
        git(self.engine, "checkout", "-q", "main~1")

    def test_the_copies_leave_the_repository(self):
        self.copied_layout()
        r = self.update("v0.91.0", "--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("gentar v0.80.0 -> v0.91.0", r.stdout)
        self.assertIn("scenario format 1 -> 2", r.stdout)
        self.assertIn("ci.yml:1 names gentar/plan.py, which is not here any more: "
                      "use gentar/run.sh --plan", r.stdout)
        self.assertIn("first: assertions 1 -> 1, ALL PASS", r.stdout)
        self.assertIn("your own files: not touched", r.stdout)
        new = "gentar/update-v0.91.0"
        self.assertEqual(git(self.repo, "ls-tree", "-r", "--name-only", new, "gentar/").split(),
                         ["gentar/" + f for f in (
                             ".gitignore", "README.md", "engine.toml", "hooks.py", "mirror.sh",
                             "policy.toml", "release-gate.sh", "run.sh", "scenarios/first.toml")])
        self.assertEqual(self.on(new, "gentar/scenarios/first.toml").decode(), SUITE)
        git(self.repo, "checkout", "-q", new)
        r = self.check("v0.91.0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_an_edited_run_sh_cannot_become_the_starter(self):
        self.copied_layout()
        run = self.repo / "gentar/run.sh"
        run.write_text(run.read_text() + "# mine\n")
        (self.repo / "gentar/policy.toml").write_text('[check]\nallow_drift = ["gentar/run.sh"]\n')
        self.save("own it")
        self.refused("it has to become gentar's starter", "v0.91.0", "--write", "--no-check")

    def test_an_edited_copy_that_is_not_run_any_more_is_said(self):
        self.copied_layout()
        dry = self.repo / "gentar/dryrun.py"
        dry.write_text(dry.read_text() + "# mine\n")
        (self.repo / "gentar/policy.toml").write_text('[check]\nallow_drift = ["gentar/dryrun.py"]\n')
        self.save("own it")
        r = self.update("v0.91.0", "--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kept gentar/dryrun.py: your edited copy, but gentar does not run it", r.stdout)

    # -- the format number and its migrations

    def format_two(self, body=TO_3):
        (self.engine / "migrations/FORMAT").write_text("3\n")
        (self.engine / "migrations/to_3.py").write_text(body)
        self.publish("v0.93.0")

    def test_a_new_format_migrates_the_suites_and_keeps_comments(self):
        self.format_two()
        r = self.update("--write")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("scenario format 2 -> 3", r.stdout)
        self.assertIn("format 3, for a person: first.toml: decide something", r.stdout)
        self.assertIn("first: assertions 1 -> 1, ALL PASS", r.stdout)
        new = "gentar/update-v0.93.0"
        self.assertEqual(self.on(new, "gentar/scenarios/first.toml").decode(),
                         SUITE.replace("[oracle]", "[oracle]   # format two"))
        self.assertIn(b"\nformat = 3\n", self.on(new, "gentar/engine.toml"))
        git(self.repo, "checkout", "-q", new)
        self.refused("There is no way back", "v0.91.0")

    def test_a_missing_or_unsafe_migration_is_refused(self):
        self.format_two("def migrate(root):\n    p = root / 'gentar/policy.toml'\n"
                        "    p.write_text(p.read_text() + '# again\\n')\n")
        self.refused("changes files again when run twice", "--write")
        (self.engine / "migrations/to_3.py").write_text(
            "def migrate(root):\n    p = root / 'gentar/scenarios/first.toml'\n"
            "    p.write_text(p.read_text().replace('# why this suite exists\\n', ''))\n")
        self.publish("v0.94.0")
        self.refused("loses a comment of gentar/scenarios/first.toml", "--write")
        (self.engine / "migrations/to_3.py").unlink()
        self.publish("v0.95.0")
        self.refused("no migration to format 3", "--write")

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
        self.migration_refused("touches gentar/release-gate.sh, which is not its to change",
                               "    (root / 'gentar/release-gate.sh').write_text('x')\n")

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
        (self.engine / "migrations/to_3.py").write_text("raise SystemError('the wrong one')\n")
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
        self.assertIn(b"\r\n", (self.repo / "gentar/run.sh").read_bytes())
        r = self.update("--to", "v0.91.0", "--no-check", script=self.engine / "bin/update-subject")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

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

    def test_a_drift_gate_that_fails_is_a_problem_and_what_it_says_is_not(self):
        root = self.tmp / "said"
        (root / "gentar").mkdir(parents=True)
        (root / "gentar/run.sh").write_text(
            "echo 'surface: 1 assertion(s) changed or removed, with the reason  x: y'\n"
            "echo \"surface: problem: 'cmd: a' has no suite\"\necho 'surface: refused: b'\n"
            "echo 'surface: 1 item(s), 0 with a suite'\necho 'check: FAILED (see above)'\nexit 1\n")
        ran = self.module().run_check(root, "0" * 40, self.tmp, "x")
        self.assertEqual(ran["problems"], {"surface: problem: 'cmd: a' has no suite", "surface: refused: b"})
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
        run = self.engine / "kit/dryrun.py"
        run.write_text("import sys\nsys.exit(2)\n")
        self.publish("v0.95.0")
        for f in ("run.sh", "release-gate.sh", "mirror.sh"):
            shutil.copy(self.kit(f), self.repo / "gentar" / f)
        self.pin("v0.95.0")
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
        self.pin("v0.90.0", 3)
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
