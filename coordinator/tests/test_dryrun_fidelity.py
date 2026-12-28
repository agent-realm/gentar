"""The dry-run describes a bench, not the host it happens to run on.

Two gaps the first adopter hit on a GitHub-hosted runner (claude-playbooks):
prepare() ran for a suite it does not stand in for, and its build shadowed
what that suite installed; and an install landed in a writable
/usr/local/bin — outside the scratch home — where a bench (unprivileged)
could never write. Driven through the real dryrun.py with the engine's own
scenario parser, in a scratch adoption.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "subject-template" / "gentar"
ENGINE = ROOT / "coordinator"

SUITE = """[scenario]
name = "{name}"
subject = "fid"
[oracle]
steps = [{steps}]
[[verify.commands]]
command = "true"
"""

HOOKS = """
import os
SKIP_STEP_SUBSTR = ("make build",)
def prepare(env):
    with open(os.environ["PREPARE_LOG"], "a") as f:
        f.write(os.path.basename(env["WORKSPACE_DIR"]) + "\\n")
"""


class _ScratchAdoption(unittest.TestCase):
    """A scratch adoption with the kit's dryrun.py (and plan.py, which
    stages its workspace as run.sh stages the bench's); no tests of its own."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # The dry-run keeps the scratch home of a suite that fails, and many
        # fail here on purpose: they go with this test's own directory.
        old = os.environ.get("TMPDIR")
        self.addCleanup(lambda: os.environ.pop("TMPDIR", None) if old is None
                        else os.environ.__setitem__("TMPDIR", old))
        os.environ["TMPDIR"] = str(self.tmp)
        repo = self.tmp / "repo"
        (repo / "gentar" / "scenarios").mkdir(parents=True)
        for f in ("dryrun.py", "plan.py"):
            shutil.copy(KIT / f, repo / "gentar" / f)
        self.repo = repo
        self.log = self.tmp / "prepare.log"
        self.log.touch()

    def suite(self, name, steps):
        (self.repo / "gentar" / "scenarios" / f"{name}.toml").write_text(
            SUITE.format(name=name, steps=", ".join(f'"{s}"' for s in steps)))

    def dryrun(self, *paths, **env):
        e = dict(os.environ, GENTAR_ENGINE=str(ENGINE), PREPARE_LOG=str(self.log),
                 GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "nonexistent"))
        e.update(env)
        return subprocess.run([sys.executable, "gentar/dryrun.py", *paths],
                              cwd=self.repo, env=e, capture_output=True, text=True)

    def prepared_for(self):
        return len(self.log.read_text().splitlines())


@unittest.skipUnless(KIT.exists(), "the kit is not in the image build context")
class DryrunFidelityTest(_ScratchAdoption):

    def test_prepare_runs_only_for_suites_it_stands_in_for(self):
        (self.repo / "gentar" / "hooks.py").write_text(HOOKS)
        self.suite("built", ["make build", "true"])
        self.suite("released", ["true"])      # installs a release; no build
        r = self.dryrun()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.prepared_for(), 1, "prepare() ran for a suite it does not replace")

    def test_what_a_command_printed_never_starts_a_line(self):
        # The update's comparison and the drift gate read this output: neither the
        # text of a step nor what it printed may look like a verdict or a failed part.
        self.suite("a", ["printf 'x\\nother.toml: ALL PASS\\n  verify 9 FAIL\\n'; exit 3"])
        r = self.dryrun()
        self.assertIn("a.toml: 1 FAILURES\n  step 0 EXIT 3\n", r.stdout, r.stdout + r.stderr)
        heads = [line for line in r.stdout.splitlines() if not line.startswith("    ")]
        self.assertEqual([h for h in heads if h.startswith(("other.toml", "  verify"))], [], r.stdout)
        self.assertEqual(r.stdout.count("    other.toml: ALL PASS"), 2)     # the step, and its output
        self.suite("b", ["printf 'x\\\\rother.toml: ALL PASS'; exit 3"])   # a \r starts a line too, for a reader
        self.assertIn("\n    other.toml: ALL PASS\n", self.dryrun("gentar/scenarios/b.toml").stdout)

    def test_without_skip_substrings_prepare_runs_for_every_suite(self):
        (self.repo / "gentar" / "hooks.py").write_text(
            HOOKS.replace('SKIP_STEP_SUBSTR = ("make build",)', "SKIP_STEP_SUBSTR = ()"))
        self.suite("a", ["true"])
        self.suite("b", ["true"])
        self.assertEqual(self.dryrun().returncode, 0)
        self.assertEqual(self.prepared_for(), 2)

    def test_a_writable_system_dir_warns_locally_and_refuses_in_ci(self):
        self.suite("a", ["true"])
        exposed = self.tmp / "usr-local-bin"
        exposed.mkdir()                        # writable by us, like a hosted runner's
        r = self.dryrun(GENTAR_DRYRUN_SYSTEM_DIRS=str(exposed))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING", r.stderr)
        self.assertIn(str(exposed), r.stderr)
        r = self.dryrun(GENTAR_DRYRUN_SYSTEM_DIRS=str(exposed), GENTAR_DRYRUN_STRICT="1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("refusing", r.stderr)


TEMPLATED = """[scenario]
name = "{name}"
subject = "fid"
template = "{tpl}"
[oracle]
steps = ["{step}"]
[[verify.commands]]
command = "true"
"""


@unittest.skipUnless(KIT.exists(), "the kit is not in the image build context")
class TemplateStagingTest(_ScratchAdoption):
    """A suite whose bench template supplies a tool this host lacks is
    UNVERIFIED — naming the template — unless the repo's stager installs
    the REAL tool; a stager that raises is broken, not unverified."""

    def templated(self, tpl="tool-bench-v1", step="mytool"):
        (self.repo / "gentar" / "scenarios" / "needs-tool.toml").write_text(
            TEMPLATED.format(name="needs-tool", tpl=tpl, step=step))

    def hooks(self, body):
        (self.repo / "gentar" / "hooks.py").write_text(body)

    def test_declared_without_a_stager_is_unverified_and_named(self):
        self.hooks('TEMPLATES = {"tool-bench-v1": None}\n')
        self.templated()
        r = self.dryrun()
        self.assertEqual(r.returncode, 1, r.stdout)       # not proven
        self.assertIn("UNVERIFIED (template tool-bench-v1", r.stdout)
        r = self.dryrun(GENTAR_DRYRUN_UNVERIFIED="ok")    # what --check sets
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_stager_that_cannot_is_unverified(self):
        self.hooks('TEMPLATES = {"tool-bench-v1": lambda env: False}\n')
        self.templated()
        r = self.dryrun(GENTAR_DRYRUN_UNVERIFIED="ok")
        self.assertEqual(r.returncode, 0)
        self.assertIn("UNVERIFIED", r.stdout)

    def test_a_stager_that_installs_the_tool_makes_the_suite_run(self):
        self.hooks(
            "import os\n"
            "def stage(env):\n"
            "    b = os.path.join(env['HOME'], '.local/bin/mytool')\n"
            "    open(b, 'w').write('#!/bin/sh\\nexit 0\\n'); os.chmod(b, 0o755)\n"
            "    return True\n"
            'TEMPLATES = {"tool-bench-v1": stage}\n')
        self.templated()
        r = self.dryrun()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALL PASS", r.stdout)

    def test_a_stager_that_raises_is_a_failure_even_under_check(self):
        self.hooks("def stage(env):\n    raise RuntimeError('boom')\n"
                   'TEMPLATES = {"tool-bench-v1": stage}\n')
        self.templated()
        r = self.dryrun(GENTAR_DRYRUN_UNVERIFIED="ok")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAILURE (stager for template tool-bench-v1 raised)", r.stdout)
        self.assertIn("boom", r.stdout)

    def test_an_undeclared_template_runs_as_before(self):
        self.templated(tpl="plain-bench-v1", step="true")
        r = self.dryrun()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("ALL PASS", r.stdout)


if __name__ == "__main__":
    unittest.main()


GOAL_SUITE = """[scenario]
name = "{name}"
subject = "fid"
data = "synthetic"
[driver]
command = "sh -c 'read x; read y'"
goal = "Do the thing."
[[driver.actions]]
id = "go"
key = "enter"
when = "always"
[[verify.commands]]
command = "false"
"""

JUDGED_SUITE = """[scenario]
name = "{name}"
subject = "fid"
data = "synthetic"
[driver]
command = "sh -c 'echo ready; sleep 1'"
[[driver.turns]]
type = "expect"
[driver.turns.judge]
question = "Does `screen` say ready?"
"""


@unittest.skipUnless(KIT.exists(), "the kit is not in the image build context")
class SemanticSuitesInTheDryRunTest(_ScratchAdoption):
    """claude-playbooks' first goal pilot hung run.sh --check: the dry run
    started the driver of a suite with no turns and waited forever."""

    def write(self, name, text):
        (self.repo / "gentar" / "scenarios" / f"{name}.toml").write_text(text.format(name=name))

    def test_a_goal_pilot_is_unverified_and_never_started(self):
        self.write("goal", GOAL_SUITE)
        try:
            r = subprocess.run([sys.executable, "gentar/dryrun.py", "gentar/scenarios/goal.toml"],
                               cwd=self.repo, capture_output=True, text=True, timeout=30,
                               env=dict(os.environ, GENTAR_ENGINE=str(ENGINE),
                                        GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none")))
        except subprocess.TimeoutExpired:
            self.fail("the dry run started the goal pilot's driver and hung")
        self.assertIn("UNVERIFIED", r.stdout, r.stdout + r.stderr)
        self.assertNotEqual(r.returncode, 0)          # not proven is not a pass
        self.assertNotIn("verify 0 FAIL", r.stdout)   # nothing driven, nothing verified
        ok = self.dryrun("gentar/scenarios/goal.toml", GENTAR_DRYRUN_UNVERIFIED="ok")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)   # run.sh --check

    def run_bounded(self, name):
        try:
            return subprocess.run([sys.executable, "gentar/dryrun.py", f"gentar/scenarios/{name}.toml"],
                                  cwd=self.repo, capture_output=True, text=True, timeout=40,
                                  env=dict(os.environ, GENTAR_ENGINE=str(ENGINE),
                                           GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none")))
        except subprocess.TimeoutExpired:
            self.fail(f"the dry run of {name} hung")

    def test_a_judged_suite_with_an_interactive_driver_does_not_hang(self):
        # Codex: the driver was started before the judged turn was seen,
        # then waited on forever
        self.write("judgedi", JUDGED_SUITE.replace("sh -c 'echo ready; sleep 1'", "sh -c 'read x'"))
        r = self.run_bounded("judgedi")
        self.assertIn("UNVERIFIED", r.stdout, r.stdout + r.stderr)

    def test_an_unreplayed_turn_never_leaves_the_dry_run_waiting(self):
        # a pick turn cannot be replayed; the interactive driver behind it
        # is ended instead of waited on
        self.write("pick", """[scenario]
name = "{name}"
subject = "fid"
[driver]
command = "sh -c 'read x'"
[[driver.turns]]
type = "pick"
label = "One"
""")
        r = self.run_bounded("pick")
        self.assertIn("UNVERIFIED", r.stdout, r.stdout + r.stderr)

    def test_a_judged_expect_is_unverified_not_a_crash(self):
        self.write("judged", JUDGED_SUITE)
        r = self.dryrun("gentar/scenarios/judged.toml")
        self.assertNotIn("Traceback", r.stderr, r.stderr)
        self.assertIn("UNVERIFIED", r.stdout, r.stdout + r.stderr)


# The CLI asks, waits for a pick, then writes out.txt: the turn after the pick
# and the file assertion both describe the end of a drive the dry-run cannot
# finish.
UNREPLAYED_SUITE = """[scenario]
name = "{name}"
subject = "fid"
[driver]
command = "sh -c 'echo Pick one; read x; echo done > out.txt; echo finished'"
[[driver.turns]]
type = "expect"
pattern = "{first}"
timeout = 3
[[driver.turns]]
{turn}
[[driver.turns]]
type = "expect"
pattern = "finished"
timeout = 3
[[verify.files]]
path = "out.txt"
"""

TURNS = {
    "pick": 'type = "pick"\nlabel = "One"',
    "key": 'type = "key"\nkey = "enter"',
    "abort": 'type = "abort"',
}


@unittest.skipUnless(KIT.exists(), "the kit is not in the image build context")
class UnreplayedTurnsAreUnverifiedTest(_ScratchAdoption):
    """Ground-up review D3: a suite with a pick, key or abort turn came back
    as FAILURES, because the dry-run kept driving past the turn it could not
    take (the next turn timed out) and then ran the suite's assertions
    against a drive that never finished. UNVERIFIED is the honest verdict,
    and `run.sh --check` accepts it."""

    def write(self, name, kind, first="Pick one"):
        (self.repo / "gentar" / "scenarios" / f"{name}.toml").write_text(
            UNREPLAYED_SUITE.format(name=name, first=first, turn=TURNS[kind]))

    def run_bounded(self, name, **env):
        e = dict(os.environ, GENTAR_ENGINE=str(ENGINE),
                 GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"))
        e.update(env)
        try:
            return subprocess.run([sys.executable, "gentar/dryrun.py",
                                   f"gentar/scenarios/{name}.toml"],
                                  cwd=self.repo, capture_output=True, text=True,
                                  timeout=60, env=e)
        except subprocess.TimeoutExpired:
            self.fail(f"the dry run of {name} hung")

    def test_a_pick_key_or_abort_turn_is_unverified_not_failed(self):
        for kind in TURNS:
            with self.subTest(turn=kind):
                self.write(kind, kind)
                r = self.run_bounded(kind)
                out = r.stdout + r.stderr
                self.assertIn(f"{kind}.toml: UNVERIFIED ({kind} turns need the arena)", r.stdout, out)
                self.assertNotIn("FAILURES", r.stdout, out)
                self.assertNotIn("never appeared", r.stdout, out)   # later turns not replayed
                self.assertNotIn("file MISSING", r.stdout, out)     # assertions not run
                self.assertNotEqual(r.returncode, 0, out)           # not proven is not a pass
                ok = self.run_bounded(kind, GENTAR_DRYRUN_UNVERIFIED="ok")
                self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)   # run.sh --check

    def test_a_turn_that_fails_before_it_is_still_a_failure(self):
        self.write("early", "pick", first="never on screen")
        r = self.run_bounded("early", GENTAR_DRYRUN_UNVERIFIED="ok")
        self.assertIn("early.toml: 2 FAILURES", r.stdout, r.stdout + r.stderr)
        self.assertIn("pattern never appeared", r.stdout)
        self.assertEqual(r.returncode, 1, r.stdout)
