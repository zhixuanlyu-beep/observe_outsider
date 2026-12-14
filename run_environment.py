"""Run environmental interference on every frozen expansion case."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from environment_matrix import MODES, load_frozen
from environment_world import append_environment
from expanded_matrix import load_frozen as load_expansion
from expanded_world import build_expanded_inputs
from experiment import observer_template
from ic_kernel import graph_spec, reduce_net
from observe_outsider import describe, digest, json_line, write_json
from observer import atom, connect_inputs, read_observer
from run_expanded import parallel_pairs


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("environment-results")
CASES_PER_PART = 24


def execute(case, mode):
    observer, observer_digest = observer_template()
    net = observer.fork()
    bindings, evidence = build_expanded_inputs(net, case["world"], case["budget"], connect_inputs)
    environment = append_environment(net, case, evidence, mode)
    initial = graph_spec(net)
    resources = reduce_net(net, case["schedule"])
    trace = resources.pop("trace")
    return {"case": case, "interference": mode, "observer_sha256": observer_digest,
            "initial": initial, "terminal": graph_spec(net), "trace": trace,
            "result": read_observer(net), "audit_x": [atom(net, f"A{n}") for n in range(1, case["budget"] + 1)],
            "bindings": bindings, "boundary_evidence": evidence, "environment": environment,
            "resources": resources, "status": "complete"}


def execute_case(case):
    return {"case_id": case["id"], "variants": {mode: execute(case, mode) for mode in MODES}}


def run(output, jobs):
    expansion = load_expansion()
    matrix = load_frozen(expansion)
    observer, observer_digest = observer_template()
    parts = [f"environment-{index:02d}.jsonl.gz"
             for index, _ in enumerate(range(0, len(expansion["cases"]), CASES_PER_PART), 1)]
    modes = Counter()
    output.mkdir(parents=True, exist_ok=True)

    def archive(directory, records):
        records = iter(records)
        for name in parts:
            with write_part(directory / name) as stream:
                for paired in islice(records, CASES_PER_PART):
                    stream.write(json_line(paired) + "\n")
                    for mode, row in paired["variants"].items():
                        modes[mode] += 1
                        yield row

    with TemporaryDirectory(prefix=".run-", dir=output) as temporary:
        directory = Path(temporary)
        if jobs == 1:
            summary = describe(archive(directory, map(execute_case, expansion["cases"])))
        else:
            with ProcessPoolExecutor(max_workers=jobs) as executor:
                records = parallel_pairs(executor, execute_case, expansion["cases"], jobs)
                summary = describe(archive(directory, records))
        summary["interference_modes"] = dict(modes)
        if summary["cases"] != len(matrix["cases"]):
            raise ValueError("archive does not contain the complete interference matrix")
        write_json(directory / "summary.json", summary)
        write_json(directory / "manifest.json", {
            "format": "observe-outsider-environment-manifest-v1",
            "archive_format": "observe-outsider-environment-variants-v1",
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
