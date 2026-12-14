"""Inspect one observation or replay the frozen three-port prefixes."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from . import audit


HERE = Path(__file__).resolve().parent
PREFIXES = HERE.parent / "scale-results" / "prefixes.json"
COLUMNS = ("shared_x", "port_x", "bound_kx", "anonymous_kx", "hidden_x")


def _cost(history, shared):
    buckets = defaultdict(Counter)
    for row in history:
        for port, (reply, x) in enumerate(zip(row[1:4], row[4:], strict=True)):
            buckets[x if shared else (port, x)][reply] += 1
    return sum(min(c[0], c[1]) for c in buckets.values())


def scores(history):
    """Same frames, changing only the observer's assumptions and interface."""
    bound = audit(history, "bound")
    return [_cost(history, True), _cost(history, False), bound["minimum_net_exceptions"],
            audit(history, "anonymous")["minimum_net_exceptions"],
            audit([row[:4] for row in history])["minimum_net_exceptions"]]


def _digest(data):
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def observations(rows):
    # Discard world descriptions, labels, case names, search witnesses and budgets.
    histories = [row["history"] for row in rows if row["interface"] == "x"]
    if not histories or any(len(frame) != 7 for h in histories for frame in h):
        raise ValueError("expected the archived seven-bit interface")
    return histories


def summary(histories):
    results = [scores(h) for h in histories]

    def totals(records):
        columns = list(zip(*records))
        return {"windows": len(records),
                "incompatible": [sum(cost > 0 for cost in col) for col in columns],
                "sum_minimum_net_exceptions": [sum(col) for col in columns]}

    unique = {_digest(h): costs for h, costs in zip(histories, results)}
    return {"observations_sha256": _digest(histories), "scores_sha256": _digest(results),
            "columns": list(COLUMNS), "all": totals(results), "distinct_observations": totals(list(unique.values())),
            "by_window_length": {str(length): totals([v for h, v in zip(histories, results) if len(h) == length])
                                 for length in sorted(set(map(len, histories)))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--history", type=json.loads, help="JSON rows [k,r...] or [k,r...,x...]")
    options.add_argument("--prefix", type=int, help="1-based row in the archived x subset, in file order")
    options.add_argument("--archive", action="store_true", help="print fresh scores for the archived x prefixes")
    options.add_argument("--verify", action="store_true", help="recompute and compare with the published audit")
    parser.add_argument("--interface", choices=("passive", "bound", "anonymous"),
                        help="interface for --history or --prefix (default: passive)")
    args = parser.parse_args()
    if args.archive or args.verify or args.prefix is not None:
        histories = observations(json.loads(PREFIXES.read_text(encoding="utf-8")))
    if args.archive or args.verify:
        if args.interface:
            parser.error("--interface is for --history or --prefix only")
        result = summary(histories)
        if args.verify:
            if result != json.loads((HERE / "results.json").read_text(encoding="utf-8")):
                parser.error("archived audit changed")
            result = {"status": "passed", "columns": result["columns"], **result["all"]}
    else:
        interface = args.interface or "passive"
        history = args.history
        if args.prefix is not None:
            if not 1 <= args.prefix <= len(histories):
                parser.error(f"--prefix must be in 1..{len(histories)}")
            history = histories[args.prefix - 1]
            if interface == "passive":
                history = [frame[:4] for frame in history]
        try:
            result = audit(history, interface)
        except ValueError as error:
            parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
