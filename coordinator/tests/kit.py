"""Where the kit is, for the tests that run it."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "kit"                                  # gentar's programs
TEMPLATE = ROOT / "subject-template" / "gentar"     # what a repository holds


def copy_kit(dest, **kw):
    """An adoption with the programs beside its own files, so that a test can
    run them without fetching a gentar. The starter is not in it."""
    shutil.copytree(TEMPLATE, dest, **kw)
    for p in KIT.iterdir():
        if p.is_file():
            shutil.copy(p, Path(dest) / p.name)
    return dest
