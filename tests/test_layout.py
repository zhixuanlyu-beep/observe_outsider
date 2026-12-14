"""Keep the study catalog in sync with published modules, inputs and evidence."""

from pathlib import Path
import re
import unittest

from experiments import FAMILIES, HERE, commands, families, markdown, modules

ROOT = HERE.parent


class CatalogTests(unittest.TestCase):
    def test_index_and_local_links(self):
        self.assertEqual((HERE / "README.md").read_text(encoding="utf-8"), markdown())
        for page in (ROOT / "README.md", HERE / "README.md", ROOT / "docs/README.md"):
            for href in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                if "://" not in href:
                    with self.subTest(page=page.name, href=href):
                        self.assertTrue((page.parent / href.split("#")[0]).exists())

    def test_study_coverage(self):
        self.assertCountEqual(FAMILIES, [p.stem for p in HERE.glob("*.json")])
        names, indexed, inputs, results = set(), set(), set(), set()
        for _, _, group in families():
            for name, study in group.items():
                with self.subTest(study=name):
                    self.assertNotIn(name, names)
                    names.add(name)
                    indexed.update(modules(study))
                    inputs.update(study["inputs"])
                    results.add(Path(study["result"]).parent)
        for pattern in ("run_*.py", "verify_*.py", "test_*.py"):
            for path in ROOT.glob(pattern):
                self.assertIn(path.stem, indexed)
        for matrix in ROOT.glob("*experiment-matrix.json"):
            self.assertIn(matrix.name, inputs)
        for record in ROOT.glob("*results/verification.json"):
            self.assertIn(record.parent.relative_to(ROOT), results)

    def test_isolated_replay_targets(self):
        for _, _, group in families():
            for name, study in group.items():
                with self.subTest(study=name):
                    target = Path(".runs", name)
                    if name == "multi-switch":
                        target /= "walk-audit.json"
                    for command in commands(name, study):
                        self.assertTrue(command.endswith(f" --output {target.as_posix()}"), command)
