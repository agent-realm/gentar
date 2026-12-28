"""The drift gate (kit/surface.py): an item without a suite or a reason, a suite
that cannot fail, and an expectation that changed without a word.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.kit import KIT
from tests.test_starter import git

SUITE = """[scenario]
name = "{name}"
subject = "scratch"
agent = "shell"

[oracle]
steps = ["true"]
{asserts}"""
ASSERT = """
[[verify.commands]]
command = 'sh "$WORKSPACE_DIR/tool" {item}'
contains = "{want}"
"""
TOOL = """case "$1" in
  list) printf '%s\\n' {items} ;;
  {cases}
  *) echo unknown; exit 1 ;;
esac
"""


@unittest.skipUnless(KIT.exists(), "needs a checkout (the kit is not in the image build context)")
class SurfaceTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "adopter"
        (self.repo / "gentar/scenarios").mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        self.tool("run", "stop")
        self.suite("runs", run="run-ok", stop="stop-ok")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = ["runs"]')
        self.commit("adopt")
        # what a clone has: the default branch, and origin/HEAD naming it
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        git(self.repo, "switch", "-q", "-c", "work")

    def tool(self, *items):
        (self.repo / "tool").write_text(TOOL.format(
            items=" ".join(f"'cmd: {i}'" for i in items),
            cases="\n  ".join(f"{i}) echo {i}-ok ;;" for i in items)))

    def suite(self, name, **asserts):
        (self.repo / f"gentar/scenarios/{name}.toml").write_text(SUITE.format(
            name=name, asserts="".join(ASSERT.format(item=i, want=w) for i, w in asserts.items())))

    def surface(self, suites, no_suite="", command="sh tool list"):
        (self.repo / "gentar/surface.toml").write_text(
            f'command = "{command}"\n[suites]\n{suites}\n[no_suite]\n{no_suite}\n')

    def commit(self, message):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", message)

    def run_it(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GENTAR_", "GITHUB_", "GIT_"))}
        e.update(GENTAR_ADOPTION=str(self.repo / "gentar"), TMPDIR=str(self.tmp),
                 GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"), **env)
        return subprocess.run(["python3", str(KIT / "surface.py"), *args], env=e, cwd=self.repo,
                              capture_output=True, text=True)

    def clean(self, **env):
        r = self.run_it(**env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(list(self.tmp.glob("gd-*")), [])
        return r.stdout

    def fails(self, *needles, rc=1, **env):
        r = self.run_it(**env)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        for n in needles:
            self.assertIn(n, r.stderr)

    # -- the list

    def test_the_list_as_it_is(self):
        self.assertIn("2 item(s), 2 with a suite, 0 with a reason: clean", self.clean())

    def test_a_new_item_needs_a_suite_or_a_reason(self):
        self.tool("run", "stop", "pause")
        self.fails("'cmd: pause' has no suite and no reason")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"', '"cmd: pause" = "only prints a hint"')
        self.assertIn("1 with a reason: clean", self.clean())

    def test_what_is_listed_must_exist(self):
        self.tool("run")
        self.fails("'cmd: stop' is in gentar/surface.toml, and the command no longer prints it")
        self.tool("run", "stop")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "stops"')
        self.fails("names the suite 'stops', which is not in gentar/scenarios/")

    def test_a_suite_must_mention_its_item(self):
        # in a comment or in the suite's own name does not count
        p = self.repo / "gentar/scenarios/stop.toml"
        p.write_text("# stop\n" + SUITE.format(name="stop", asserts=ASSERT.format(item="run", want="run-ok")))
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "stop"')
        self.fails("names the suite 'stop', which never mentions stop")

    def test_a_suite_must_mention_every_word_in_any_script(self):
        for item, said, lost in (("account.headers", "account", "headers"), ("sayı.数", "sayı", "数")):
            with self.subTest(item):
                self.tool("run", "stop", item)
                self.suite("both", **{said: "x"})
                self.surface(f'"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: {item}" = "both"')
                self.fails(f"names the suite 'both', which never mentions {lost}")
        self.tool("run", "stop", "?")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: ?" = "runs"')
        self.fails("'cmd: ?' has no letter or digit")

    def test_refusals(self):
        for text, needle in (('[suites]\n', "command must be"),
                             ('command = "true"\n', "printed nothing"),
                             ('command = "echo broken >&2; exit 3"\n', "failed (3): broken"),
                             ('command = "x"\nsuite = 1\n', "unknown key(s): suite"),
                             ('command = "x"\n[suites]\na = []\n', "must name one suite"),
                             ('command = "x"\n[no_suite]\na = " "\n', "needs its reason"),
                             ('command = "x"\n[suites]\na = "r"\n[no_suite]\na = "b"\n', "in both"),
                             ('command = ', "not valid TOML")):
            with self.subTest(needle):
                (self.repo / "gentar/surface.toml").write_text(text)
                self.fails(needle, rc=2)
        (self.repo / "gentar/surface.toml").unlink()
        self.fails("the drift gate is off here", rc=2)

    # -- a suite for a new item must be able to fail

    def pause(self, **asserts):
        self.tool("run", "stop", "pause")
        self.suite("pauses", **asserts)
        if "pause" not in asserts:           # names it, and asserts something else
            p = self.repo / "gentar/scenarios/pauses.toml"
            p.write_text(p.read_text().replace('"true"', '"echo pause"'))
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "pauses"')
        self.commit("pause")

    def test_a_suite_that_fails_on_the_old_code_proves_the_item(self):
        self.pause(pause="pause-ok")
        self.assertIn("clean", self.clean())

    def test_a_suite_that_passes_on_the_old_code_does_not(self):
        self.pause(run="run-ok")
        self.fails("'cmd: pause' is new, and pauses passes on the code from before it")
        self.commit("why\n\nGentar-Reason: cmd: pause: it was there, unlisted")
        self.assertIn("'cmd: pause' is new and not shown to be proven, with the reason  "
                      "cmd: pause: it was there, unlisted", self.clean())

    def test_a_dry_run_that_stops_on_the_old_code_proves_nothing(self):
        (self.repo / "gentar/hooks.py").write_text(
            "import shutil\ndef prepare(env):\n    shutil.copy('new-input', env['HOME'])\n")
        (self.repo / "new-input").write_text("x")
        self.pause(run="run-ok")
        self.fails("the dry-run of pauses stopped on the code from before it without a verdict", "new-input")
        self.commit("why\n\nGentar-Reason: cmd: pause: tried by hand on the old build")
        self.clean()

    def test_every_word_of_a_new_item_must_be_in_the_part_that_fails(self):
        self.tool("run", "stop", "pause.now")
        self.suite("pauses", pause="pause-ok")
        p = self.repo / "gentar/scenarios/pauses.toml"
        p.write_text(p.read_text().replace('"true"', '"echo now"'))       # mentioned, and passes
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause.now" = "pauses"')
        self.commit("pause.now")
        self.fails("'cmd: pause.now' is new, and pauses fails on the code from before it, but no part")

    def test_a_suite_only_a_bench_can_run_is_said_not_failed(self):
        self.pause(pause="pause-ok")
        p = self.repo / "gentar/scenarios/pauses.toml"
        p.write_text(p.read_text().replace('agent = "shell"', 'agent = "shell"\nbench_only = "needs a bench"'))
        self.assertIn("whether its suite can fail is not known here: pauses: UNVERIFIED", self.clean())

    def test_a_turn_only_the_arena_can_take_proves_nothing(self):
        self.tool("run", "stop", "pause")
        (self.repo / "gentar/scenarios/pauses.toml").write_text(
            '[scenario]\nname = "pauses"\nsubject = "scratch"\nagent = "shell"\n\n'
            '[driver]\ncommand = \'sh "$WORKSPACE_DIR/tool" pause\'\n\n'
            '[[driver.turns]]\ntype = "pick"\nlabel = "pause"\n')
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "pauses"')
        self.commit("pause")
        # Not a failure, and not a proof either: the line that says so is not one that failed.
        self.assertIn("whether its suite can fail is not known here: pauses: UNVERIFIED", self.clean())

    def driven(self, name, command, *turns):
        (self.repo / f"gentar/scenarios/{name}.toml").write_text(
            f'[scenario]\nname = "{name}"\nsubject = "scratch"\nagent = "shell"\n\n[driver]\n'
            f"command = '{command}'\n" + "".join(f"\n[[driver.turns]]\n{t}\n" for t in turns))

    def test_only_the_turn_that_fails_proves_an_item(self):
        self.tool("run", "stop", "pause", "wait")
        self.driven("both", 'echo ready; echo pau""se; sh "$WORKSPACE_DIR/tool" "$(echo wa)it"',
                    'type = "expect"\npattern = "pause"\ntimeout = 5',
                    'type = "expect"\npattern = "wait-ok|wait ok"\ntimeout = 1')
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "both"\n"cmd: wait" = "both"')
        self.commit("two in one drive")
        self.fails("'cmd: pause' is new, and both fails on the code from before it, but no part")
        self.assertNotIn("'cmd: wait' is new", self.run_it().stderr)

    def test_a_file_assertion_counts_with_its_own_words_only(self):
        self.tool("run", "stop", "2fa", "missing")
        p = self.repo / "gentar/scenarios/files.toml"
        p.write_text(SUITE.format(name="files", asserts="").replace('"true"', '"echo missing"')
                     + '[[verify.files]]\npath = "2fa"\ncontains = "NOT verified here"\n')
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: 2fa" = "files"\n"cmd: missing" = "files"')
        self.commit("files")
        self.fails("'cmd: missing' is new, and files fails on the code from before it, but no part")
        self.assertNotIn("'cmd: 2fa' is new", self.run_it().stderr)

    def test_one_dry_run_that_stops_does_not_stop_the_next(self):
        (self.repo / "gentar/hooks.py").write_text(
            "import shutil\nSKIP_STEP_SUBSTR = ('build-a',)\ndef prepare(env):\n"
            "    shutil.copy('new-input', env['HOME'])\n")
        (self.repo / "new-input").write_text("x")
        self.tool("run", "stop", "pause", "wait")
        self.suite("a", pause="pause-ok")
        p = self.repo / "gentar/scenarios/a.toml"
        p.write_text(p.read_text().replace('"true"', '"build-a"'))
        self.suite("b", wait="wait-ok")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "a"\n"cmd: wait" = "b"')
        self.commit("two\n\nGentar-Reason: cmd: pause: tried by hand on the old build")
        self.clean()

    def test_a_bench_reason_that_says_FAIL_is_no_failure(self):
        self.pause(pause="pause-ok")
        p = self.repo / "gentar/scenarios/pauses.toml"
        p.write_text(p.read_text().replace('agent = "shell"', 'agent = "shell"\nbench_only = "a FAILOVER pair"'))
        self.assertIn("whether its suite can fail is not known here: pauses: UNVERIFIED", self.clean())

    def test_the_first_list_is_not_all_new(self):
        git(self.repo, "rm", "-q", "--cached", "gentar/surface.toml")
        git(self.repo, "commit", "-q", "-m", "no list yet")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.pause(run="run-ok")
        self.clean()

    def test_another_assertion_failing_there_proves_nothing_about_the_item(self):
        self.tool("run", "stop", "pause", "wait")
        self.suite("both", pause="pause-ok")
        p = self.repo / "gentar/scenarios/both.toml"
        p.write_text(p.read_text().replace('"true"', '"true # wait"'))
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "both"\n"cmd: wait" = "both"')
        self.commit("two at once")
        self.fails("'cmd: wait' is new, and both fails on the code from before it, but no part")
        self.assertNotIn("'cmd: pause' is new", self.run_it().stderr)
        self.suite("both", pause="pause-ok", wait="wait-ok")
        self.commit("both proven")
        self.clean()

    def test_a_failure_after_one_that_printed_several_lines_still_counts(self):
        self.tool("run", "stop", "pause", "wait")
        self.suite("both", pause="pause-ok", wait="wait-ok")
        p = self.repo / "gentar/scenarios/both.toml"
        p.write_text(p.read_text().replace('"$WORKSPACE_DIR/tool" pause', '"$WORKSPACE_DIR/tool" pause || printf "a\\nb\\n"'))
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"\n"cmd: pause" = "both"\n"cmd: wait" = "both"')
        self.commit("noisy")
        self.clean()

    def test_a_finer_list_is_not_new_code(self):
        self.surface('"cmd: run" = "runs"', command="sh tool list | grep run")
        self.commit("coarse")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "runs"')
        self.commit("finer")
        self.assertIn("'cmd: stop' is not in the list before this branch, and the command prints it on that code "
                      "too: taken for an old item", self.clean())

    def test_a_branch_that_repairs_a_broken_file_can_pass(self):
        for name, broken, said in (
                ("scenarios/runs.toml", "[scenario", "its assertions are not compared"),
                ("surface.toml", "extra = 1", "which items are new is not known"),
                ("engine.toml", "ref =", "the scenario format is taken as unchanged")):
            with self.subTest(name):
                p = self.repo / "gentar" / name
                good = p.read_text() if p.exists() else ""
                p.write_text(broken)
                self.commit("broken")
                git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
                p.write_text(good)
                self.commit("repaired")
                out = self.clean()
                self.assertIn("surface: before this branch, ", out)
                self.assertIn(said, out)

    def test_an_item_that_loses_its_suite_is_said(self):
        self.surface('"cmd: run" = "runs"', '"cmd: stop" = "x"')
        self.commit("uncovered")
        self.assertIn("'cmd: stop' had a suite and now has none: reason 'x'", self.clean())

    def test_taking_the_format_out_does_not_hide_a_removed_assertion(self):
        (self.repo / "gentar/engine.toml").write_text('ref = "v1"\nformat = 2\n')
        self.commit("format 2")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        (self.repo / "gentar/engine.toml").write_text('ref = "v1"\n')
        self.suite("runs", run="run-ok", stop="")
        self.commit("edit")
        self.fails("runs: 1 assertion(s) changed or removed")

    # -- an expectation that changes

    def test_a_changed_or_removed_assertion_needs_a_reason(self):
        for name, asserts in {"changed": {"run": "run-ok", "stop": ""}, "removed": {"stop": "stop-ok"}}.items():
            with self.subTest(name):
                git(self.repo, "reset", "-q", "--hard", "origin/main")
                self.suite("runs", **asserts)
                if name == "removed":
                    self.surface('"cmd: stop" = "runs"', '"cmd: run" = "x"')
                self.commit("edit")
                self.fails("runs: 1 assertion(s) changed or removed without a reason")
                self.commit("why\n\nGentar-Reason: runs:")          # no reason given
                self.fails("runs: 1 assertion(s)")
                self.commit("why\n\nGentar-Reason: runs: stop is silent now")
                self.clean()

    def test_an_assertion_only_a_bench_can_check_now_is_said(self):
        p = self.repo / "gentar/scenarios/runs.toml"
        p.write_text(p.read_text().replace('agent = "shell"', 'agent = "shell"\nbench_only = "slow"'))
        self.commit("bench only")
        self.assertIn("2 assertion(s) that were checked here now need a bench", self.clean())
        git(self.repo, "reset", "-q", "--hard", "origin/main")
        p.write_text(p.read_text() + '\n[driver]\ncommand = "true"\n\n[[driver.turns]]\ntype = "pick"\nlabel = "x"\n')
        self.commit("a turn only the arena takes")
        self.assertIn("2 assertion(s) that were checked here now need a bench", self.clean())

    def test_a_reason_is_printed_with_what_it_covers(self):
        self.suite("runs", run="run-ok", stop="")
        self.commit("edit\n\nGentar-Reason: runs: stop is silent now")
        self.assertIn("1 assertion(s) changed or removed, with the reason  runs: stop is silent now", self.clean())

    def test_a_reason_is_about_one_name_only(self):
        # "runs" is a suite, and "runs: stop" an item that starts with its name
        self.surface('"runs: run" = "runs"\n"runs: stop" = "runs"', command="sh tool list | sed s/cmd/runs/")
        self.commit("renamed")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.suite("runs", run="run-ok", stop="")
        self.commit("edit\n\nGentar-Reason: runs: stop: about the item")
        self.fails("runs: 1 assertion(s) changed or removed without a reason")
        self.commit("why\n\nGentar-Reason: runs: it is silent now")
        self.clean()

    def test_an_assertion_two_suites_hold_is_counted_twice(self):
        self.suite("other", run="run-ok")
        self.commit("the same assertion again")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.suite("other")
        self.commit("edit")
        self.fails("other: 1 assertion(s) changed or removed without a reason")
        # and it is the suite that lost it, whichever name comes first
        git(self.repo, "reset", "-q", "--hard", "origin/main")
        self.suite("runs", stop="stop-ok")
        self.surface('"cmd: stop" = "runs"\n"cmd: run" = "other"')
        self.commit("the other way\n\nGentar-Reason: runs: other has it")
        self.clean()

    def test_a_moved_assertion_is_still_there(self):
        self.suite("runs", run="run-ok")
        self.suite("stops", stop="stop-ok")
        self.surface('"cmd: run" = "runs"\n"cmd: stop" = "stops"')
        self.commit("split")
        self.clean()

    # -- what it compares with

    def test_on_the_default_branch_only_the_list_is_checked(self):
        git(self.repo, "switch", "-q", "main")
        self.assertIn("no earlier commit to compare with", self.clean())

    def test_a_repository_that_was_not_cloned_is_still_compared(self):
        self.pause(run="run-ok")          # a suite that proves nothing: the comparison finds it
        want = "'cmd: pause' is new, and pauses passes on the code from before it"
        git(self.repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")    # git init, git push
        self.fails(want)
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/main")      # no remote at all
        self.fails(want)

    def test_with_no_default_branch_it_says_nothing_was_compared(self):
        self.pause(run="run-ok")
        git(self.repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        git(self.repo, "branch", "-q", "-m", "main", "trunk")
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NOT compared with the code from before this branch", r.stderr)
        self.assertIn("git remote set-head origin -a", r.stderr)
        self.assertNotIn("no earlier commit", r.stdout)

    def test_a_pull_request_in_a_one_commit_checkout(self):
        self.suite("runs", run="run-ok", stop="")
        self.commit("edit")
        full, self.repo = self.repo, self.tmp / "ci"
        git(full, "switch", "-q", "main")
        git(full, "merge", "-q", "--no-ff", "-m", "merge", "work")
        git(full, "update-ref", "refs/pull/1/merge", "HEAD")
        git(full, "reset", "-q", "--hard", "HEAD^")
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "remote", "add", "origin", f"file://{full}")
        git(self.repo, "fetch", "-q", "--depth", "1", "origin", "refs/pull/1/merge")
        git(self.repo, "checkout", "-q", "--detach", "FETCH_HEAD")
        self.fails("runs: 1 assertion(s) changed or removed", GITHUB_BASE_REF="main")
        self.fails("cannot find where this pull request left gone", rc=2, GITHUB_BASE_REF="gone")

    def test_review_starts_where_the_branch_did(self):
        self.commit("one")
        self.commit("two")
        self.assertEqual(self.run_it("base").stdout.strip(), git(self.repo, "rev-parse", "origin/main"))
