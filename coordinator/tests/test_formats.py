"""The scenario format number is a promise: a suite in format N keeps loading
until the number goes up, and then a migration carries it over.

corpus/format-N/ holds suites frozen when format N was current. The newest set
must load as it is, with the same assertions, steps and turns. If this test
fails, the schema changed for adopters: raise migrations/FORMAT and ship a
migration (migrations/README.md). Never edit a frozen suite to make it pass.
"""

import json
import re
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from gentar.toml_scenario import TomlScenario

ROOT = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).resolve().parent / "corpus"
FORMATS = {int(d.name.split("-")[1]): d for d in CORPUS.glob("format-*")}
MIGRATIONS = ROOT / "migrations"


class FormatTest(unittest.TestCase):

    def test_the_newest_frozen_suites_load_and_mean_the_same(self):
        d = FORMATS[max(FORMATS)]
        facts = json.loads((d / "facts.json").read_text())
        self.assertEqual(sorted(facts), sorted(p.name for p in d.glob("*.toml")))
        for name, want in facts.items():
            with self.subTest(name):
                s = TomlScenario(d / name)
                verify = tomllib.loads((d / name).read_text()).get("verify", {})
                self.assertEqual(want, {
                    "assertions": sum(len(v) if isinstance(v, list) else 1
                                      for v in verify.values() if v),
                    "steps": len(s.steps or []), "turns": len(s.turns or []),
                    "actions": len(s.actions or []), "judged": bool(s.uses_judge)})

    @unittest.skipUnless(MIGRATIONS.exists(), "migrations/ is not in the image build context")
    def test_every_format_has_its_frozen_suites_and_its_migration(self):
        now = int((MIGRATIONS / "FORMAT").read_text())
        self.assertEqual(sorted(FORMATS), list(range(1, now + 1)))
        have = sorted(int(re.fullmatch(r"to_(\d+)", p.stem).group(1))
                      for p in MIGRATIONS.glob("to_*.py"))
        self.assertEqual(have, list(range(2, now + 1)))


if __name__ == "__main__":
    unittest.main()
