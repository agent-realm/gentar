"""An arena fault is not a verdict on the subject (gentar.faults).

Four full runs of a real adopter went red in six days, each time on the
arena's own network or sandbox while a suite was still building. The texts
below are those four, shortened.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gentar import coordinator as coord
from gentar import faults
from gentar.benchhost import BenchHostError
from gentar.config import Config
from gentar.spans import Spans

SEEN = {
    "dns": 'cmd/a.go:8:2: example.org/x@v1.8.1: Get "https://proxy.example.org/x.zip": dial tcp: '
           "lookup proxy.example.org on 192.0.2.53:53: read udp 192.0.2.7:5->192.0.2.53:53: i/o timeout",
    "registry": "docker: unknown: failed to copy: httpReadSeeker: failed open: unexpected status from "
                "GET request to https://registry.example.org/v2/x/blobs/sha256:e686: 502 Bad Gateway",
    "sandbox": "ERROR: exec not found: request failed: 404 Not Found: exec "
               '"9d184b660c307e925d483a1510dfebe0" not found',
}


class SignatureTest(unittest.TestCase):
    def test_what_was_seen_is_recognised(self):
        for name, text in SEEN.items():
            with self.subTest(name):
                self.assertTrue(faults.signature(f"some output\n{text}\nmore"))

    def test_what_a_broken_product_prints_is_not(self):
        for text in ("FAIL: 2 tests failed", "curl: (6) Could not resolve host: exmaple.org",
                     "connect: connection refused", "error: i/o timeout", "404 Not Found",
                     "exec not found", "HTTP 502 Bad Gateway", "docker: Error: no such image",
                     "my log: unexpected status from GET request to http://x: 500", ""):
            with self.subTest(text):
                self.assertEqual(faults.signature(text), "")


class Bench:
    """Fails as its script says, one entry a bench; then works."""
    push_before_create = True

    def __init__(self, script):
        self.script, self.made, self.last_stderr = list(script), 0, ""

    def workspace(self, name): return f"/ws/{name}"
    def preflight(self): return []
    def template_digest(self, tag): return ""
    def rm(self, name): pass

    def create(self, *a, **k):
        self.made += 1
        self.now = self.script.pop(0) if self.script else None
        if self.now == "create":
            raise BenchHostError("remote failed rc=1: no space")
        if self.now == "hang":
            raise subprocess.TimeoutExpired("sbx create", 600)

    def exec(self, name, command, **k):
        if command == "the-step" and self.now:
            self.last_stderr = SEEN.get(self.now, self.now)
            return 1, ""
        if command == "the-check":
            return (0, "right") if self.now != "wrong" else (0, "other")
        return 0, "/home/u"


class AttemptsTest(unittest.TestCase):
    def go(self, script, semantic=""):
        bench, rows, printed = Bench(script), [], []
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
            (Path(d) / "s.toml").write_text(
                '[scenario]\nname = "s"\n[oracle]\nsteps = ["the-step"]\n'
                '[[verify.commands]]\ncommand = "the-check"\ncontains = "right"\n')
            env = {"GENTAR_SCENARIOS_DIR": d, "GENTAR_BENCH_HOST": "bench.example.org",
                   "GENTAR_BENCH_USER": "arena", "GENTAR_REPORT_DIR": out}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(coord, "make_bench", return_value=bench), \
                 mock.patch.object(coord.time, "sleep"), \
                 mock.patch.object(Spans, "_insert", lambda self, *a: rows.append(a)), \
                 mock.patch("builtins.print",
                            side_effect=lambda *a, **k: printed.append(" ".join(map(str, a)))):
                rc = coord.run("s", Config())
            reports = [p.read_text() for p in Path(out).glob("report-*.md")]
        return rc, bench.made, "\n".join(printed), reports

    def test_a_fault_is_tried_again_and_its_report_kept(self):
        for kind in ("dns", "registry", "sandbox", "create", "hang"):
            with self.subTest(kind):
                rc, made, out, reports = self.go([kind])
                self.assertEqual((rc, made, len(reports)), (0, 2, 2), out)
                self.assertEqual(sum("`fault (exit 3)`" in r for r in reports), 1)

    def test_a_fault_every_time_is_3_never_1(self):
        rc, made, out, reports = self.go(["dns"] * 9)
        self.assertEqual((rc, made), (3, faults.ATTEMPTS))
        self.assertIn("says nothing about the subject", out)
        self.assertNotIn("FAIL [s]", out)

    def test_a_failing_step_is_final_at_once(self):
        rc, made, _, reports = self.go(["compile error: undefined x"])
        self.assertEqual((rc, made, len(reports)), (1, 1, 1))

    def test_a_failing_assertion_is_never_retried_into_a_pass(self):
        # the step passes here: only the check is wrong, and the next bench would pass
        bench_script = ["wrong"]
        with mock.patch.object(Bench, "exec", lambda self, n, c, **k:
                               (0, "other" if self.now == "wrong" else "right") if c == "the-check" else (0, "/h")):
            rc, made, _, _ = self.go(bench_script)
        self.assertEqual((rc, made), (1, 1))

    def test_a_fault_then_a_failure_is_a_failure(self):
        rc, made, _, _ = self.go(["registry", "compile error"])
        self.assertEqual((rc, made), (1, 2))


ARENA = Path(__file__).resolve().parents[2] / "bin/arena"


@unittest.skipUnless(ARENA.exists(), "bin/ is not in the image build context")
class WrapperTest(unittest.TestCase):
    def test_a_fault_hides_neither_a_failure_nor_a_refusal(self):
        text = ARENA.read_text()
        start = text.index('if [ "$rc" -eq 3 ]; then')
        rule = text[start:text.index("    fi\n", start) + len("    fi\n")]
        for codes, want in (("0 3 0", 3), ("3 1", 1), ("1 3", 1), ("3 2", 2), ("2 3", 2), ("1 2", 2), ("0 0", 0)):
            with self.subTest(codes):
                r = subprocess.run(["/bin/bash", "-euc",
                                    f"status=0; for rc in {codes}; do {rule} done; exit $status"])
                self.assertEqual(r.returncode, want)


if __name__ == "__main__":
    unittest.main()
