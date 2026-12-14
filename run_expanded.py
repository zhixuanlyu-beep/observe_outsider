"""Run the frozen small-world and expanded-world IC experiment."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import islice
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from expanded_matrix import load_frozen
from expanded_world import build_expanded_inputs
from experiment import observer_template
from ic_kernel import graph_spec, reduce_net
from observe_outsider import describe, digest, json_line, write_json
from observer import atom, connect_inputs, read_observer


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("expanded-results")
PAIRS_PER_PART = 24


def execute(case):
    template, observer_digest = observer_template()
    net = template.fork()
    bindings, boundary_evidence = build_expanded_inputs(
        net, case["world"], case["budget"], connect_inputs,
    )
    initial = graph_spec(net)
    resources = reduce_net(net, case["schedule"])
    trace = resources.pop("trace")
    return {"case": case, "observer_sha256": observer_digest, "initial": initial,
            "terminal": graph_spec(net), "trace": trace, "result": read_observer(net),
            "audit_x": [atom(net, f"A{frame}") for frame in range(1, case["budget"] + 1)],
            "resources": resources, "bindings": bindings, "boundary_evidence": boundary_evidence,
            "status": "complete"}


def execute_pair(pair, cases):
    worlds = {name: execute(cases[pair[name]]) for name in ("external", "topology", "rewired")
              if pair[name] is not None}
    return {"pair": pair["id"], "worlds": worlds}


def parallel_pairs(executor, execute_one, pairs, jobs):
    pending = iter(pairs)
    while batch := list(islice(pending, 2 * jobs)):
        yield from executor.map(execute_one, batch)


def run(output, jobs):
    matrix = load_frozen()
    observer, observer_digest = observer_template()
    cases = {case["id"]: case for case in matrix["cases"]}
    execute_one = partial(execute_pair, cases=cases)
    parts = [f"paired-{index:02d}.jsonl.gz"
             for index, _ in enumerate(range(0, len(matrix["pairs"]), PAIRS_PER_PART), 1)]
    output.mkdir(parents=True, exist_ok=True)

    def archive(directory, rows):
        rows = iter(rows)
        for name in parts:
            with write_part(directory / name) as stream:
                for paired in islice(rows, PAIRS_PER_PART):
                    stream.write(json_line(paired) + "\n")
                    yield from paired["worlds"].values()

    with TemporaryDirectory(prefix=".run-", dir=output) as temporary:
        directory = Path(temporary)
        if jobs == 1:
            summary = describe(archive(directory, map(execute_one, matrix["pairs"])))
        else:
            with ProcessPoolExecutor(max_workers=jobs) as executor:
                rows = parallel_pairs(executor, execute_one, matrix["pairs"], jobs)
                summary = describe(archive(directory, rows))
        summary["pairs"] = len(matrix["pairs"])
        if summary["cases"] != len(cases):
            raise ValueError("archive does not contain every frozen case")
        write_json(directory / "summary.json", summary)
        write_json(directory / "manifest.json", {
            "format": "observe-outsider-expanded-manifest-v1",
            "archive_format": "observe-outsider-expanded-paired-v1",
            "matrix_sha256": digest(matrix), "observer": graph_spec(observer),
            "observer_sha256": observer_digest, "parts": parts,
        })
        for name in (*parts, "summary.json", "manifest.json"):
            (directory / name).replace(output / name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    print(json_line(run(args.output, args.jobs)))


if __name__ == "__main__":
    main()
