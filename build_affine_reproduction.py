"""Package the manuscript, experiment dependencies and archived evidence."""

import ast
import hashlib
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
FILES = ("AFFINE-REALIZATION-PAPER.md", "PHASE-INTERVENTION-PAPER.md", "BOUNDED-SWITCH-PAPER.md",
         "MULTI-SWITCH-PAPER.md", "SCALE-SEPARATION-REPORT.md", "REPRODUCE-AFFINE.md")
ARCHIVES = {"affine-realization-results": ("certificates.json", "verification.json", "worlds.jsonl.gz"),
            "visible-realization-results": ("certificates.json", "verification.json", "worlds.jsonl.gz"),
            "phase-noise-results": ("certificates.json", "verification.json", "worlds.jsonl.gz"),
            "tap-design-results": ("certificates.json", "verification.json", "worlds.jsonl.gz"),
            "phase-probe-results": ("readings.json", "verification.json", "worlds.jsonl.gz"),
            "raw-probe-results": ("readings.json", "verification.json", "worlds.jsonl.gz"),
            "drift-probe-results": ("readings.json", "verification.json", "worlds.jsonl.gz"),
            "switch-probe-results": ("readings.json", "verification.json", "worlds.jsonl.gz", "walk-audit.json"),
            "scale-separation-results": ("manifest.json", "prefixes.json", "summary.json", "verification.json",
                                         "worlds.jsonl.gz")}


def dependencies(root):
    modules = ["run_affine_realization", "run_visible_realization", "run_phase_noise", "run_tap_design", "run_phase_probe",
               "run_raw_probe", "run_drift_probe", "run_scale_separation", "verify_scale_separation",
               "run_switch_probe", "test_switch_probe", "run_multi_switch", "test_multi_switch",
               "test_ordered_clock", "test_prefix_supports", "build_affine_reproduction"]
    included = set()
    while modules:
        path = Path(modules.pop() + ".py")
        if path in included or not (root / path).is_file():
            continue
        included.add(path)
        for node in ast.walk(ast.parse((root / path).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules.extend(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module.split(".")[0])
    return included


def build(root):
    files = {Path(name) for name in FILES} | dependencies(root)
    files.update(Path(folder, name) for folder, names in ARCHIVES.items() for name in names)
    for html in (Path("AFFINE-REALIZATION-PAPER.html"), Path("PHASE-INTERVENTION-PAPER.html")):
        if (root / html).is_file():
            files.add(html)

    destination = root / "observe-outsider-affine-reproduction.zip"
    pending = destination.with_suffix(".tmp")
    hashes = []
    with ZipFile(pending, "w") as archive:
        for path in sorted(files):
            contents = (root / path).read_bytes()
            name = path.as_posix()
            archive.writestr(ZipInfo(name), contents, compress_type=ZIP_STORED)
            hashes.append(f"{hashlib.sha256(contents).hexdigest()}  {name}\n")
        archive.writestr(ZipInfo("SHA256SUMS"), "".join(hashes))
    pending.replace(destination)
    return destination


if __name__ == "__main__":
    print(build(ROOT))
