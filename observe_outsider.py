"""Run and verify the preregistered passive IC observer experiment."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from matrix import freeze


ROOT = Path(__file__).resolve().parent
FROZEN = ROOT / "experiment-matrix.json"
RESULTS = ROOT / "results"


def json_line(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(json_line(value).encode("utf-8")).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_matrix():
    matrix = json.loads(FROZEN.read_text(encoding="utf-8"))
    if matrix != freeze():
        raise ValueError("Frozen experiment matrix differs from its declaration")
    return matrix


def describe(rows):
    policies = Counter()
    verdicts = Counter()
    confirmations = Counter()
    incomplete = []
    interactions = 0
    peak = 0
    for row in rows:
        case = row["case"]
        policies[case["schedule"]] += 1
        resources = row.get("resources") or {}
        interactions += resources.get("primitive_interactions", 0)
        peak = max(peak, resources.get("peak_live_cells", 0))
        if row["status"] != "complete":
            incomplete.append({"case": case["id"], "reason": row.get("error")})
            continue
        result = row["result"]
        verdicts[result["status"]] += 1
        first = result["first_confirmation_frame"]
        if first is not None:
            confirmations[str(first)] += 1
    return {"cases": sum(policies.values()), "schedules": dict(policies),
            "verdicts": dict(verdicts), "first_confirmation_frames": dict(confirmations),
            "interactions": interactions, "peak_live_cells": peak, "incomplete": incomplete}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for command in ("run", "verify", "analyze"):
        subparser = subcommands.add_parser(command)
        subparser.add_argument("--output", type=Path, default=RESULTS)
        if command in ("run", "verify"):
            subparser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1),
                                   help="Number of independent worker processes")
        if command == "run":
            subparser.add_argument("--limit-interactions", type=int, default=None,
                                   help="Retain incomplete cases at this diagnostic step limit")
    args = parser.parse_args()
    if args.command == "analyze":
        from analysis import check_analysis, generate_analysis
        args.output.mkdir(parents=True, exist_ok=True)
        analysis = generate_analysis()
        errors = check_analysis(analysis)
        if errors:
            raise ValueError("; ".join(errors))
        write_json(args.output / "identifiability.json", analysis)
        return
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.command == "run":
        if args.limit_interactions is not None and args.limit_interactions < 0:
            parser.error("--limit-interactions must be nonnegative")
        from experiment import run
        summary = run(args.output, args.limit_interactions, args.jobs)
        print(json_line(summary))
        raise SystemExit(bool(summary["incomplete"]))
    from verify import verify_archive
    verified = verify_archive(args.output, args.jobs)
    write_json(args.output / "verification.json", verified)
    print(json_line({key: value for key, value in verified.items() if key != "rows"}))
    raise SystemExit(verified["status"] != "passed")


if __name__ == "__main__":
    main()
