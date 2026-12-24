"""A git hook that runs gentar leaves the repository it runs in alone.

Inside a hook git names the repository being committed to (GIT_DIR and
others). In a linked worktree that name is absolute, so run.sh's own git
commands, meant for its engine checkout, worked on the repository instead:
`remote set-url origin` repointed it at gentar, the fetch brought gentar's
tags, and the checkout detached the branch being committed to. Driven
through the real run.sh in a scratch adoption, the engine staged from this
checkout.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "subject-template"
ORIGIN = "/nowhere/adopter.git"        # never fetched: a run that tries is the fault


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless((KIT / "gentar" / "run.sh").exists() and (ROOT / ".git").exists(),
                     "needs a checkout (the kit is not in the image build context)")
class HookEnvTest(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        shutil.copytree(KIT / "gentar", self.repo / "gentar")
        toml = self.repo / "gentar" / "scenarios" / "first-suite.toml"
        toml.write_text(toml.read_text().replace('"REPLACE-ME"', '"hookenv"'))
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "adopt")
        git(self.repo, "remote", "add", "origin", ORIGIN)
        self.tree = self.tmp / "linked"
        git(self.repo, "worktree", "add", "-q", str(self.tree), "-b", "work")
        self.head = git(ROOT, "rev-parse", "HEAD")

    def commit(self, name):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("GENTAR_", "GITHUB_", "GIT_")) and k != "CI"}
        env.update(GENTAR_REPO_URL=str(ROOT), GENTAR_REF=self.head, TMPDIR=str(self.tmp),
                   GENTAR_LOCK_DIR=str(self.tmp), GENTAR_DRYRUN_SYSTEM_DIRS=str(self.tmp / "none"))
        (self.tree / "new.txt").write_text(name)
        git(self.tree, "add", "new.txt")
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
             "-c", "commit.gpgsign=false", "commit", "-q", "-m", name],
            cwd=self.tree, env=env, capture_output=True, text=True)

    def test_a_hook_in_a_linked_worktree_leaves_the_repository_alone(self):
        log = self.tmp / "hook.log"
        # --check has more to say about a scratch adoption (no docs, a kit file
        # that is not a release's), so the hook lets the commit through either
        # way: what counts is that gentar ran, and what it left behind.
        for mode, ran in (("--stage-engine", "engine staged:"), ("--check", "first-suite.toml: ALL PASS")):
            hook = self.repo / ".git" / "hooks" / "pre-commit"
            hook.write_text(f"#!/bin/sh\ngentar/run.sh {mode} > '{log}' 2>&1 || true\n")
            hook.chmod(0o755)
            for name in (f"{mode} first run", f"{mode} later run"):    # a clone, then a cached engine
                with self.subTest(name):
                    r = self.commit(name)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertIn(ran, log.read_text())
                    self.assertEqual(git(self.tree, "log", "-1", "--format=%s %D"), f"{name} HEAD -> work")
                    self.assertEqual(git(self.repo, "remote", "get-url", "origin"), ORIGIN)
                    self.assertEqual(git(self.repo, "tag"), "")
                    self.assertEqual(git(self.repo, "config", "core.bare"), "false")


if __name__ == "__main__":
    unittest.main()
