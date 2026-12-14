"""Independently replay and verify the expanded-world IC experiment archive."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import os
from pathlib import Path

from expanded_graph_audit import verify_expanded_assembly
from expanded_matrix import load_frozen
from expanded_verification_model import verify_expanded_readout
from literal_replay import replay
from observe_outsider import json_line, write_json
from verification_model import verify_prediction_model
from verify import archive_paths, digest, ports, read_json, read_jsonl_gzip, require


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("expanded-results")
OBSERVER_SHA256 = "bc0b93a39265929854c2821f606b83b7f28c251a7de139ff210cc248834a3c20"


def invariant(law, trigger):
    """Check the synchronous two-entity recurrence at its proposed fixed point."""
    b = 1 - trigger
    state = [b, law[b]]
    successor = [law[state[1]], law[state[0]]]
    output_range = sorted(set(law))
    required = law[trigger] ^ 1
    if len(output_range) == 2:
        require(successor == state and law[b] == required,
                "two-entity feedback fails the persistent invariant")
    else:
        require(required not in output_range, "constant rule can produce the flipped reply")
    return {"law": law, "trigger": trigger, "initial_state": state, "next_state": successor,
            "target_reply_at_trigger": law[b], "flipped_reply": required,
            "output_range": output_range, "fixed_point": successor == state,
            "persistent_reproduction": len(output_range) == 2}


def verify_world(row, case, observer, observer_wires):
    require(row["case"] == case and row["status"] == "complete", "case differs from the frozen matrix")
    require(row["observer_sha256"] == OBSERVER_SHA256, "case observer digest differs")
    verify_expanded_assembly(row, observer, observer_wires)
    graph, stats = replay(row)
    verify_expanded_readout(graph, row)
    result = row["result"]
    verify_prediction_model(result)
    require({name: result[name] for name in case["expected"]} == case["expected"],
            "native result differs from the frozen expectations")
    return {"case": case["id"], "verdict": result["status"], "port": result["port"], **stats}


def first_difference(external, topology):
    for frame, (left, right) in enumerate(zip(external, topology, strict=True), 1):
        if left != right:
            return {"frame": frame, "external": left, "topology": right}
    return None


def compare_pair(pair, worlds):
    external, topology = (worlds[name]["result"] for name in ("external", "topology"))
    expected = pair["expected"]
    spec = worlds["external"]["case"]["world"]
    frames = {name: row["result"]["frames"] for name, row in worlds.items()}

    def column(name, *fields):
        return [{field: frame[field] for field in fields} for frame in frames[name]]

    names = ("external", "topology")
    receipt = first_difference(*(column(name, "condition", "payload") for name in names))
    audit = first_difference(*(worlds[name]["audit_x"] for name in names))
    equation = []
    law, target = spec["law"], spec["target"]
    for left, right, x in zip(frames["external"], frames["topology"], worlds["topology"]["audit_x"], strict=True):
        k, number = left["condition"], left["frame"]
        flip = int(k == spec["trigger"] and (spec["anomaly"] == "persistent" or number <= 8))
        actual, required = law[x], law[k] ^ flip
        require(k == right["condition"] and actual == right["payload"][target]
                and required == left["payload"][target], f"world equation differs from the native readout at frame {number}")
        equation.append({"frame": number, "k": k, "x": x, "flip": flip,
                         "f_of_x": actual, "required_reply": required, "equal": actual == required})
    matches = {
        "receipts": receipt is None,
        "prediction_tables": column("external", "table") == column("topology", "table"),
        "conflicts": column("external", "conflict") == column("topology", "conflict"),
        "confirmations": column("external", "confirmation") == column("topology", "confirmation"),
        "first_confirmation": external["first_confirmation_frame"] == topology["first_confirmation_frame"],
        "final_verdict": (external["status"], external["port"]) == (topology["status"], topology["port"]),
    }
    conflicts = {name: [frame["frame"] for frame in records if frame["conflict"]]
                 for name, records in frames.items()}
    first_trigger = next(frame["frame"] for frame in frames["external"]
                         if frame["condition"] == spec["trigger"])
    require(external["first_confirmation_frame"] == expected["first_confirmation_frame"]
            and conflicts["external"] == expected["conflict_frames"],
            "native confirmation or conflict timing differs from the frozen pair")
    require((receipt and receipt["frame"]) == expected["first_reply_difference"],
            "receipt divergence differs from the frozen pair")
    equivalent = external == topology
    require(equivalent == expected["equivalent"] == all(matches.values()) == all(row["equal"] for row in equation),
            "observer equivalence differs from the frozen pair")
    if equivalent:
        require(audit is not None and audit["frame"] == first_trigger == expected["first_audit_difference"],
                "target-input audit does not distinguish the pair at its first trigger")
    else:
        require(receipt["frame"] == first_trigger and len(set(spec["law"])) == 1,
                "receipt difference is not the shortest constant-rule counterexample")

    rewired = worlds.get("rewired")
    if rewired is not None:
        result = rewired["result"]
        conditions = [frame["condition"] for frame in frames["rewired"]]
        require(rewired["audit_x"] == conditions and all(
            frame["payload"] == [spec["law"][frame["condition"]]] * 3 for frame in frames["rewired"]
        ) and result["first_confirmation_frame"] is None and not conflicts["rewired"]
            and result["status"] == "no-anomaly-witness" and topology["status"] == "located",
            "public-condition rewiring did not remove the transient anomaly")

    distinctions = [witness["frame"] for witness in (receipt, audit) if witness is not None]
    return {"pair": pair["id"], "equivalent": equivalent, "observer_matches": matches,
            "first_trigger_frame": first_trigger, "first_receipt_difference": receipt,
            "first_target_input_difference": audit, "first_augmented_difference": min(distinctions),
            "target_equation": equation, "conflict_frames": conflicts,
            "first_confirmation_frames": {name: row["result"]["first_confirmation_frame"]
                                          for name, row in worlds.items()},
            "verdicts": {name: {"status": row["result"]["status"], "port": row["result"]["port"]}
                         for name, row in worlds.items()}}


def verify_part(path, pairs, cases, observer):
    observer_wires = ports(observer)
    seen, checked, failures, histories = [], [], [], {}
    for archived in read_jsonl_gzip(path):
        pair_id = archived["pair"]
        seen.append(pair_id)
        try:
            pair = pairs[pair_id]
            worlds = archived["worlds"]
            expected_names = {name for name in ("external", "topology", "rewired") if pair[name] is not None}
            require(worlds.keys() == expected_names, "archive does not contain every world in the pair")
            stats = {name: verify_world(worlds[name], cases[pair[name]], observer, observer_wires)
                     for name in sorted(expected_names)}
            comparison = compare_pair(pair, worlds)
            checked.append({**comparison, "worlds": stats})
            for row in worlds.values():
                histories[row["case"]["id"]] = (row["result"], row["audit_x"])
        except (ValueError, KeyError, TypeError, IndexError, AssertionError) as error:
            failures.append({"pair": pair_id, "reason": str(error)})
    return seen, checked, failures, histories


def verify_archive(output, jobs):
    matrix = load_frozen()
    manifest = read_json(output / "manifest.json")
    require(manifest["format"] == "observe-outsider-expanded-manifest-v1"
            and manifest["archive_format"] == "observe-outsider-expanded-paired-v1", "unknown archive format")
    observer = manifest["observer"]
    require(digest(observer) == manifest["observer_sha256"] == OBSERVER_SHA256, "fixed observer graph differs")
    require(digest(matrix) == manifest["matrix_sha256"], "frozen matrix differs from the run")
    cases = {case["id"]: case for case in matrix["cases"]}
    pairs = {pair["id"]: pair for pair in matrix["pairs"]}
    paths = archive_paths(output, manifest)
    check_part = partial(verify_part, pairs=pairs, cases=cases, observer=observer)
    if jobs == 1:
        parts = list(map(check_part, paths))
    else:
        with ProcessPoolExecutor(max_workers=min(jobs, len(paths))) as executor:
            parts = list(executor.map(check_part, paths))

    seen, verified, failures, histories = [], [], [], {}
    for pair_ids, checked, errors, evidence in parts:
        seen.extend(pair_ids)
        verified.extend(checked)
        failures.extend(errors)
        histories.update(evidence)
    if seen != list(pairs):
        failures.append({"reason": "archive pair inventory or order differs from the frozen matrix"})
    if not failures:
        by_schedule = {(case["group"], case["budget"], case["schedule"]): case["id"] for case in cases.values()}
        for case_id, case in cases.items():
            fifo = by_schedule[case["group"], case["budget"], "fifo"]
            if histories[case_id] != histories[fifo]:
                failures.append({"case": case_id, "reason": "schedule changes observer output or audit history"})
            full = by_schedule.get((case["group"], max(matrix["budgets"]), case["schedule"]))
            if full is not None and full != case_id:
                result, audit = histories[case_id]
                full_result, full_audit = histories[full]
                if result["frames"] != full_result["frames"][:case["budget"]] or audit != full_audit[:case["budget"]]:
                    failures.append({"case": case_id, "reason": "shorter window differs from the full window's prefix"})

    proofs = [invariant([zero, one], trigger) for zero in range(2) for one in range(2) for trigger in range(2)]
    stats = [world for pair in verified for world in pair["worlds"].values()]
    return {"format": "observe-outsider-expanded-verification-v1",
            "status": "failed" if failures else "passed", "cases": len(stats), "pairs": len(verified),
            "equivalent_pairs": sum(pair["equivalent"] for pair in verified),
            "rewiring_controls": sum("rewired" in pair["worlds"] for pair in verified),
            "primitive_interactions": sum(row["steps"] for row in stats),
            "peak_live_cells": max((row["peak"] for row in stats), default=0),
            "observer_sha256": OBSERVER_SHA256, "matrix_sha256": digest(matrix),
            "persistent_invariants": proofs, "failures": failures, "comparisons": verified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    report = verify_archive(args.output, args.jobs)
    write_json(args.output / "verification.json", report)
    print(json_line({key: value for key, value in report.items() if key not in ("comparisons", "persistent_invariants")}))
    raise SystemExit(report["status"] != "passed")


if __name__ == "__main__":
    main()
