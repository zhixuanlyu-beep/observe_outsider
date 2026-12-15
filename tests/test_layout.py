"""Keep the study catalog in sync with published modules, inputs and evidence."""

from pathlib import Path
import re
import unittest

from experiments import FAMILIES, HERE, commands, families, markdown, modules

ROOT = HERE.parent


class CatalogTests(unittest.TestCase):
    def test_index_and_local_links(self):
        index = HERE / "README.md"
        archive = HERE / "archive/README.md"
        self.assertEqual(index.read_text(encoding="utf-8"), markdown())
        self.assertEqual(archive.read_text(encoding="utf-8"), markdown(archived=True))
        for page in (ROOT / "README.md", index, archive, ROOT / "docs/README.md",
                     ROOT / "docs/RESEARCH_JOURNEY.md", HERE / "archive/SCOPE.md",
                     ROOT / "SCALE-REPORT.md", ROOT / "SCALE-FOLLOWUP-REPORT.md",
                     *sorted((HERE / "archive/reports").glob("*.md"))):
            for href in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
                if "://" not in href:
                    with self.subTest(page=page.name, href=href):
                        self.assertTrue((page.parent / href.split("#")[0]).exists())

    def test_main_and_archive_partition(self):
        def ids(archived):
            return [key for _, _, group in families(archived=archived) for key in group]

        self.assertEqual(ids(False), ["passive", "expanded", "environment", "phase-probe"])
        self.assertCountEqual(ids(True), ["scale", "scale-followup", "scale-separation",
                                          "affine-realization", "visible-realization", "phase-noise",
                                          "tap-design", "raw-probe", "drift-probe", "switch-probe", "multi-switch"])
        self.assertEqual(ids(None), ids(False) + ids(True))

    def test_study_coverage(self):
        self.assertCountEqual(FAMILIES, [p.relative_to(HERE).with_suffix("").as_posix() for p in HERE.rglob("*.json")])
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
