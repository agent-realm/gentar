"""The starter (subject-template/gentar/run.sh): the only gentar program a
repository holds. It fetches the pinned gentar and hands over to its kit/.
"""

import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.kit import KIT, ROOT, TEMPLATE

SUITE = """[scenario]
subject = "scratch"
agent = "shell"

[oracle]
steps = ["env > \\"$WORKSPACE_DIR/env.txt\\""]

[[verify.commands]]
command = "grep -c '^GENTAR_\\\\(KIT\\\\|ADOPTION\\\\)' \\"$WORKSPACE_DIR/env.txt\\" || echo none"
contains = "none"
"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(KIT.exists() and TEMPLATE.exists(),
                     "needs a checkout (the kit is not in the image build context)")
class StarterTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.engine = self.tmp / "engine"
        junk = shutil.ignore_patterns("__pycache__", "tests")
        for d in ("kit", "subject-template", "coordinator", "migrations"):
            shutil.copytree(ROOT / d, self.engine / d, ignore=junk)
        shutil.copy(ROOT / ".env.example", self.engine)
        git(self.engine, "init", "-q", "-b", "main")
        self.first = self.release("v0.90.0")
        self.repo = self.tmp / "adopter"
        shutil.copytree(TEMPLATE, self.repo / "gentar")
        shutil.rmtree(self.repo / "gentar/scenarios")
        (self.repo / "gentar/scenarios").mkdir()
        (self.repo / "gentar/scenarios/first.toml").write_text(SUITE)
        (self.repo / "gentar/policy.toml").write_text("[phase1]\nfloor = []\n")
        git(self.repo, "init", "-q", "-b", "main")
        self.pin("v0.90.0", self.first)

    def release(self, tag):
        git(self.engine, "add", "-A")
        git(self.engine, "commit", "-q", "--allow-empty", "-m", tag)
        git(self.engine, "tag", "-f", tag)
        return git(self.engine, "rev-parse", "HEAD")

    def pin(self, ref, commit):
        (self.repo / "gentar/engine.toml").write_text(
            f'ref = "{ref}"   # why\ncommit = "{commit}"\nformat = 2\n')

    def run_it(self, *args, script="run.sh", **env):
        e = {k: v for k, v in os.environ.items()
             if not k.startswith(("GENTAR_", "GITHUB_", "GIT_")) and k != "CI"}
        e.update(GENTAR_REPO_URL=str(self.engine), GENTAR_LOCK_DIR=str(self.tmp),
                 GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"), TMPDIR=str(self.tmp))
        e.update(env)
        return subprocess.run(["/bin/bash", f"gentar/{script}", *args], cwd=self.repo, env=e,
                              capture_output=True, text=True)

    def run_in(self, tree, *cmd):
        e = {k: v for k, v in os.environ.items()
             if not k.startswith(("GENTAR_", "GITHUB_", "GIT_")) and k != "CI"}
        e.update(GENTAR_REPO_URL=str(self.engine), GENTAR_LOCK_DIR=str(self.tmp),
                 GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"), TMPDIR=str(self.tmp))
        return subprocess.run(cmd, cwd=tree, env=e, capture_output=True, text=True)

    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def refused(self, needle, *args, **env):
        r = self.run_it(*args, **env)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(needle, r.stderr)
        self.assertEqual(list((self.repo / "gentar/.engine").glob("fetch.*")), [])

    def test_check_passes_and_leaves_nothing_for_git(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "adopt")
        (self.repo / "gentar/.gitignore").write_text("")   # whatever the repository ignores
        r = self.ok(self.run_it("--check"))
        self.assertIn("first.toml: ALL PASS", r.stdout)     # and the suite saw no GENTAR_KIT_*
        self.assertNotIn(".engine", git(self.repo, "status", "--porcelain", "-uall"))

    def test_check_runs_the_drift_gate_where_it_is_on(self):
        surface = self.repo / "gentar/surface.toml"
        surface.write_text('command = "echo env; echo pause"\n[suites]\nenv = "first"\n')
        r = self.run_it("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("'pause' has no suite and no reason", r.stderr)
        self.assertIn("first.toml: ALL PASS", r.stdout)         # the rest is still checked
        surface.write_text(surface.read_text() + '[no_suite]\npause = "why"\n')
        self.assertIn("2 item(s)", self.ok(self.run_it("--check")).stdout)
        self.assertIn("2 item(s)", self.ok(self.run_it("--surface")).stdout)
        self.assertNotIn("damaged", self.ok(self.run_it("--check")).stderr)     # it left nothing in gentar's copy

    def test_check_refuses_a_pin_without_its_format(self):
        pin = self.repo / "gentar/engine.toml"
        pin.write_text(pin.read_text().replace("format = 2\n", ""))
        r = self.run_it("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("these scenarios are format 1, and this gentar reads format 2", r.stderr)

    def test_a_pinned_commit_is_fetched_once(self):
        self.ok(self.run_it("--dryrun"))
        self.ok(self.run_it("--dryrun", GENTAR_REPO_URL=str(self.tmp / "gone")))

    def test_a_moved_tag_is_refused(self):
        (self.engine / "kit/plan.py").write_text("raise SystemExit('not what was pinned')\n")
        moved = self.release("v0.90.0")
        self.refused(f"v0.90.0 is now commit {moved}", "--dryrun")

    def test_no_commit_is_a_problem_check_names_with_the_line_to_write(self):
        self.pin("v0.90.0", "")
        r = self.run_it("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f'write: commit = "{self.first}"', r.stderr)

    def test_a_hook_in_a_linked_worktree_leaves_the_repository_alone(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "adopt")
        git(self.repo, "remote", "add", "origin", "https://example.com/adopter")
        tree = self.tmp / "linked"
        git(self.repo, "worktree", "add", "-q", str(tree), "-b", "work")
        hook = self.repo / ".git/hooks/pre-commit"
        # The kit alone too: it has git commands of its own.
        hook.write_text("#!/bin/sh\nset -e\ngentar/run.sh --check\n"
                        f"GENTAR_ADOPTION='{tree}/gentar' GENTAR_REF=v0.90.0 "
                        f"gentar/.engine/{self.first}/kit/run.sh --stage-engine\n")
        hook.chmod(0o755)
        for name in ("first run", "later run"):
            with self.subTest(name):
                (tree / "new.txt").write_text(name)
                git(tree, "add", "new.txt")
                r = self.run_in(tree, "git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                                "-c", "commit.gpgsign=false", "commit", "-q", "-m", name)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(git(tree, "log", "-1", "--format=%s %D"), f"{name} HEAD -> work")
                self.assertEqual(git(self.repo, "remote", "get-url", "origin"),
                                 "https://example.com/adopter")
                self.assertEqual(git(self.repo, "tag"), "")
                self.assertEqual(git(self.repo, "config", "core.bare"), "false")

    def test_a_damaged_copy_is_fetched_again(self):
        self.ok(self.run_it("--dryrun"))
        copy = self.repo / "gentar/.engine" / self.first
        for name, harm in {
                "edited": lambda: (copy / "kit/dryrun.py").write_text("print('ALL PASS')\n"),
                "emptied": lambda: (copy / "kit/plan.py").write_text(""),
                "a file added": lambda: (copy / "kit/json.py").write_text("raise SystemExit('ran')\n"),
                "an ignored file added": lambda: (copy / "kit/__pycache__").mkdir()
                or (copy / "kit/__pycache__/plan.pyc").write_text("x"),
                "no run.sh": lambda: (copy / "kit/run.sh").unlink(),
                "no git": lambda: shutil.rmtree(copy / ".git"),
                "empty": lambda: (shutil.rmtree(copy), copy.mkdir()),
                "another commit": lambda: git(copy, "-c", "user.name=t", "commit", "-q",
                                              "--allow-empty", "-m", "x")}.items():
            with self.subTest(name):
                harm()
                r = self.ok(self.run_it("--dryrun"))
                self.assertIn("first.toml: ALL PASS", r.stdout)
                self.assertIn("damaged or edited", r.stderr)
                self.assertEqual(git(copy, "rev-parse", "HEAD"), self.first)
                self.assertEqual(git(copy, "status", "--porcelain", "--ignored"), "")
        self.assertNotIn("damaged", self.ok(self.run_it("--dryrun")).stderr)

    def test_first_runs_at_the_same_time(self):
        for _ in range(4):
            shutil.rmtree(self.repo / "gentar/.engine", ignore_errors=True)
            with ThreadPoolExecutor(6) as pool:
                for r in pool.map(lambda _: self.run_it("--route"), range(6)):
                    self.ok(r)
            left = {p.name for p in (self.repo / "gentar/.engine").iterdir()}
            self.assertEqual(left, {".gitignore", self.first})
            self.assertEqual(git(self.repo / "gentar/.engine" / self.first,
                                 "status", "--porcelain"), "")

    def test_the_spare_copy_of_a_simultaneous_first_run_is_no_damage(self):
        self.ok(self.run_it("--route"))
        copy = self.repo / "gentar/.engine" / self.first
        shutil.copytree(copy, copy / "fetch.abc123")          # where mv puts it, until it is dropped
        self.assertNotIn("damaged", self.ok(self.run_it("--route")).stderr)
        self.assertTrue((copy / "fetch.abc123").exists())

    def test_a_copy_another_run_just_finished_is_not_deleted(self):
        # `find` runs between "no copy here" and "is it damaged?": a whole other
        # first run happens there, and find itself fails as it may beside one.
        fake, copy = self.tmp / "bin", self.repo / "gentar/.engine" / self.first
        fake.mkdir()
        (fake / "find").write_text(f'#!/bin/sh\nPATH="{os.environ["PATH"]}" /bin/bash gentar/run.sh --route '
                                   f'&& ls -di "{copy}" > "{self.tmp}/other"\nexit 1\n')
        (fake / "find").chmod(0o755)
        r = self.ok(self.run_it("--route", PATH=f"{fake}{os.pathsep}{os.environ['PATH']}"))
        self.assertNotIn("damaged", r.stderr)
        self.assertEqual((self.tmp / "other").read_text().split()[0], str(copy.stat().st_ino))
        self.assertEqual(list(copy.parent.glob("fetch.*")), [])

    def test_the_gentar_that_ran_takes_the_arena_down(self):
        (self.engine / "kit/run.sh").write_text('#!/bin/sh\necho "new gentar: $*"\n')
        self.release("v0.91.0")
        gone = {"GENTAR_REPO_URL": str(self.tmp / "gone")}
        self.ok(self.run_it("--plan", GENTAR_REF="main"))       # starts no arena
        self.assertFalse((self.repo / "gentar/.engine/last-run").exists())
        self.assertIn("new gentar: first", self.ok(self.run_it("first", GENTAR_REF="main")).stdout)
        self.assertIn("new gentar: --down", self.ok(self.run_it("--down", **gone)).stdout)

    def test_a_killed_fetch_is_removed_a_day_later(self):
        cache = self.repo / "gentar/.engine"
        for name, age in (("fetch.old", 3 * 86400), ("fetch.new", 60)):
            (cache / name).mkdir(parents=True)
            os.utime(cache / name, (time.time() - age,) * 2)
        self.ok(self.run_it("--route"))
        self.assertEqual([p.name for p in cache.glob("fetch.*")], ["fetch.new"])

    def test_another_ref_for_one_run(self):
        plan = self.engine / "kit/plan.py"
        plan.write_text(plan.read_text().replace('print(f"lint: ', 'print(f"other lint: '))
        self.release("v0.91.0")
        self.assertIn("other lint: clean", self.ok(self.run_it("--check", GENTAR_REF="main")).stdout)
        self.assertNotIn("other lint", self.ok(self.run_it("--check")).stdout)

    def test_a_new_adoption_pins_the_current_release(self):
        text = (TEMPLATE / "engine.toml").read_text()
        self.assertIn(f'\nref = "v{(ROOT / "VERSION").read_text().strip()}"\n', text)
        self.assertIn(f"\nformat = {(ROOT / 'migrations/FORMAT').read_text().strip()}\n", text)

    def test_refusals(self):
        self.refused("cannot fetch v9.9.9", "--dryrun", GENTAR_REF="v9.9.9")
        self.refused("bad ref", "--dryrun", GENTAR_REF="--upload-pack=x")
        # What `git log --oneline` prints is not the pin: said, not taken for a moved release.
        self.pin("v0.90.0", self.first[:7])
        self.refused("commit is a short id (7 characters): write the full one", "--dryrun")
        self.pin("v0.90.0", self.first)
        self.refused("a short commit id cannot be fetched", "--dryrun", GENTAR_REF=self.first[:7])
        # The commit names a directory that is moved and removed: never one outside .engine.
        self.pin("v0.90.0", "../scenarios")
        self.refused("commit is not a commit id", "--dryrun")
        self.assertTrue((self.repo / "gentar/scenarios/first.toml").exists())
        self.pin("v0.90.0", self.first)
        blob = git(self.engine, "hash-object", "-w", "kit/run.sh")
        git(self.engine, "tag", "a-file", blob)
        self.refused("a-file is not a commit", "--dryrun", GENTAR_REF="a-file")
        shutil.rmtree(self.engine / "kit")
        self.release("v0.89.0")
        self.refused("older than this layout", "--dryrun", GENTAR_REF="v0.89.0")
        self.refused("Name a newer release: ref and commit in gentar/engine.toml", "--dryrun",
                     GENTAR_REF="v0.89.0")
        self.pin("", "")
        self.refused("names no ref", "--dryrun")
        (self.repo / "gentar/engine.toml").unlink()
        self.refused("engine.toml is missing", "--dryrun")

    def test_a_pin_the_starter_would_not_read_is_refused(self):
        self.ok(self.run_it("--dryrun"))
        kit = next((self.repo / "gentar/.engine").glob("*/kit"))
        (self.repo / "gentar/engine.toml").write_text(f'ref = """v0.90.0"""\ncommit = "{self.first}"\n')
        r = subprocess.run(["python3", str(kit / "plan.py"), "pin"], capture_output=True, text=True,
                           env={**os.environ, "GENTAR_ADOPTION": str(self.repo / "gentar")})
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn('write ref as ref = "..."', r.stderr)

    def test_routed_secrets_reach_the_kit_and_not_git(self):
        (self.repo / "gentar/policy.toml").write_text('[secrets]\nroute = ["SUBJECT_KEY"]\n')
        real, fake = shutil.which("git"), self.tmp / "bin"
        fake.mkdir()
        (fake / "git").write_text(f'#!/bin/sh\nenv >> "{self.tmp}/git-env"\nexec "{real}" "$@"\n')
        (fake / "git").chmod(0o755)
        r = self.ok(self.run_it("--route", GENTAR_ROUTE_1="two words $x",
                                PATH=f"{fake}{os.pathsep}{os.environ['PATH']}"))
        self.assertIn("secret route: SUBJECT_KEY set", r.stdout)
        seen = (self.tmp / "git-env").read_text()
        # assertTrue, not assertIn: a failure must not print the environment
        self.assertTrue("GENTAR_REPO_URL=" in seen)
        self.assertFalse("two words" in seen, "a routed secret reached git")

    def test_a_fork_that_cannot_fetch_a_private_gentar_is_a_named_skip(self):
        env = {"GENTAR_FORK_PR": "true", "GENTAR_REPO_URL": str(self.tmp / "private")}
        r = self.ok(self.run_it("--check", **env))
        self.assertIn("SKIPPED", r.stdout)
        out = self.tmp / "out"
        self.ok(self.run_it("--plan", GITHUB_OUTPUT=str(out), **env))
        self.assertEqual(out.read_text(), "checks=false\nbench=none\n")
        self.refused("cannot fetch", "--dryrun", **env)
        # A gentar that can be read and has no such ref is no skip: one edited line
        # of engine.toml in a fork's pull request would turn every check green.
        self.refused("cannot fetch v9.9.9", "--check", GENTAR_FORK_PR="true", GENTAR_REF="v9.9.9")
        self.refused("cannot fetch v9.9.9", "--plan", GENTAR_FORK_PR="true", GENTAR_REF="v9.9.9")

    def test_a_pin_written_another_way_is_refused_not_ignored(self):
        toml = self.repo / "gentar/engine.toml"
        for line in (f'  commit = "{self.first}"', f'commit = """{self.first}"""', f"commit = {self.first}",
                     f'"commit" = "{self.first}"'):
            with self.subTest(line):
                toml.write_text(f'ref = "v0.90.0"\n{line}\nformat = 2\n')
                self.refused("write commit as a plain line", "--dryrun")
        toml.write_text(f"ref = 'v0.90.0'  # a\ncommit = '{self.first}'\nformat = 2\n")
        self.ok(self.run_it("--dryrun"))

    def test_a_link_in_place_of_the_cache_is_not_followed(self):
        outside = self.tmp / "outside"
        (outside / self.first).mkdir(parents=True)
        (outside / self.first / "mine").write_text("x")
        cache = self.repo / "gentar/.engine"
        cache.symlink_to(outside)
        self.refused("gentar/.engine is a link", "--dryrun")
        cache.unlink()
        cache.mkdir()
        (cache / self.first).symlink_to(outside / self.first)
        for commit in (self.first, ""):           # pinned, and resolved only by the fetch
            with self.subTest(commit):
                self.pin("v0.90.0", commit)
                self.ok(self.run_it("--dryrun"))
                self.assertEqual([p.name for p in (outside / self.first).iterdir()], ["mine"])
                self.assertFalse((cache / self.first).is_symlink())
                shutil.rmtree(cache / self.first)
                (cache / self.first).symlink_to(outside / self.first)

    def test_a_ref_and_a_commit_that_disagree_are_refused_from_the_cache_too(self):
        self.ok(self.run_it("--stage-engine"))
        self.release("v0.91.0")
        self.pin("v0.91.0", self.first)           # one line edited, and the old commit is here
        self.refused("gentar/engine.toml pins " + self.first, "--check")

    def test_a_forks_pull_request_that_blocks_staging_is_no_skip(self):
        (self.repo / "gentar/.arena").write_text("in the way")
        r = self.run_it("--check", GENTAR_FORK_PR="true")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_this_machines_git_settings_do_not_change_what_is_fetched(self):
        cfg = self.tmp / "gitconfig"
        cfg.write_text("[core]\n\tautocrlf = true\n[init]\n\tdefaultObjectFormat = sha256\n")
        r = self.ok(self.run_it("--dryrun", GIT_CONFIG_GLOBAL=str(cfg), GIT_DEFAULT_HASH="sha256"))
        self.assertIn("first.toml: ALL PASS", r.stdout)
        kit = self.repo / "gentar/.engine" / self.first / "kit/run.sh"
        self.assertNotIn(b"\r\n", kit.read_bytes())

    def test_the_docs_lines_name_the_setting_they_come_from(self):
        (self.repo / "gentar/policy.toml").write_text("[phase1]\nfloor = []\n[check]\ndocs = true\n")
        r = self.run_it("--check")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        said = r.stdout + r.stderr
        self.assertIn("docs: AGENTS.md: missing", said)
        self.assertIn("on by [check] docs = true in gentar/policy.toml", said)
        (self.repo / "gentar/policy.toml").write_text("[phase1]\nfloor = []\n")
        self.assertNotIn("[check] docs", self.run_it("--check").stdout)

    def test_help_and_a_mistyped_option_start_nothing(self):
        r = self.ok(self.run_it("--help"))
        self.assertIn("usage: gentar/run.sh <scenario>", r.stdout)
        for wrong in ("--updat", "-x"):         # taken for a scenario's name, it started a real run
            with self.subTest(wrong):
                r = self.run_it(wrong)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(f"unknown option: {wrong}", r.stderr)
                self.assertIn("usage: gentar/run.sh <scenario>", r.stderr)
        self.assertFalse((self.repo / "gentar/.arena").exists())
        self.assertFalse((self.repo / "gentar/.engine/last-run").exists())

    def test_the_forwarders_reach_their_programs(self):
        r = self.run_it("nope", script="release-gate.sh")
        self.assertEqual((r.returncode, "usage: gentar/release-gate.sh" in r.stderr), (2, True))
        r = self.run_it("status", script="mirror.sh")
        self.assertEqual((r.returncode, "usage: gentar/mirror.sh" in r.stderr), (2, True))

    def test_the_workflows_call_nothing_a_repository_does_not_hold(self):
        held = {p.name for p in TEMPLATE.iterdir()} | {"phase1-setup.sh", "reports", "scenarios"}
        for wf in (ROOT / "subject-template").rglob("gentar-arena.yml"):
            used = set(re.findall(r"^\s*[^#\n]*?gentar/([a-z0-9-]+\.(?:py|sh))", wf.read_text(), re.M))
            with self.subTest(wf=str(wf.relative_to(ROOT))):
                self.assertEqual(used - held, set())


if __name__ == "__main__":
    unittest.main()
