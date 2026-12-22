"""Format 2: gentar's programs are no longer copied into the repository.

The scenarios stay as they are. The update command itself takes the copies
out and writes gentar/engine.toml; what is left is to name every place that
still calls a program which is gone.
"""
import subprocess

GONE = {"gentar/plan.py plan": "gentar/run.sh --plan",
        "gentar/dryrun.py": "gentar/run.sh --dryrun",
        "gentar/plan.py": "gentar's own kit/plan.py"}


def migrate(root):
    if "kit/run.sh" not in (root / "gentar/run.sh").read_text():
        raise ValueError("gentar/run.sh is your edited copy ([check] allow_drift), and it has to "
                         "become gentar's starter: move the change to hooks.py or policy.toml, "
                         "and take it out of allow_drift")
    rows = subprocess.run(["git", "grep", "-nIE", r"gentar/(plan|dryrun)\.py", "--", ".",
                           ":!CHANGELOG*", ":!gentar/plan.py", ":!gentar/dryrun.py"],
                          cwd=root, capture_output=True, text=True).stdout.splitlines()
    said = []
    for row in rows:
        path, line, text = row.split(":", 2)
        old = next(k for k in GONE if k in text)
        said.append(f"{path}:{line} names {old.split()[0]}, which is not here any more: "
                    f"use {GONE[old]}")
    return said
