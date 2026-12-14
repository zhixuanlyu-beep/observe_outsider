"""Replay follow-up IC traces and audit the passive budget certificates."""

import argparse
from pathlib import Path

from ic_kernel import reduce_net
from observe_outsider import digest, json_line, write_json
from run_scale import observation_key, world_jobs
from run_scale_followup import interruption_fixture, interruption_query
from scale_followup import (CONFLICT_FILE, DEFAULT_BASELINE, DEFAULT_OUTPUT, FORMAT, PREFIX_FILE, TRACE_FILE,
                            load_baseline, main_prefixes, main_query, make_prefix, row_key, summarize)
from scale_followup_observer import ORDINARY, XOR, replay_search
from scale_grammar import witness_spec
from scale_observer import replay_search_batch
from scale_verification_model import simulate
from scale_world import compile_world, read_history
from verify import read_json, read_jsonl_gzip, require
from verify_scale import check_world, verify_bounds


def verify_baseline_worlds(directory, manifest, matrix, prefixes):
    worlds = {}
    raw_worlds = read_jsonl_gzip(directory / manifest["world_archive"])
    for item in zip(raw_worlds, world_jobs(matrix), strict=True):
        world = check_world(item)
        key = row_key(world)
        baseline = prefixes[key]
        require(world["history"] == tuple(map(tuple, baseline["history"]))
                and world["observation"] == baseline["observation"]
                and world["world_initial_cells"] == baseline["world_initial_cells"],
                "baseline prefix differs from the literal world replay")
        worlds[key] = world
    return worlds


def verify_baseline_observer(directory, manifest, prefixes, unary_minima):
    questions = {row["observation"]: row for row in prefixes}
    native_results = {}
    for batch in read_jsonl_gzip(directory / manifest["observer_archive"]):
        if batch["interface"] != "passive":
            continue
        trace = batch["native"]
        index = trace["index"]
        key = batch["observations"][index]
        if key not in questions:
            continue
        prefix = questions[key]
        history = prefix["history"]
        require(key not in native_results and batch["frames"] == len(history)
                and key == observation_key(batch["interface"], history), "invalid baseline search association")
        # The frozen replay consumes only the history at the trace's index.
        result = replay_search_batch(trace, {index: history}, "passive", **manifest["limits"])[index]
        require(len(result["ordinary_layers"]) == 5 and len(result["external_layers"]) == 3,
                "baseline native search lacks a completed layer")
        native_results[key] = result
    require(set(native_results) == set(questions), "baseline native archive is missing a main observation")
    for row in prefixes:
        key = row["observation"]
        verify_bounds(row, native_results[key], {"ordinary": unary_minima[key], "external": []})


def independent_floor(n, interface, frames, kind):
    """Count mandatory cells and bound the sum of absolute consumer deficits."""
    observed = 7 if interface == "x" else 4
    producers = n + 1
    last_consumers = observed
    earlier_consumers = last_consumers + producers + (2 if kind == XOR else 0)
    allocation = producers * 3 + frames * (3 * 8 + observed * 4)
    per_update = 8 * producers + (10 if kind == XOR else 0)
    return (allocation + abs(last_consumers - producers)
            + (frames - 1) * (per_update + abs(earlier_consumers - producers)))


def verify_witness(winner, stage, query):
    from scale_followup_controls import independent_cells

    interface, history = query["interface"], tuple(map(tuple, query["history"]))
    spec = witness_spec(winner)
    sources = [component["source"] for component in spec["components"]]
    labels = ("k", *range(stage["layer"]))
    merges = [source for source in sources if isinstance(source, dict)]
    require(spec["external"] is None and len(sources) == stage["layer"]
            and len(merges) == int(stage["kind"] == XOR)
            and all(source in labels for source in [*sources, *spec["ports"]] if not isinstance(source, dict))
            and all(merge["merge"] == "xor" and merge["left"] in labels and merge["right"] in labels
                    and merge["left"] != merge["right"] for merge in merges), "native winner is outside its grammar")
    require(stage["floor"] <= winner["cells"] <= query["budget"], "native winner is outside the checked budget")
    require(simulate(spec, interface, len(history))[0] == history, "witness differs from independent bit semantics")
    net, _ = compile_world(spec, interface, len(history))
    require(len(net.nodes) == winner["cells"] == independent_cells(spec, interface, len(history)),
            "witness differs from the independent cell accounting")
    reduce_net(net)
    require(read_history(net, interface, len(history)) == history, "compiled witness produced a different prefix")
    return {**winner, "world": spec}


def verify_record(record, query):
    require(record["query"] == query, "archived observer inputs differ from the prescribed query")
    result = replay_search(record["trace"], query["history"], query["interface"], query["budget"],
                           layers=query["layers"], limit_interactions=query["limit_interactions"])
    for stage in result["stages"]:
        require(stage["floor"] == independent_floor(stage["layer"], query["interface"], len(query["history"]),
                                                   stage["kind"]), "checkpoint has an invalid native layer floor")
        if stage["winner"] is not None:
            stage["winner"] = verify_witness(stage["winner"], stage, query)
    require(result == record["result"], "archived checkpoint results differ from the literal IC replay")


def verify_prefix_bounds(prefix):
    frames, interface = prefix["frames"], prefix["interface"]
    external = prefix["baseline_external_witness"]
    upper_e = None if external is None else external["cells"]
    checkpoints = {(stage["kind"], stage["layer"]): stage for stage in prefix["checkpoints"]}

    def unchecked(kind, n):
        bound = independent_floor(n, interface, frames, kind)
        stage = checkpoints.get((kind, n))
        return max(bound, upper_e + 1) if stage is not None and stage["status"] == "completed" else bound

    unary = min(unchecked(ORDINARY, 5), unchecked(ORDINARY, 6))
    xor = min(unchecked(XOR, n) for n in range(1, 6))
    require(xor == prefix["xor_first_unsearched_cost_floor"], "incorrect XOR coverage boundary")
    old = prefix["original"]["witness"]
    winners = [stage["winner"]["cells"] for stage in checkpoints.values()
               if stage["kind"] == ORDINARY and stage["winner"] is not None]
    if old is not None:
        winners.append(old["cells"])

    for name, floor in (("single_predecessor", unary), ("with_xor", min(unary, xor))):
        if name == "with_xor":
            winners.extend(stage["winner"]["cells"] for stage in checkpoints.values()
                           if stage["kind"] == XOR and stage["winner"] is not None)
        upper_o = min(winners, default=None)
        lower_o = min(floor, upper_o) if upper_o is not None else floor
        comparison = "undecided"
        ratio = None
        if upper_e is not None:
            if upper_o is not None and upper_o <= upper_e:
                comparison = "ordinary-within-external"
            elif lower_o > upper_e:
                comparison = "ordinary-excluded-at-external"
                ratio = {"numerator": lower_o, "denominator": upper_e}
        claim = prefix[name]
        require((claim["U_O"], claim["U_E"], claim["L_O"], claim["first_unsearched_ordinary_cost_floor"],
                 claim["ordinary_budget_covered_through"], claim["ordinary_budget_excluded_through"],
                 claim["result"], claim["gap_lower_ratio"]) ==
                (upper_o, upper_e, lower_o, floor, floor - 1, lower_o - 1, comparison, ratio),
                "certificate exceeds the completed budget or misstates its benchmark")


def verify_interruption(full, partial):
    finished, pending = partial["result"]["stages"]
    complete = full["result"]["stages"]
    require(finished == complete[0] and finished["status"] == "completed" and pending["status"] == "interrupted"
            and pending["winner"] is None and len(partial["trace"]["stages"][1]["native"]["trace"]) == 1,
            "interrupting the second layer changed a completed layer or emitted an unchecked witness")
    cap = full["query"]["budget"]
    partial_floor = min(cap + 1, independent_floor(pending["layer"], partial["query"]["interface"],
                                                    len(partial["query"]["history"]), pending["kind"]))
    require(partial_floor <= cap, "partial search received credit for an unchecked budget")
    partial_excluded = min([partial_floor, *[stage["winner"]["cells"] for stage in (finished,)
                                              if stage["winner"] is not None]]) - 1
    full_excluded = min([cap + 1, *[stage["winner"]["cells"] for stage in complete
                                    if stage["winner"] is not None]]) - 1
    require(partial_excluded <= full_excluded, "interruption enlarged the exclusion interval")
    return {"interaction_budget": partial["query"]["limit_interactions"], "completed_layers": 1,
            "interrupted_layers": 1, "partial_coverage_through": partial_floor - 1, "full_coverage_through": cap,
            "partial_excluded_through": partial_excluded, "full_excluded_through": full_excluded}


def verify_archive(output, baseline=DEFAULT_BASELINE):
    from scale_followup_controls import (control_queries, exhaust_small_layers, verify_controls, verify_x_conflicts)

    matrix, baseline_manifest, indexed, source = load_baseline(baseline)
    manifest = read_json(output / "manifest.json")
    limit = manifest["limit_interactions"]
    require((limit is None or type(limit) is int and limit >= 0)
            and manifest == {"format": FORMAT, **source, "limit_interactions": limit,
                             "observer_archive": TRACE_FILE, "prefixes": PREFIX_FILE, "x_conflicts": CONFLICT_FILE},
            "followup manifest differs from the frozen input archives")
    worlds = verify_baseline_worlds(baseline, baseline_manifest, matrix, indexed)
    main = main_prefixes(indexed)
    require(len(main) == 36 and sum(row["U_E"] is not None for row in main) == 33
            and sum(row["result"] == "ordinary-excluded-at-external" for row in main) == 13,
            "baseline differs from the prespecified main inventory")

    rows = {}
    for row in read_jsonl_gzip(output / TRACE_FILE):
        identifier = row["query"]["id"]
        require(identifier not in rows, "duplicated followup native reduction")
        rows[identifier] = row
    checked = set()

    def checked_record(query):
        identifier = query["id"]
        require(identifier in rows, "missing followup native reduction")
        row = rows[identifier]
        if identifier not in checked:
            verify_record(row, query)
            checked.add(identifier)
        else:
            require(row["query"] == query, "native reduction aliases distinct queries")
        return row

    prefixes = []
    for row in main:
        query = main_query(row, limit)
        prefix = make_prefix(row, None if query is None else checked_record(query))
        verify_prefix_bounds(prefix)
        prefixes.append(prefix)
    require(prefixes == read_json(output / PREFIX_FILE), "followup prefix archive differs from replayed evidence")
    require(summarize(prefixes) == read_json(output / "summary.json"), "followup summary differs from prefix certificates")

    controls = {query["id"]: checked_record(query) for query in control_queries(matrix, indexed)}
    full = checked_record(interruption_fixture(indexed))
    interruption = verify_interruption(full, checked_record(interruption_query(full)))
    require(checked == set(rows), "unexpected followup observer traces")
    small_layers, unary_minima = exhaust_small_layers(main, rows)
    verify_baseline_observer(baseline, baseline_manifest, main, unary_minima)
    control_report = verify_controls(matrix, worlds, controls)
    conflict_report = verify_x_conflicts(matrix, worlds, read_json(output / CONFLICT_FILE))
    return {"format": FORMAT, "status": "passed", "matrix_sha256": source["matrix_sha256"],
            "main_certificates_checked": len(main), "comparable_main_certificates_checked": 33,
            "native_searches_replayed": len(checked), "native_ordinary_witnesses_checked": sum(
                stage["winner"] is not None for row in rows.values() for stage in row["result"]["stages"]),
            "small_layer_oracle": small_layers, "controls": control_report, "x_conflicts": conflict_report,
            "interruption": interruption, "prefixes_sha256": digest(prefixes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    verification = verify_archive(args.output, args.baseline)
    write_json(args.output / "verification.json", verification)
    print(json_line(verification))


if __name__ == "__main__":
    main()
