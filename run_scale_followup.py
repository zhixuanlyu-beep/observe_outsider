"""Run the budget-capped passive scale follow-up against the frozen baseline."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from observe_outsider import json_line, write_json
from scale_followup import (CONFLICT_FILE, DEFAULT_BASELINE, DEFAULT_OUTPUT, FORMAT, PREFIX_FILE, TRACE_FILE,
                            load_baseline, main_prefixes, main_query, make_prefix, make_query, run_query, summarize)
from scale_followup_observer import ORDINARY, XOR


def interruption_query(full):
    trace = full["trace"]
    first, second = trace["stages"]
    if len(second["native"]["trace"]) <= 1:
        raise ValueError("interruption fixture needs a nontrivial second layer")
    budget = len(trace["router"]["trace"]) + len(first["native"]["trace"]) + 1
    return {**full["query"], "id": "interruption/partial", "limit_interactions": budget}


def interruption_fixture(indexed):
    row = indexed["acceptance/prefix-a/fifo", "passive", 4]
    return make_query("interruption/full", row["history"], "passive", 300, layers={ORDINARY: (0,), XOR: (1,)})


def run(output, baseline=DEFAULT_BASELINE, *, limit_interactions=None):
    from scale_followup_controls import control_queries, x_conflict_certificates

    if output.resolve() == baseline.resolve():
        raise ValueError("followup output must be separate from the baseline")
    if limit_interactions is not None and limit_interactions < 0:
        raise ValueError("interaction budget must be nonnegative")
    matrix, _, indexed, source = load_baseline(baseline)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".scale-followup-", dir=output) as temporary:
        directory = Path(temporary)
        records = {}
        with write_part(directory / TRACE_FILE) as stream:
            def archive(query):
                identifier = query["id"]
                if identifier not in records:
                    record = run_query(query)
                    stream.write(json_line(record) + "\n")
                    records[identifier] = {"query": query, "result": record["result"]}
                    return record
                if records[identifier]["query"] != query:
                    raise ValueError("native search identifier aliases different queries")
                return records[identifier]

            prefixes = []
            for row in main_prefixes(indexed):
                query = main_query(row, limit_interactions)
                prefixes.append(make_prefix(row, None if query is None else archive(query)))
            for query in control_queries(matrix, indexed):
                archive(query)
            full = archive(interruption_fixture(indexed))
            archive(interruption_query(full))

        summary = summarize(prefixes)
        write_json(directory / PREFIX_FILE, prefixes)
        write_json(directory / CONFLICT_FILE, x_conflict_certificates(matrix, indexed))
        write_json(directory / "summary.json", summary)
        write_json(directory / "manifest.json", {"format": FORMAT, **source, "limit_interactions": limit_interactions,
                                                 "observer_archive": TRACE_FILE, "prefixes": PREFIX_FILE,
                                                 "x_conflicts": CONFLICT_FILE})
        for name in (TRACE_FILE, PREFIX_FILE, CONFLICT_FILE, "summary.json", "manifest.json"):
            (directory / name).replace(output / name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit-interactions", type=int, help="cap each main-prefix native reduction")
    args = parser.parse_args()
    if args.limit_interactions is not None and args.limit_interactions < 0:
        parser.error("--limit-interactions must be nonnegative")
    print(json_line(run(args.output, args.baseline, limit_interactions=args.limit_interactions)))


if __name__ == "__main__":
    main()
