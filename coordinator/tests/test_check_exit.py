"""`gentar/run.sh --check` keeps the exit-code contract: 2 is a refusal.

A policy.toml with an unknown key is a configuration error; plan.py lint
refuses it with 2. --check used to fold every non-zero into 1, so a caller
could not tell a misconfigured adoption from a failing assertion (Codex).
Driven through the real run.sh in a scratch adoption, staging the engine
from this checkout.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.kit import copy_kit

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "subject-template"


@unittest.skipUnless((ROOT / "kit" / "run.sh").exists() and (ROOT / ".git").exists(),
                     "needs a checkout (the kit is not in the image build context)")
class CheckExitTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        repo = self.tmp / "repo"
        copy_kit(repo / "gentar")
        toml = repo / "gentar" / "scenarios" / "first-suite.toml"
        toml.write_text(toml.read_text().replace('"REPLACE-ME"', '"checkexit"'))
        self.repo = repo
        self.head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                   capture_output=True, text=True, check=True).stdout.strip()

    def check(self):
        env = dict(os.environ, GENTAR_REPO_URL=str(ROOT), GENTAR_REF=self.head,
                   GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"))
        env.pop("CI", None)
        return subprocess.run(["/bin/bash", "gentar/run.sh", "--check"], cwd=self.repo,
                              env=env, capture_output=True, text=True)

    def test_a_policy_refusal_is_exit_2_not_1(self):
        (self.repo / "gentar" / "policy.toml").write_text("[phase1]\nbenh = \"off\"\n")
        r = self.check()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("unknown key", r.stderr)

    def test_no_scenario_is_a_usage_refusal_exit_2(self):
        # `${1:?usage}` exits 1 (or 127), not the contract's 2 (agy review)
        r = subprocess.run(["/bin/bash", "gentar/run.sh"], cwd=self.repo,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("usage:", r.stderr)

    def test_half_a_telemetry_destination_is_a_refusal(self):
        # an endpoint without its key (or the reverse) would silently send
        # nothing anywhere; refuse before any container starts
        env = dict(os.environ, GENTAR_REPO_URL=str(ROOT), GENTAR_REF=self.head,
                   GENTAR_OTLP_EXPORT="http://collector.example:4318")
        env.pop("GENTAR_OTLP_KEY", None)
        r = subprocess.run(["/bin/bash", "gentar/run.sh", "first-suite"], cwd=self.repo,
                           env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr[-400:])
        self.assertIn("BOTH GENTAR_OTLP_EXPORT and GENTAR_OTLP_KEY", r.stderr)


if __name__ == "__main__":
    unittest.main()
