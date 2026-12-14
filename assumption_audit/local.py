"""Audit local reports without assuming a frame clock or cross-port alignment."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

VIEWS = ("paired", "unpaired", "hidden-k", "pooled")
RESULTS = Path(__file__).with_name("local-results.json")


def _events(log, width):
    if not isinstance(log, (list, tuple)):
        raise ValueError("a log must be a sequence of events")
    for event in log:
        if (not isinstance(event, (list, tuple)) or len(event) != width
                or any(type(v) is not int or v not in (0, 1) for v in event)):
            raise ValueError(f"each event must contain {width} binary integers")
        yield tuple(event)


def _paired(log):
    counts = [[0, 0] for _ in range(4)]
    for k, x, r in _events(log, 3):
        counts[2 * k + x][r] += 1
    return {"reply_counts_by_kx": counts, "minimum": sum(map(min, counts))}


def _unpaired(data):
    if (not isinstance(data, (tuple, list)) or len(data) != 5
            or any(type(n) is not int or n < 0 for n in data) or data[4] > sum(data[:4])):
        raise ValueError("expected nonnegative counts [n00,n01,n10,n11,ones] with ones <= total")
    # For any truth table, match as many 1s and 0s as possible. Every
    # excess/missing 1 costs precisely one bit; all pairings are admissible.
    possible = {0}
    for n in data[:4]:
        possible |= {m + n for m in possible}
    return {"attainable_ones": sorted(possible), "observed_ones": data[4],
            "minimum": min(abs(m - data[4]) for m in possible)}


def analyze(logs, view="paired"):
    """No frame ID, shared timestamp, target label, or world description is accepted."""
    if not isinstance(logs, (list, tuple)) or not logs:
        raise ValueError("supply port logs or a nonempty pool")
    result = {"view": view, "external_source": "not_identifiable"}
    if view == "pooled":
        # No capacity per latent port. Two constant responders, indexed by r,
        # emit exactly the desired multiset (one may be silent).
        sizes = Counter(r for k, x, r in _events(logs, 3))
        return {**result, "minimum_net_exceptions": 0, "forced_exception_ports": None,
                "witness": {"assign_by": "r", "constant_outputs": [0, 1],
                            "event_counts": [sizes[0], sizes[1]]}}
    if view == "hidden-k":
        # This is one possible finite completion, not an estimate of k.
        logs = [[(r, x, r) for x, r in _events(log, 2)] for log in logs]
        result["witness"] = {"hidden_k": "r", "law": "f_i(k,x)=k"}
    elif view not in ("paired", "unpaired"):
        raise ValueError("unknown view")
    evaluate = _unpaired if view == "unpaired" else _paired
    ports = [evaluate(log) for log in logs]
    return {**result, "ports": ports,
            "minimum_net_exceptions": sum(p["minimum"] for p in ports),
            "forced_exception_ports": [i for i, p in enumerate(ports) if p["minimum"]]}


def project(history, view):
    """Forget frame boundaries before inference; keep only the requested evidence."""
    streams = [sorted((row[0], row[i + 4], row[i + 1]) for row in history) for i in range(3)]
    if view == "paired":
        return streams
    if view == "pooled":
        return sorted(event for log in streams for event in log)
    if view == "hidden-k":
        return [sorted((x, r) for _, x, r in log) for log in streams]
    if view == "unpaired":
        totals = []
        for log in streams:
            keys = Counter(2 * k + x for k, x, _ in log)
            totals.append([keys[i] for i in range(4)] + [sum(r for _, _, r in log)])
        return totals
    raise ValueError("unknown view")


def schedule_witness():
    """Examples of possible schedules, not inferred times or inferred durations."""
    logs = {"A": [[0, 0, 1], [1, 0, 0]], "B": [[1, 0, 1], [0, 0, 0]]}
    examples = []
    for steps in (["A", "B", "A", "B"], ["B", "B", "A", "A"], ["AB", "AB"]):
        events = {p: iter(log) for p, log in logs.items()}
        state = {"A": 0, "B": 0}
        trace = []
        for step in steps:
            for p in step:
                state[p] = next(events[p])[2]
            trace.append([state["A"], state["B"]])
        examples.append({"updates": steps, "held_outputs": trace, "overlap": [1, 1] in trace})
    return {"logs": logs, "schedules": examples}


def _digest(data):
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def summarize(histories):
    # Original frame-based inference is only a comparator, not an input to analyze().
    from . import audit
    scores = []
    for history in histories:
        local = [analyze(project(history, view), view) for view in VIEWS]
        bound = audit(history, "bound")
        if any(local[0][k] != bound[k] for k in ("minimum_net_exceptions", "forced_exception_ports")):
            raise ValueError("local evidence disagrees with the labelled frame baseline")
        grouped = audit(history, "anonymous")
        scores.append([p["minimum_net_exceptions"] for p in [*local, grouped]])

    def totals(rows):
        columns = list(zip(*rows))
        return {"windows": len(rows), "incompatible": [sum(v > 0 for v in c) for c in columns],
                "sum_minimum_net_exceptions": [sum(c) for c in columns]}

    return {"observations_sha256": _digest(histories), "scores_sha256": _digest(scores),
            "port_events": 3 * sum(map(len, histories)),
            "columns": [*VIEWS, "legacy_frame_anonymous"], "all": totals(scores),
            "distinct_local_views": {v: len({_digest(project(h, v)) for h in histories}) for v in VIEWS},
            "by_original_window": {
                str(length): totals([s for h, s in zip(histories, scores) if len(h) == length])
                for length in sorted(set(map(len, histories)))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--logs", type=json.loads, help="local JSON records in the selected view (see LOCAL.md)")
    group.add_argument("--prefix", type=int, help="1-based window in the archived x subset")
    group.add_argument("--schedules", action="store_true", help="same local logs, different joint schedules")
    group.add_argument("--archive", action="store_true", help="print the recomputed archive comparison")
    group.add_argument("--verify", action="store_true", help="check results against the frozen comparison")
    parser.add_argument("--view", choices=VIEWS, help="for --logs or --prefix (default: paired)")
    args = parser.parse_args()
    view = args.view or "paired"
    if args.view and (args.schedules or args.archive or args.verify):
        parser.error("--view applies only to --logs or --prefix")
    if args.prefix is not None or args.archive or args.verify:
        from .__main__ import PREFIXES, observations
        histories = observations(json.loads(PREFIXES.read_text(encoding="utf-8")))
    if args.schedules:
        result = schedule_witness()
    elif args.archive or args.verify:
        result = summarize(histories)
        if args.verify:
            if result != json.loads(RESULTS.read_text(encoding="utf-8")):
                parser.error("local audit differs from frozen results")
            result = {"status": "passed", "columns": result["columns"], **result["all"]}
    else:
        logs = args.logs
        if args.prefix is not None:
            if not 1 <= args.prefix <= len(histories):
                parser.error(f"--prefix must be in 1..{len(histories)}")
            logs = project(histories[args.prefix - 1], view)
        try:
            result = analyze(logs, view)
        except ValueError as error:
            parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
