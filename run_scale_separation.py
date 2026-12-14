"""Archive native delayed-pulse circuits and their passive prefix certificates."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import graph_spec, reduce_net
from observe_outsider import json_line, write_json


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("scale-separation-results")
FORMAT = "observe-outsider-scale-separation-v1"
WORLD_ARCHIVE = "worlds.jsonl.gz"
PREFIX_FILE = "prefixes.json"
SUMMARY_FILE = "summary.json"
COUNTER_BITS = tuple(range(2, 7))
KINDS = ("external-counter", "external-tape", "local-counter", "frozen-ring", "direct-ring")
PAIRINGS = {"timing": ("external-tape", "external-counter"),
            "entry": ("local-counter", "external-counter"),
            "updates": ("frozen-ring", "direct-ring")}


def reduce_world(m, frames, kind, history=None):
    from scale_separation_world import compile_case, read_history

    case = {"id": f"m{m}/t{frames}/{kind}", "m": m, "kind": kind, "schedule": "fifo"}
    net, sizes = compile_case(m, frames, kind, history)
    initial = graph_spec(net)
    resources = reduce_net(net, case["schedule"])
    trace = resources.pop("trace")
    return {"case": case, "interface": "passive", "frames": frames, "sizes": sizes,
            "initial": initial, "terminal": graph_spec(net), "resources": resources,
            "trace": trace, "status": "complete", "history": read_history(net, frames)}


def prefix_certificate(m, frames, history, worlds):
    from scale_separation_bounds import affine_certificate, frozen_cell_floor

    affine = affine_certificate(history)
    ordinary = frozen_cell_floor(affine["state_bits_lower"], frames)
    external = worlds["external-counter"]["sizes"]["world_initial_cells"]
    direct_upper = 58 * frames - 6
    common_lower = 48 * frames - 5
    pairings = {}
    for name, (reference, candidate) in PAIRINGS.items():
        reference_cells = worlds[reference]["sizes"]["world_initial_cells"]
        candidate_cells = worlds[candidate]["sizes"]["world_initial_cells"]
        pairings[name] = {"reference": reference, "candidate": candidate,
                          "saving_fraction": {"numerator": reference_cells - candidate_cells,
                                              "denominator": reference_cells}}
    return {"m": m, "q": 1 << m, "frames": frames, "history": history,
            "worlds": worlds, "pairings": pairings, "affine": affine,
            "frozen": {"ordinary_cells_lower": ordinary, "external_cells": external,
                       "saving_fraction": {"numerator": ordinary - external, "denominator": ordinary},
                       "meets_20_percent": 5 * (ordinary - external) >= ordinary},
            "direct": {"ordinary_cells_upper": direct_upper, "external_common_cells_lower": common_lower,
                       "saving_ceiling": {"numerator": direct_upper - common_lower, "denominator": direct_upper}}}


def summarize(prefixes):
    first = [row["m"] for row in prefixes if row["frames"] == row["q"] and row["frozen"]["meets_20_percent"]]
    repeated = [row["m"] for row in prefixes if row["frames"] == 2 * row["q"] and row["frozen"]["meets_20_percent"]]
    ceilings = [row["direct"]["saving_ceiling"] for row in prefixes]
    return {"world_runs": sum(len(row["worlds"]) for row in prefixes), "prefix_certificates": len(prefixes),
            "first_pulse_scales_at_20_percent": first,
            "adjacent_first_pulse_scales_at_20_percent": [[a, b] for a, b in zip(first, first[1:]) if b == a + 1],
            "repeated_pulse_scales_at_20_percent": repeated,
            "direct_ceiling_below_18_percent": all(100 * part["numerator"] < 18 * part["denominator"]
                                                  for part in ceilings)}


def archive_worlds(path):
    prefixes = []
    with write_part(path) as stream:
        for m in COUNTER_BITS:
            q = 1 << m
            for frames in (q - 1, q, 2 * q):
                worlds = {}
                reference = None
                for kind in KINDS:
                    row = reduce_world(m, frames, kind, reference)
                    if reference is None:
                        reference = row["history"]
                    if row["history"] != reference:
                        raise ValueError(f"Passive history differs for {row['case']['id']}")
                    if row["resources"]["initial_cells"] != row["sizes"]["world_initial_cells"]:
                        raise ValueError(f"Initial cell count differs for {row['case']['id']}")
                    worlds[kind] = {"id": row["case"]["id"], "sizes": row["sizes"]}
                    stream.write(json_line(row) + "\n")
                    del row
                prefixes.append(prefix_certificate(m, frames, reference, worlds))
    return prefixes


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".scale-separation-", dir=output) as temporary:
        directory = Path(temporary)
        prefixes = archive_worlds(directory / WORLD_ARCHIVE)
        summary = summarize(prefixes)
        write_json(directory / PREFIX_FILE, prefixes)
        write_json(directory / SUMMARY_FILE, summary)
        write_json(directory / "manifest.json", {"format": FORMAT, "interface": "passive",
                                                 "counter_bits": COUNTER_BITS, "world_archive": WORLD_ARCHIVE,
                                                 "prefixes": PREFIX_FILE, "summary": SUMMARY_FILE})
        for name in (WORLD_ARCHIVE, PREFIX_FILE, SUMMARY_FILE, "manifest.json"):
            (directory / name).replace(output / name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(json_line(run(args.output)))


if __name__ == "__main__":
    main()
