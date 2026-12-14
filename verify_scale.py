"""Independently replay the scale archive and exhaust its small grammar layers."""

import argparse
from concurrent.futures import ProcessPoolExecutor

from ic_kernel import graph_spec
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from run_scale import DEFAULT_OUTPUT, FORMAT, OBSERVER_ARCHIVE, WORLD_ARCHIVE, observation_key, summarize, world_jobs
from scale_verification_model import exhaustive_minima, independent_cells, simulate
from verify import read_json, read_jsonl_gzip, require


def read_atom(view, label):
    cell, port = view.adj["F", label]
    kind = view.kinds[view.index[cell]]
    if port == 0 and kind == "e":
        return 0
    if port == 0 and kind == "g" and view.adj[cell, 1] == (cell, 2):
        return 1
    raise ValueError(f"invalid native scale atom at {label}")


def check_world(item):
    from scale_world import compile_world, history_labels

    row, (case, interface, frames) = item
    require((row["case"], row["interface"], row["frames"]) == (case, interface, frames),
            "world archive differs from the frozen case/interface/window inventory")
    rebuilt, sizes = compile_world(case["world"], interface, frames)
    require(digest(row["initial"]) == digest(graph_spec(rebuilt)) and row["sizes"] == sizes,
            f"world graph or physical accounting differs on {case['id']}/{interface}/{frames}")
    terminal, stats = replay(row)
    history = tuple(tuple(read_atom(terminal, label) for label in labels) for labels in history_labels(interface, frames))
    expected, acted = simulate(case["world"], interface, frames)
    require(history == expected == tuple(map(tuple, row["history"])),
            f"world dynamics differ on {case['id']}/{interface}/{frames}")
    key = observation_key(interface, history)
    require(row["observation"] == key, "world observation digest differs")
    return {"case": case["id"], "group": case["group"], "background_components": len(case["world"]["components"]),
            "world_has_external": case["world"]["external"] is not None, "interface": interface, "frames": frames,
            "observation": key, "world_initial_cells": len(row["initial"]["ids"]),
            "history": history, "world_steps": stats["steps"], "acted": acted}


def check_witness(winner, kind, interface, history, layer=None):
    from scale_grammar import witness_spec
    from scale_world import compile_world, read_history
    from ic_kernel import reduce_net

    spec = witness_spec(winner)
    if layer is not None:
        require(len(spec["components"]) == layer, "native witness uses the wrong completed layer")
    if "world" in winner:
        require(winner["world"] == spec, "serialized witness differs from its native output")
    require((spec["external"] is not None) == (kind == "external"), "native witness uses the wrong grammar")
    expected, acted = simulate(spec, interface, len(history))
    require(expected == history and (kind != "external" or acted), "witness is incompatible or does not flip")
    graph, _ = compile_world(spec, interface, len(history))
    require(len(graph.nodes) == winner["cells"] == independent_cells(spec, interface, len(history)),
            "witness cost differs from its physical initial graph or independent cost model")
    reduce_net(graph)
    require(read_history(graph, interface, len(history)) == history, "witness native readout differs")


def verify_bounds(prefix, native, minima):
    from scale_grammar import ordinary_cost_floor

    interface, frames = prefix["interface"], prefix["frames"]
    history = tuple(map(tuple, prefix["history"]))
    require(prefix.get("coverage") == native.get("coverage") and prefix["native_cells"] == native["native_cells"],
            "reported coverage or observer size differs from replay")
    for kind in ("ordinary", "external"):
        layers = native[f"{kind}_layers"]
        require(json_line(prefix[f"{kind}_layers"]) == json_line(layers), "reported search layers differ from replay")
        available = []
        for n, result in enumerate(layers):
            if n < len(minima[kind]):
                require((None if result is None else result["cells"]) == minima[kind][n],
                        f"{kind} layer {n} differs from independent labelled enumeration")
            if result is not None:
                check_witness(result, kind, interface, history, n)
                available.append(result["cells"])
        reported = prefix[kind]
        decoded = native[kind]
        require(json_line(None if reported is None else {k: v for k, v in reported.items() if k != "world"})
                == json_line(decoded),
                "reported winner differs from replayed native winner")
        require((None if decoded is None else decoded["cells"]) == min(available, default=None),
                "reported winner does not minimize completed layers")
        if reported is not None:
            check_witness(reported, kind, interface, history)

    first_unsearched = len(native["ordinary_layers"])
    floor = ordinary_cost_floor(first_unsearched, interface, frames)
    width = 7 if interface == "x" else 4
    require(floor == (1 + first_unsearched) * (3 + 8 * (frames - 1)) + frames * (24 + 4 * width),
            "compiler coverage floor differs from the mandatory initial, update and readout cells")
    upper_o = None if native["ordinary"] is None else native["ordinary"]["cells"]
    upper_e = None if native["external"] is None else native["external"]["cells"]
    lower = min(floor, upper_o) if upper_o is not None else floor
    require((prefix["U_O"], prefix["U_E"], prefix["L_O"]) == (upper_o, upper_e, lower), "invalid scale bounds")
    require((prefix["ordinary_budget_covered_through"], prefix["ordinary_budget_excluded_through"],
             prefix["first_unsearched_ordinary_cost_floor"]) == (floor - 1, lower - 1, floor),
            "reported exclusion interval exceeds completed coverage")
    result = "undecided"
    ratio = None
    if upper_e is not None and upper_o is not None and upper_o <= upper_e:
        result = "ordinary-within-external"
    elif upper_e is not None and lower > upper_e:
        result = "ordinary-excluded-at-external"
        ratio = {"numerator": lower, "denominator": upper_e}
    require((prefix["result"], prefix["gap_lower_ratio"]) == (result, ratio), "invalid scale comparison")


def check_pairs(matrix, worlds, limits):
    from scale_observer import search_histories

    indexed = {(row["case"], row["interface"], row["frames"]): row for row in worlds}
    comparisons = []
    for pair in matrix["acceptance_pairs"]:
        matching = []
        reruns = []
        for frames in matrix["budgets"]:
            left = indexed[pair["a"], "passive", frames]
            right = indexed[pair["b"], "passive", frames]
            if left["history"] == right["history"]:
                require(left["observation"] == right["observation"], "equal observed prefixes have different inputs")
                matching.append(frames)
                a, _ = search_histories((left["history"],), "passive", **limits)
                b, _ = search_histories((right["history"],), "passive", **limits)
                require(a == b, "separate reductions of equal prefixes produced different witnesses or coverage")
                reruns.append({"frames": frames, "native_result_sha256": digest(a[0])})
        if pair["expectation"] == "same-prefix":
            require(matching == matrix["budgets"], "feedback and external witnesses are not observationally equal")
            require(indexed[pair["a"], "x", 4]["history"] != indexed[pair["b"], "x", 4]["history"],
                    "local input audit should distinguish the frozen passive-equivalent pair")
        else:
            require(matching and matching != matrix["budgets"], "suffix fixture must share a prefix and later diverge")
        comparisons.append({"pair": pair["id"], "matching_passive_windows": matching, "independent_reruns": reruns})
    return comparisons


def check_boundary_cases(matrix, worlds):
    cases = {case["id"]: case for case in matrix["cases"]}
    full = [row for row in worlds if row["frames"] == 12 and row["interface"] == "x"]
    multiport = []
    constants = []
    stress = []
    beyond = []
    by_case = {}
    for row in worlds:
        by_case.setdefault((row["case"], row["interface"]), {})[row["frames"]] = row["history"]
    for windows in by_case.values():
        for frames, history in windows.items():
            require(windows[12][:frames] == history, "world windows changed an earlier observation")
    for row in full:
        case = cases[row["case"]]
        law = case["world"]["law"]
        if row["world_has_external"]:
            require(row["acted"], "the frozen external entity did not apply a flip")
            continue
        if law[0] == law[1]:
            require(all(r == law[0] for frame in row["history"] for r in frame[1:4]), "constant-law receipts are invalid")
            constants.append(row["case"])
        if any(sum(r != law[frame[0]] for r in frame[1:4]) >= 2 for frame in row["history"]):
            multiport.append(row["case"])
        if row["group"] == "stress":
            require(sum(isinstance(c["source"], dict) for c in case["world"]["components"]) == 1,
                    "stress world must include exactly one double-input merge")
            stress.append(row["case"])
        if row["background_components"] > 4:
            beyond.append(row["case"])
    require(len(stress) == 4 and constants and multiport and beyond, "frozen boundary exercise lacks required cases")
    return {"constant_law": constants, "multiport_interference": multiport,
            "beyond_four_components": beyond, "ordinary_two_input_merge": stress}


def check_interruption(worlds):
    from scale_bounds import certify
    from scale_grammar import ordinary_cost_floor
    from scale_observer import replay_search_batch, search_histories

    world = next(row for row in worlds if row["group"] == "main" and row["interface"] == "passive" and row["frames"] == 4)
    history = world["history"]
    _, baseline = search_histories((history,), "passive", ordinary_limit=-1, external_limit=-1)
    budget = len(baseline[0]["router"]["trace"]) + 1
    limits = {"ordinary_limit": 0, "external_limit": 0, "limit_interactions": budget}
    outputs, traces = search_histories((history,), "passive", **limits)
    result, = outputs
    trace, = traces
    require(trace["router"]["resources"]["terminal"] and not trace["search"]["resources"]["terminal"],
            "budget fixture did not interrupt candidate search")
    require(replay_search_batch(trace, (history,), "passive", **limits) == {0: result},
            "independent replay of interrupted candidate search differs")
    require(result["ordinary"] is None and result["external"] is None
            and not result["ordinary_layers"] and not result["external_layers"],
            "interrupted native reduction claims completed search layers or witnesses")
    unsearched_floor = ordinary_cost_floor(0, "passive", 4)
    bounds = certify(result["ordinary"], result["external"], unsearched_floor)
    require(bounds["L_O"] == unsearched_floor and bounds["result"] == "undecided", "invalid interrupted bounds")
    return {"observation": world["observation"], "interaction_budget": budget, "search_interactions": 1, "bounds": bounds}


def check_coverage_on_known_worlds(prefixes):
    by_case = {(row["case"], row["interface"], row["frames"]): row for row in prefixes}
    checked = 0
    for row in prefixes:
        kind = "external" if row["world_has_external"] else "ordinary"
        n = row["background_components"]
        if row["group"] != "stress" and n < len(row[f"{kind}_layers"]):
            witness = row[f"{kind}_layers"][n]
            require(witness is not None and witness["cells"] <= row["world_initial_cells"],
                    f"completed layer overlooked a frozen {kind} world compatible with its own prefix")
            checked += 1
        if row["interface"] == "x":
            passive = by_case[row["case"], "passive", row["frames"]]
            for grammar in ("ordinary", "external"):
                for layer, winner in enumerate(row[f"{grammar}_layers"]):
                    if winner is not None and layer < len(passive[f"{grammar}_layers"]):
                        require(passive[f"{grammar}_layers"][layer] is not None,
                                "an augmented witness failed to appear in the completed passive layer")
    return checked


def verify_archive(output, jobs=1):
    from scale_matrix import load_frozen
    from scale_observer import replay_search_batch

    matrix = load_frozen()
    manifest = read_json(output / "manifest.json")
    require(manifest["format"] == FORMAT and manifest["matrix_sha256"] == digest(matrix)
            and manifest["world_archive"] == WORLD_ARCHIVE and manifest["observer_archive"] == OBSERVER_ARCHIVE
            and manifest["prefixes"] == "prefixes.json", "archive does not match the frozen matrix or format")
    rows = zip(read_jsonl_gzip(output / WORLD_ARCHIVE), world_jobs(matrix), strict=True)
    if jobs == 1:
        worlds = list(map(check_world, rows))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            worlds = list(pool.map(check_world, rows))

    observations = {row["observation"]: (row["interface"], row["history"]) for row in worlds}
    native = {}
    for batch in read_jsonl_gzip(output / OBSERVER_ARCHIVE):
        interface, frames = batch["interface"], batch["frames"]
        keys = batch["observations"]
        histories = tuple(observations[key][1] for key in keys)
        require(all(observations[key][0] == interface and len(history) == frames
                    for key, history in zip(keys, histories, strict=True)), "observer batch crosses interface or window")
        for key, result in replay_search_batch(batch["native"], histories, interface, **manifest["limits"]).items():
            require(keys[key] not in native, "observer archive duplicates a prefix reduction")
            native[keys[key]] = result
    require(set(native) == set(observations), "observer archive lacks the complete prefix inventory")
    minima, counts = exhaustive_minima(observations, independent_cells)

    prefixes = read_json(output / "prefixes.json")
    for world, prefix in zip(worlds, prefixes, strict=True):
        require(all(world[key] == prefix[key] for key in ("case", "group", "interface", "frames", "observation",
                                                         "background_components", "world_has_external", "world_initial_cells"))
                and world["history"] == tuple(map(tuple, prefix["history"])), "prefix report differs from the world archive")
        key = world["observation"]
        verify_bounds(prefix, native[key], minima[key])
    summary = read_json(output / "summary.json")
    require(summary == {"world_runs": len(worlds), "unique_observations": len(observations),
                        "limits": manifest["limits"], "windows": summarize(prefixes)}, "summary differs from prefix records")
    pairs = check_pairs(matrix, worlds, manifest["limits"])
    boundary = check_boundary_cases(matrix, worlds)
    return {"format": FORMAT, "status": "passed", "matrix_sha256": digest(matrix),
            "world_runs": len(worlds), "observation_runs": len(native),
            "world_primitive_interactions": sum(row["world_steps"] for row in worlds),
            "labelled_cases_enumerated": counts, "acceptance_pairs": pairs, "boundary_cases": boundary,
            "known_world_cost_comparisons": check_coverage_on_known_worlds(prefixes),
            "interruption": check_interruption(worlds)}


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    verification = verify_archive(args.output, args.jobs)
    write_json(args.output / "verification.json", verification)
    print(json_line(verification))


if __name__ == "__main__":
    main()
