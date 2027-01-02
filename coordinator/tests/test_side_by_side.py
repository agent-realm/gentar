"""The kit's run path with several suites at once (GENTAR_PARALLEL) and with a
build of its own ([build]): a fake engine and a fake docker, the real run.sh.
"""

import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from tests.kit import KIT
from tests.test_secret_route import ROOT, kit_repo

FAKE_DOCKER = r"""#!/usr/bin/env bash
# a coordinator run notes when it starts and ends, takes as long as
# $FIX/takes-<suite> says and exits with $FIX/rc-<suite>; a coordinator
# build leaves the tar $FIX/out.tar.gz
case "$*" in
  ps\ *) echo cid1; exit 0 ;;
  inspect\ *) echo healthy; exit 0 ;;
  stop\ *) echo stop >> "$FIX/log"; exit 0 ;;
esac
[ "$1" = compose ] || exit 0
args=" $* "
case "$args" in
  *" coordinator run "*)
    suite=${args##* coordinator run }; suite=${suite%% *}
    [ ! -e "$PWD/subjects/x/bin/tool" ] || echo "built $suite" >> "$FIX/log"
    echo "start $suite" >> "$FIX/log"
    sleep "$(cat "$FIX/takes-$suite" 2>/dev/null || echo 0)"
    echo "output of $suite"; echo "more of $suite" >&2
    { echo "Reproduce: \`x\`"
      [ ! -e "$FIX/skip-$suite" ] || echo "| verdict | \`skip (exit 0)\` |"
    } > "out/suite-$suite/report-$suite-$$.md"
    echo "end $suite" >> "$FIX/log"
    exit "$(cat "$FIX/rc-$suite" 2>/dev/null || echo 0)" ;;
  *" coordinator build x /build "*)
    echo "build" >> "$FIX/log"
    for a in "$@"; do case "$a" in *:/build) dir=${a%:/build} ;; esac; done
    cp "$dir/build.json" "$FIX/"
    echo "Reproduce: \`x\`" > "out/build/report-b-$$.md"
    [ ! -f "$FIX/out.tar.gz" ] || cp "$FIX/out.tar.gz" "$dir/"
    exit "$(cat "$FIX/rc-build" 2>/dev/null || echo 0)" ;;
  *" dashboard "*) exit 1 ;;
esac
exit 0
"""


@unittest.skipUnless(KIT.exists() and shutil.which("git"), "the kit is not in the image build context")
class SideBySideTest(unittest.TestCase):
    FREE = {"a": "", "b": "", "c": "", "d": ""}
    policy = ""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        eng = self.engine = self.tmp / "engine"
        (eng / "bin").mkdir(parents=True)
        (eng / ".env.example").write_text("")
        shutil.copytree(ROOT / "migrations", eng / "migrations")
        (eng / "bin/redact").write_text("#!/bin/sh\nexit 0\n")
        (eng / "bin/redact").chmod(0o755)
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "engine"]):
            subprocess.run(["git", "-C", str(eng), "-c", "user.name=t", "-c", "user.email=t@example.com",
                            "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
        self.fix = self.tmp / "fix"
        self.fix.mkdir()
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin/docker").write_text(FAKE_DOCKER)
        (self.tmp / "bin/docker").chmod(0o755)
        (self.tmp / "key").write_text("not-a-real-key\n")

    def start(self, *suites, parallel="3", scenarios=None, **env):
        _, self.repo = kit_repo(self.policy, scenarios or self.FREE)
        self.addCleanup(shutil.rmtree, self.repo.parent, ignore_errors=True)
        e = {k: v for k, v in os.environ.items() if not k.startswith(("GENTAR_", "GITHUB_")) and k != "CI"}
        e.update(PATH=f"{self.tmp / 'bin'}:{os.environ['PATH']}", FIX=str(self.fix),
                 GENTAR_REPO_URL=str(self.engine), GENTAR_REF="main", GENTAR_BENCH_HOST="bench.test",
                 GENTAR_BENCH_USER="u", GENTAR_BENCH_KEY_FILE=str(self.tmp / "key"),
                 GENTAR_LOCK_DIR=str(self.tmp), TMPDIR=str(self.tmp), **env)
        if parallel:
            e["GENTAR_PARALLEL"] = parallel
        return subprocess.Popen(["/bin/bash", "gentar/run.sh", *suites], cwd=self.repo, env=e, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)

    def go(self, *suites, **kw):
        p = self.start(*suites, **kw)
        out, _ = p.communicate(timeout=120)
        return p.returncode, out

    def say(self, **files):
        for name, text in files.items():
            (self.fix / name.replace("_", "-")).write_text(str(text))

    def log(self):
        f = self.fix / "log"
        return f.read_text().splitlines() if f.exists() else []

    def most_at_once(self, names=None):
        now = most = 0
        for line in self.log():
            what, _, name = line.partition(" ")
            if what in ("start", "end") and (names is None or name in names):
                now += 1 if what == "start" else -1
                most = max(most, now)
        return most

    def test_as_many_as_asked_and_no_more(self):
        self.say(takes_a=1, takes_b=1, takes_c=1, takes_d=1)
        rc, out = self.go("a", "b", "c", "d")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.most_at_once(), 3)
        self.assertEqual(len(list((self.repo / "gentar/reports").glob("report-*.md"))), 4)
        self.assertEqual(list(self.tmp.glob("gentar-results.*")), [])

    def test_one_at_a_time_unless_asked(self):
        rc, out = self.go("a", "b", "c", parallel=None)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.log()[:6], ["start a", "end a", "start b", "end b", "start c", "end c"])

    def test_each_suites_output_stays_together(self):
        self.say(takes_a=1)
        _, out = self.go("a", "b")
        self.assertIn("=== a\noutput of a\nmore of a\n", out)
        self.assertLess(out.index("=== b"), out.index("=== a"))      # as they end

    def test_suites_that_spend_take_turns(self):
        self.say(takes_s1=1, takes_s2=1, takes_a=2)
        cred = 'credentials = ["SOME_KEY"]\n'
        rc, out = self.go("s1", "a", "s2", scenarios={"s1": cred, "s2": cred, "a": ""}, SOME_KEY="v")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.most_at_once({"s1", "s2"}), 1)
        self.assertEqual(self.most_at_once(), 2)

    def test_the_worst_outcome_is_the_runs(self):
        for codes, want in (((0, 3, 0), 3), ((3, 1, 0), 1), ((1, 3, 2), 1), ((2, 3, 0), 2), ((0, 0, 0), 0)):
            for parallel in ("3", "1"):
                with self.subTest(codes=codes, parallel=parallel):
                    self.say(rc_a=codes[0], rc_b=codes[1], rc_c=codes[2])
                    rc, out = self.go("a", "b", "c", parallel=parallel)
                    self.assertEqual(rc, want, out)
                    self.assertEqual("the arena failed on each attempt at:" in out, 3 in codes)

    def test_a_quarantined_suite_is_named_and_does_not_fail_the_run(self):
        self.say(skip_b="")
        for parallel in ("3", "1"):
            with self.subTest(parallel):
                rc, out = self.go("a", "b", parallel=parallel)
                self.assertEqual(rc, 0, out)
                self.assertIn("1 suite(s) quarantined, not run: b (", out)

    def test_a_suite_named_twice_runs_twice(self):
        rc, out = self.go("a", "b", "a")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.log().count("start a"), 2)
        self.assertEqual(self.most_at_once(), 1)

    def test_a_cancel_stops_all_of_them_and_starts_no_more(self):
        self.say(takes_a=30, takes_b=30, takes_c=30)
        p = self.start("a", "b", "c", parallel="2")
        for _ in range(200):
            if len(self.log()) == 2:
                break
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 143)
        time.sleep(1)
        # two at once, so either may come first; never "start c"
        self.assertEqual(sorted(l for l in self.log() if l != "stop"), ["start a", "start b"])

    def test_a_number_it_cannot_use_is_refused(self):
        for bad in ("0", "17", "two", "-1", "2 3"):
            with self.subTest(bad):
                self.assertEqual(self.go("a", parallel=bad)[0], 2)

    # [build]

    BUILD = '[build]\nsteps = ["make tool"]\noutputs = ["bin/tool"]\n'

    def tar(self, *names):
        src = self.tmp / "src"
        for n in names:
            (src / n).parent.mkdir(parents=True, exist_ok=True)
            (src / n).write_text("built")
        subprocess.run(["tar", "-C", str(src), "-czf", str(self.fix / "out.tar.gz"),
                        *["./" + n for n in names]], check=True,
                       env={**os.environ, "COPYFILE_DISABLE": "1"})      # macOS tar adds ._ files

    def test_built_once_and_every_suite_has_it(self):
        self.policy = self.BUILD
        self.tar("bin/tool")
        rc, out = self.go("a", "b", "c")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.log()[0], "build")
        self.assertEqual(self.log().count("build"), 1)
        self.assertEqual(sum(l.startswith("built ") for l in self.log()), 3)
        self.assertIn('"make tool"', (self.fix / "build.json").read_text())

    def test_a_build_that_fails_ends_the_run_with_its_code(self):
        self.policy = self.BUILD
        for code in (1, 3):
            with self.subTest(code):
                (self.fix / "log").unlink(missing_ok=True)
                self.say(rc_build=code)
                rc, out = self.go("a", "b")
                self.assertEqual(rc, code, out)
                self.assertIn("no suite ran", out)
                self.assertFalse([l for l in self.log() if l.startswith("start")])
                self.assertEqual(len(list((self.repo / "gentar/reports").glob("report-b-*.md"))), 1)

    def test_an_output_that_was_not_asked_for_is_refused(self):
        self.policy = self.BUILD
        self.tar("bin/tool", "gentar/run.sh")
        rc, out = self.go("a")
        self.assertEqual(rc, 2, out)
        self.assertIn("was not asked for", out)

    def test_a_build_that_cannot_be_read_is_no_run_without_one(self):
        self.policy = '[build]\nsteps = ["make tool"]\n'
        rc, out = self.go("a")
        self.assertEqual((rc, self.log()), (2, []), out)

    def test_no_build_no_bench_for_it(self):
        self.go("a")
        self.assertNotIn("build", self.log())


if __name__ == "__main__":
    unittest.main()
