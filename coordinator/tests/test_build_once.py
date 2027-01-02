"""[build]: the coordinator's half (gentar.build) and the unpacking on the
arena's host (kit/plan.py take-build), which must not trust the tar."""

import base64
import importlib.util
import io
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gentar import build as b
from gentar.config import Config
from gentar.spans import Spans
from tests.kit import KIT


class Bench:
    """Runs the commands for real, in a directory; fails creates on request."""
    push_before_create = True

    def __init__(self, root, faults=0):
        self.root, self.faults, self.made, self.removed, self.last_stderr = root, faults, 0, [], ""

    def workspace(self, name): return f"{self.root}/{name}"
    def preflight(self): return []
    def rm(self, name): self.removed.append(name)

    def push_dir(self, src, dst):
        subprocess.run(["cp", "-R", src, dst], check=True)

    def create(self, name, **k):
        self.made += 1
        if self.made <= self.faults:
            raise b.BenchHostError("no space")

    def exec(self, name, command, timeout=300, env=None):
        r = subprocess.run(["sh", "-c", "echo a login banner; " + command], cwd=self.workspace(name),
                           capture_output=True, text=True, timeout=timeout)
        self.last_stderr = r.stderr
        return r.returncode, r.stdout


class CoordinatorBuildTest(unittest.TestCase):
    def go(self, steps, outputs, faults=0, timeout=60):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(tmp)])
        for d in ("subjects/x", "build", "out", "ws"):
            (tmp / d).mkdir(parents=True)
        (tmp / "subjects/x/src.txt").write_text("source")
        (tmp / "build/build.json").write_text(json.dumps(
            {"steps": steps, "outputs": outputs, "timeout": timeout}))
        self.bench, self.rows = Bench(tmp / "ws", faults), []
        env = {"GENTAR_BENCH_HOST": "bench.example.org", "GENTAR_BENCH_USER": "u", "PATH": os.environ["PATH"],
               "GENTAR_REPORT_DIR": str(tmp / "out"), "GENTAR_SUBJECTS_ROOT": str(tmp / "subjects")}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(b, "make_bench", return_value=self.bench), \
             mock.patch.object(b.time, "sleep"), mock.patch("builtins.print"), \
             mock.patch.object(Spans, "_insert", lambda s, *a: self.rows.append(a)):
            rc = b.build("x", str(tmp / "build"), Config())
        self.reports = [p.read_text() for p in (tmp / "out").glob("report-*.md")]
        out = tmp / "build/out.tar.gz"
        return rc, out if out.exists() else None

    def test_outputs_come_back_whole(self):
        rc, out = self.go(["mkdir -p bin && cp src.txt bin/tool && chmod +x bin/tool",
                           "head -c 300000 /dev/urandom > blob"], ["bin/tool", "blob"])
        self.assertEqual(rc, 0, self.reports)
        with tarfile.open(out) as t:
            self.assertEqual(t.extractfile("./bin/tool").read(), b"source")
            self.assertEqual(t.getmember("./blob").size, 300000)
        self.assertEqual(len(self.bench.removed), 1)

    def test_a_step_that_fails_is_the_subjects_failure(self):
        rc, out = self.go(["echo broken >&2; exit 4", "touch never"], ["never"])
        self.assertEqual((rc, out, self.bench.made), (1, None, 1))
        self.assertIn("broken", self.reports[0])

    def test_a_missing_output_is_named(self):
        rc, out = self.go(["touch one"], ["one", "two"])
        self.assertEqual((rc, out), (1, None))
        self.assertIn("left no two", self.reports[0])

    def test_a_step_that_hangs_fails(self):
        self.assertEqual(self.go(["sleep 5"], ["x"], timeout=1)[0], 1)

    def test_faults_are_tried_again_then_3(self):
        self.assertEqual(self.go(["touch x"], ["x"], faults=1)[0], 0)
        self.assertEqual(self.bench.made, 2)
        self.assertEqual(self.go(["touch x"], ["x"], faults=9)[0], 3)
        self.assertEqual(self.bench.made, 3)
        self.assertEqual(self.go(["echo 'temporary failure in name resolution'; exit 1"], ["x"])[0], 3)
        self.assertEqual(len(self.bench.removed), 3)

    def test_a_subject_that_may_not_ship_is_refused(self):
        with mock.patch.object(b, "subject_credential_problems", return_value=["a token in .git/config"]):
            self.assertEqual(self.go(["touch x"], ["x"])[0], 2)
        self.assertEqual(self.bench.made, 0)


@unittest.skipUnless(KIT.exists(), "the kit is not in the image build context")
class TakeBuildTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("gentar_plan_build", KIT / "plan.py")
        self.plan = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.plan)
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.dest = self.tmp / "dest"
        self.dest.mkdir()
        (self.tmp / "outside").mkdir()

    def tar(self, *members):
        path = self.tmp / "t.tar.gz"
        with tarfile.open(path, "w:gz") as t:
            for name, kind, value in members:
                m = tarfile.TarInfo(name)
                m.type = {"f": tarfile.REGTYPE, "d": tarfile.DIRTYPE, "l": tarfile.SYMTYPE,
                          "h": tarfile.LNKTYPE, "c": tarfile.CHRTYPE}[kind]
                m.mode = 0o4755
                if kind in "lh":
                    m.linkname = value
                data = value.encode() if kind == "f" else b""
                m.size = len(data)
                t.addfile(m, io.BytesIO(data))
        return path

    def test_files_directories_and_inner_links_arrive(self):
        self.plan.take_build(self.tar(("./bin/tool", "f", "new"), ("./lib", "d", ""), ("./lib/a", "f", "1"),
                                      ("./lib/b", "l", "a")), self.dest, ["bin/tool", "lib"])
        self.assertEqual((self.dest / "bin/tool").read_text(), "new")
        self.assertEqual(os.stat(self.dest / "bin/tool").st_mode & 0o7777, 0o755)
        self.assertEqual((self.dest / "lib/b").read_text(), "1")

    def test_an_old_output_is_replaced_not_mixed(self):
        (self.dest / "lib").mkdir()
        (self.dest / "lib/stale").write_text("old")
        self.plan.take_build(self.tar(("lib/a", "f", "1")), self.dest, ["lib"])
        self.assertEqual(sorted(p.name for p in (self.dest / "lib").iterdir()), ["a"])

    def test_nothing_gets_out(self):
        bad = [[("./lib/../../outside/x", "f", "1")], [("/etc/x", "f", "1")],
               [("./other", "f", "1")], [("./library", "f", "1")],
               [("./lib/up", "l", "../../outside"), ("./lib/up/x", "f", "1")],
               [("./lib/abs", "l", str(self.tmp / "outside"))], [("./lib/h", "h", "/etc/hosts")],
               [("./lib/dev", "c", "")]]
        for members in bad:
            with self.subTest(members):
                with self.assertRaises(self.plan.Refuse):
                    self.plan.take_build(self.tar(*members), self.dest, ["lib"])
                self.assertEqual(list((self.tmp / "outside").iterdir()), [])

    def test_nothing_else_in_the_checkout_changes(self):
        (self.dest / ".git").mkdir()
        (self.dest / ".git/config").write_text("mine")
        (self.dest / "bin").mkdir()
        (self.dest / "bin/old").write_text("old")
        for name, members in {
            "a name that climbs out": [("bin/../.git/config", "f", "theirs")],
            "a file through a link": [("bin", "d", ""), ("bin/l", "l", "../.git"), ("bin/l/config", "f", "theirs")],
            "the output is a link": [("bin", "l", ".git"), ("bin/config", "f", "theirs")],
            "only a link, used later": [("bin/l", "l", "../.git/config")],
            "a link to the checkout": [("bin/l", "l", "..")],
            "a link by way of a link": [("bin/a", "l", "b"), ("bin/b", "l", "../.git")],
        }.items():
            with self.subTest(name):
                with self.assertRaises(self.plan.Refuse):
                    self.plan.take_build(self.tar(*members), self.dest, ["bin"])
                self.assertEqual((self.dest / ".git/config").read_text(), "mine")
                self.assertEqual([p.name for p in (self.dest / "bin").iterdir()], ["old"])
                self.assertEqual(list(self.tmp.glob("unpack-*")), [])

    def test_an_output_that_did_not_come_is_refused(self):
        with self.assertRaises(self.plan.Refuse):
            self.plan.take_build(self.tar(("lib/a", "f", "1")), self.dest, ["lib", "bin"])
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_a_link_the_checkout_holds_is_not_followed(self):
        (self.dest / "bin").symlink_to(self.tmp / "outside")
        (self.tmp / "outside/tool").write_text("mine")
        with self.assertRaises(self.plan.Refuse):
            self.plan.take_build(self.tar(("bin/tool", "f", "x")), self.dest, ["bin/tool"])
        self.assertEqual((self.tmp / "outside/tool").read_text(), "mine")
        (self.dest / "out").symlink_to(self.tmp / "outside")
        self.plan.take_build(self.tar(("out", "f", "x")), self.dest, ["out"])      # the link itself is replaced
        self.assertEqual((self.tmp / "outside/tool").read_text(), "mine")

    def test_a_cut_tar_is_refused(self):
        path = self.tar(("lib/a", "f", "1" * 5000))
        path.write_bytes(path.read_bytes()[:60])
        with self.assertRaises(self.plan.Refuse):
            self.plan.take_build(path, self.dest, ["lib"])

    def test_the_policy(self):
        def load(text):
            (self.tmp / "p.toml").write_text(text)
            return self.plan.load_policy(self.tmp / "p.toml")["build"]
        self.assertEqual(load("")["steps"], [])
        self.assertEqual(load('[build]\nsteps = ["make"]\noutputs = ["bin/x"]\n')["timeout"], 900)
        for bad in ('steps = ["make"]', 'outputs = ["x"]', 'steps = ["m"]\noutputs = ["/x"]',
                    'steps = ["m"]\noutputs = ["../x"]', 'steps = ["m"]\noutputs = ["."]',
                    'steps = ["m"]\noutputs = ["./x"]', 'steps = ["m"]\noutputs = [".git/config"]',
                    'steps = ["m"]\noutputs = ["gentar/run.sh"]', 'steps = ["m"]\noutputs = [".GIT"]',
                    'steps = ["m"]\noutputs = ["bin", "bin/x"]', 'steps = ["m"]\noutputs = ["x", "x"]', 'steps = ["m"]\noutputs = [""]',
                    'steps = ["m"]\noutputs = ["x"]\ntimeout = 0', 'step = ["m"]'):
            with self.subTest(bad), self.assertRaises(self.plan.Refuse):
                load("[build]\n" + bad + "\n")


if __name__ == "__main__":
    unittest.main()
