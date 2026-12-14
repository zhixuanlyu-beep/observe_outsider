"""Run the frozen native IC scale experiment and archive each prefix."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import graph_spec, reduce_net
from observe_outsider import digest, json_line, write_json
from scale_bounds import certify


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("scale-results")
FORMAT = "observe-outsider-scale-v1"
WORLD_ARCHIVE = "worlds.jsonl.gz"
OBSERVER_ARCHIVE = "observer.jsonl.gz"


def world_jobs(matrix):
    return [(case, interface, frames) for case in matrix["cases"]
            for interface in matrix["interfaces"] for frames in matrix["budgets"]]


def reduce_world(job):
    from scale_world import compile_world, read_history

    case, interface, frames = job
    net, sizes = compile_world(case["world"], interface, frames)
    initial = graph_spec(net)
    resources = reduce_net(net, case["schedule"])
    trace = resources.pop("trace")
    return {"case": case, "interface": interface, "frames": frames, "sizes": sizes,
            "initial": initial, "terminal": graph_spec(net), "resources": resources,
            "trace": trace, "status": "complete", "history": read_history(net, interface, frames)}


def observation_key(interface, history):
    return digest([interface, history])


def write_worlds(directory, matrix, jobs):
    seen = {interface: {frames: {} for frames in matrix["budgets"]} for interface in matrix["interfaces"]}
    records = []

    def archive(rows):
        with write_part(directory / WORLD_ARCHIVE) as stream:
            for row in rows:
                key = observation_key(row["interface"], row["history"])
                stream.write(json_line({**row, "observation": key}) + "\n")
                seen[row["interface"]][row["frames"]][key] = row["history"]
                records.append({"case": row["case"]["id"], "group": row["case"]["group"],
                                "background_components": len(row["case"]["world"]["components"]),
                                "world_has_external": row["case"]["world"]["external"] is not None,
                                "interface": row["interface"], "frames": row["frames"],
                                "world_initial_cells": row["resources"]["initial_cells"],
                                "observation": key})

    work = world_jobs(matrix)
    if jobs == 1:
        archive(map(reduce_world, work))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            archive(pool.map(reduce_world, work))
    return seen, records


def certify_observation(output, interface, history):
    from scale_grammar import ordinary_cost_floor, witness_spec
    from scale_world import compile_world, read_history

    for kind in ("ordinary", "external"):
        winner = output[kind]
        if winner is None:
            continue
        spec = witness_spec(winner)
        net, _ = compile_world(spec, interface, len(history))
        if len(net.nodes) != winner["cells"]:
            raise ValueError(f"{kind} witness cost differs from its initial graph")
        reduce_net(net)
        if tuple(map(tuple, read_history(net, interface, len(history)))) != tuple(map(tuple, history)):
            raise ValueError(f"{kind} witness did not replay the observation")
        output[kind] = {**winner, "world": spec}

    first_unsearched = len(output["ordinary_layers"])
    floor = ordinary_cost_floor(first_unsearched, interface, len(history))
    return {**output, **certify(output["ordinary"], output["external"], floor)}


def write_observer(directory, observations, limits):
    from scale_observer import search_histories

    records = {}
    with write_part(directory / OBSERVER_ARCHIVE) as stream:
        for interface, windows in observations.items():
            for frames, histories in windows.items():
                outputs, traces = search_histories(tuple(histories.values()), interface, **limits)
                for key, output in zip(histories, outputs, strict=True):
                    records[key] = {"interface": interface, "frames": frames, "history": histories[key],
                                    **certify_observation(output, interface, histories[key])}
                for trace in traces:
                    stream.write(json_line({"interface": interface, "frames": frames,
                                            "observations": list(histories), "native": trace}) + "\n")
    return records


def summarize(prefixes):
    pools = {}
    for row in prefixes:
        pool = pools.setdefault((row["group"], row["interface"], row["frames"]), [])
        pool.append(row)
    return [{"group": group, "interface": interface, "frames": frames, "worlds": len(pool),
             "result_counts": dict(Counter(row["result"] for row in pool)),
             "with_ordinary_witness": sum(row["U_O"] is not None for row in pool),
             "with_external_witness": sum(row["U_E"] is not None for row in pool),
             "physical_world_cells": [min(row["world_initial_cells"] for row in pool),
                                      max(row["world_initial_cells"] for row in pool)],
             "ordinary_budget_covered_through": sorted({row["ordinary_budget_covered_through"] for row in pool})}
            for (group, interface, frames), pool in sorted(pools.items())]


def run(output, jobs=1, *, ordinary_limit=4, external_limit=2, limit_interactions=None):
    from scale_matrix import load_frozen

    matrix = load_frozen()
    limits = {"ordinary_limit": ordinary_limit, "external_limit": external_limit,
              "limit_interactions": limit_interactions}
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".scale-", dir=output) as temporary:
        directory = Path(temporary)
        observations, worlds = write_worlds(directory, matrix, jobs)
        results = write_observer(directory, observations, limits)
        prefixes = [{**world, **results[world["observation"]]} for world in worlds]
        summary = {"world_runs": len(worlds), "unique_observations": len(results),
                   "limits": limits, "windows": summarize(prefixes)}
        write_json(directory / "prefixes.json", prefixes)
        write_json(directory / "summary.json", summary)
        write_json(directory / "manifest.json", {"format": FORMAT, "matrix_sha256": digest(matrix),
                                                 "limits": limits, "world_archive": WORLD_ARCHIVE,
                                                 "observer_archive": OBSERVER_ARCHIVE,
                                                 "prefixes": "prefixes.json"})
        for name in (WORLD_ARCHIVE, OBSERVER_ARCHIVE, "prefixes.json", "summary.json", "manifest.json"):
            (directory / name).replace(output / name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--ordinary-limit", type=int, choices=range(-1, 5), default=4)
    parser.add_argument("--external-limit", type=int, choices=range(-1, 3), default=2)
    parser.add_argument("--limit-interactions", type=int)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.limit_interactions is not None and args.limit_interactions < 0:
        parser.error("--limit-interactions must be nonnegative")
    summary = run(args.output, args.jobs, ordinary_limit=args.ordinary_limit, external_limit=args.external_limit,
                  limit_interactions=args.limit_interactions)
    print(json_line({key: value for key, value in summary.items() if key != "windows"}))


if __name__ == "__main__":
    main()
