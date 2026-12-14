"""Independently replay, compare, and attribute the interference runs."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import os
from pathlib import Path

from environment_graph_audit import verify_environment_assembly, verify_environment_readout
from environment_identifiability import identify, label
from environment_matrix import MODES, load_frozen
from expanded_matrix import load_frozen as load_expansion
from literal_replay import replay
from observe_outsider import json_line, write_json
from verification_model import verify_prediction_model
from verify import archive_paths, digest, ports, read_json, read_jsonl_gzip, require
from verify_expanded import OBSERVER_SHA256


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("environment-results")


def verify_world(row, case, mode, observer, observer_wires):
    require(row["case"] == case and row["interference"] == mode and row["status"] == "complete",
            "run does not match its frozen case and interference mode")
    require(row["observer_sha256"] == OBSERVER_SHA256, "fixed observer digest differs")
    verify_environment_assembly(row, observer, observer_wires)
    terminal, stats = replay(row)
    truth = verify_environment_readout(terminal, row)
    result = row["result"]
    verify_prediction_model(result)
    if mode == "detached":
        require({name: result[name] for name in case["expected"]} == case["expected"],
                "detached components changed the frozen native verdict")
    return {"case": case, "interference": mode, "result": result, "audit_x": row["audit_x"], "truth": truth,
            "resources": stats, "connected_frames": [entry["frame"] for entry in row["environment"]["connections"]]}


def verify_part(path, cases, observer):
    observer_wires = ports(observer)
    seen, checked, failures = [], [], []
    for archived in read_jsonl_gzip(path):
        case_id = archived["case_id"]
        seen.append(case_id)
        try:
            require(archived["variants"].keys() == set(MODES), "case lacks one of the frozen interference modes")
            case = cases[case_id]
            checked.extend([verify_world(archived["variants"][mode], case, mode, observer, observer_wires)
                            for mode in MODES])
        except (ValueError, KeyError, TypeError, IndexError, AssertionError) as error:
            failures.append({"case": case_id, "reason": str(error)})
    return seen, checked, failures


def compare_variants(left, right):
    require(left["case"] == right["case"], "interference comparison uses different base cases")
    left_result, right_result = left["result"], right["result"]
    require([t["external"] for t in left["truth"]] == [t["external"] for t in right["truth"]],
            "attached environment changed the external action schedule")
    pairs = list(zip(left_result["frames"], right_result["frames"], strict=True))
    return {"case": left["case"]["id"], "connected_frames": right["connected_frames"],
            "changed_input_frames": [frame for frame, (x, y) in enumerate(zip(left["audit_x"], right["audit_x"], strict=True), 1) if x != y],
            "changed_receipt_frames": [x["frame"] for x, y in pairs if x["payload"] != y["payload"]],
            "changed_observer_frames": [x["frame"] for x, y in pairs if x != y],
            "verdicts": {row["interference"]: {"status": row["result"]["status"], "port": row["result"]["port"],
                                              "first_confirmation_frame": row["result"]["first_confirmation_frame"]}
                         for row in (left, right)}}


def compare_expansion_pairs(pairs, evidence):
    checked = []
    for pair in pairs:
        external, topology = pair["external"], pair["topology"]
        left, right = evidence[external, "detached"], evidence[topology, "detached"]
        require((left["result"] == right["result"]) == pair["expected"]["equivalent"],
                f"detached components changed the original paired equivalence in {pair['id']}")
        row = {"pair": pair["id"], "comparisons": {}}
        comparisons = [(external, topology, "topology")]
        if pair["rewired"] is not None:
            comparisons.append((external, pair["rewired"], "rewired"))
        for source, candidate, name in comparisons:
            for left_mode in MODES:
                for right_mode in MODES:
                    a, b = evidence[source, left_mode], evidence[candidate, right_mode]
                    unequal = next((p["frame"] for p, q in zip(a["result"]["frames"], b["result"]["frames"], strict=True)
                                    if p["payload"] != q["payload"]), None)
                    different_x = next((n for n, (x, y) in enumerate(zip(a["audit_x"], b["audit_x"], strict=True), 1)
                                        if x != y), None)
                    row["comparisons"][f"external-{left_mode}/{name}-{right_mode}"] = {
                        "same_observer_result": a["result"] == b["result"], "first_receipt_difference": unequal,
                        "first_augmented_difference": min(filter(None, (unequal, different_x)), default=None),
                        "same_causal_history": list(map(label, a["truth"])) == list(map(label, b["truth"])),
                    }
        checked.append(row)
    return checked


def check_schedules(records):
    by_run = {(row["case"]["group"], row["case"]["budget"], row["case"]["schedule"], row["interference"]): row
              for row in records}
    for (group, budget, schedule, mode), row in by_run.items():
        fifo = by_run[group, budget, "fifo", mode]
        require((row["result"], row["audit_x"]) == (fifo["result"], fifo["audit_x"]),
                f"schedule changes logical output in {row['case']['id']}/{mode}")
        full = by_run.get((group, 12, schedule, mode))
        if full is not None:
            require(row["result"]["frames"] == full["result"]["frames"][:budget] and
                    row["audit_x"] == full["audit_x"][:budget] and row["truth"] == full["truth"][:budget],
                    f"interference changes earlier frames across window budgets in {row['case']['id']}/{mode}")


def verify_archive(output, jobs):
    expansion = load_expansion()
    matrix = load_frozen(expansion)
    manifest = read_json(output / "manifest.json")
    require(manifest["format"] == "observe-outsider-environment-manifest-v1"
            and manifest["archive_format"] == "observe-outsider-environment-variants-v1", "unknown archive format")
    observer = manifest["observer"]
    require(digest(observer) == manifest["observer_sha256"] == OBSERVER_SHA256, "fixed observer graph differs")
    require(digest(matrix) == manifest["matrix_sha256"], "archive does not match the frozen interference matrix")
    cases = {case["id"]: case for case in expansion["cases"]}
    check = partial(verify_part, cases=cases, observer=observer)
    paths = archive_paths(output, manifest)
    if jobs == 1:
        parts = list(map(check, paths))
    else:
        with ProcessPoolExecutor(max_workers=min(jobs, len(paths))) as executor:
            parts = list(executor.map(check, paths))

    seen, records, failures = [], [], []
    for case_ids, completed, errors in parts:
        seen.extend(case_ids)
        records.extend(completed)
        failures.extend(errors)
    if seen != list(cases) or len(records) != len(matrix["cases"]):
        failures.append({"reason": "archive lacks the complete frozen case inventory or order"})

    comparisons, pair_comparisons, analysis = [], [], None
    if not failures:
        try:
            check_schedules(records)
            evidence = {(row["case"]["id"], row["interference"]): row for row in records}
            comparisons = [compare_variants(evidence[case_id, "detached"], evidence[case_id, "coupled"]) for case_id in cases]
            pair_comparisons = compare_expansion_pairs(expansion["pairs"], evidence)
            analysis = identify(records)
        except ValueError as error:
            failures.append({"reason": str(error)})

    return {"format": "observe-outsider-environment-verification-v1",
            "status": "failed" if failures else "passed", "cases": len(records), "base_cases": len(cases),
            "primitive_interactions": sum(row["resources"]["steps"] for row in records),
            "peak_live_cells": max((row["resources"]["peak"] for row in records), default=0),
            "modes": dict(Counter(row["interference"] for row in records)), "matrix_sha256": digest(matrix),
            "failures": failures, "comparisons": comparisons, "pair_comparisons": pair_comparisons,
            "records": records}, analysis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    verification, identifiability = verify_archive(args.output, args.jobs)
    if identifiability is not None:
        write_json(args.output / "identifiability.json", identifiability)
    write_json(args.output / "verification.json", verification)
    print(json_line({key: value for key, value in verification.items()
                     if key not in ("records", "comparisons", "pair_comparisons")}))
    raise SystemExit(verification["status"] != "passed")


if __name__ == "__main__":
    main()
