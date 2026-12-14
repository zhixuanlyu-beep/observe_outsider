"""Check the walk theorem, its finite cases and small unrestricted games."""

import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path

from multi_switch import advance, choose_next, design, feasible_labels, walk_periods, walk_probe
from multi_switch_oracle import optimum
from walk_trees import tree_labels


DEFAULT = Path(__file__).resolve().with_name("switch-probe-results") / "walk-audit.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tail_depth(labels, previous):
    """Explore both answers to the balanced comparison from the last phase."""
    if len(labels) == 1:
        return 0
    phases = range(len(next(iter(labels))))
    ones = [sum(word[previous] != word[v] for word in labels) for v in phases]
    phase = min(phases, key=lambda v: abs(len(labels) - 2 * ones[v]))
    require(0 < ones[phase] < len(labels), "failed split")
    require(phase == choose_next(labels, previous), "different split rule")
    depths = []
    for answer in (0, 1):
        child = {}
        for word, left in labels.items():
            if (word[phase] ^ word[previous]) == answer:
                child[word] = left
            elif left:
                child[word] = left - 1
        require(child == advance(labels, previous, phase, answer), "wrong budget update")
        depths.append(tail_depth(child, phase))
    return 1 + max(depths)


def exhaust_prefix(size, switches):
    """Enumerate all relative labels and all errors modulo a label translation."""
    tour, checks = design(size, switches)
    edges = [tuple(sorted(pair)) for pair in zip(tour, tour[1:])]
    width = switches // 2 + 1
    steps = (1, 3) if switches == 3 and size >= 10 else range(1, width + 1)
    expected = {tuple(sorted((i, (i + j) % size))) for i in range(size) for j in steps}
    require(set(edges) == expected and len(edges) == size * width and tour[0] == tour[-1] == 0,
            "the prescribed edges were not walked exactly once")

    # Raw brute-force distances on the entire quotient cube, including dense
    # labellings. An integer has one bit per edge, in physical query order.
    code = {}
    for mask in range(0, 1 << size, 2):
        word = tuple((mask >> i) & 1 for i in range(size))
        edge_word = sum((word[a] ^ word[b]) << j for j, (a, b) in enumerate(edges))
        code[word] = edge_word

    counts = Counter()
    mixed = Counter()
    for weight in range(switches + 1):
        for indices in combinations(range(len(edges)), weight):
            observed = sum(1 << i for i in indices)
            labels = {word: switches - distance for word, encoded in code.items()
                      if (distance := (encoded ^ observed).bit_count()) <= switches}
            comparison = {edge: observed >> i & 1 for i, edge in enumerate(edges)}
            require(labels == feasible_labels(size, switches, comparison, checks),
                    f"prefix decoder disagrees at {(size, switches, indices)}")
            require(labels == tree_labels(size, switches, comparison),
                    f"tree decoder disagrees at {(size, switches, indices)}")
            depth = tail_depth(labels, tour[-1])
            counts[len(labels), depth] += 1
            if switches == 3 and size < 10:
                # A single substituted raw sample can invert two adjacent
                # comparisons. A weight-three error therefore needs such a pair.
                adjacent = any(j == i + 1 for i, j in zip(indices, indices[1:]))
                if weight < 3 or adjacent:
                    special = sorted(labels.values()) == [0, 0, 2]
                    if not special:
                        require(depth <= 3, "mixed case outside the three-query bound")
                    mixed["special" if special else "ordinary"] += 1
    worst = max(depth for _, depth in counts)
    require(len(tour) + worst == walk_periods(size, 1, switches), "tail deadline mismatch")
    return {"size": size, "switches": switches, "prefix_periods": len(tour), "mixed_check": dict(mixed),
            "error_sets": sum(counts.values()), "relative_labels": len(code), "worst_tail": worst,
            "decoders_checked": ["direct", "cycles", "trees"],
            "histogram": [{"candidates": n, "tail": depth, "cases": count}
                          for (n, depth), count in sorted(counts.items())]}


def check_games():
    cases = [(size, 1, r) for size in range(3, 7) for r in (2, 3)]
    cases += [(5, 2, 2), (4, 1, 4), (4, 1, 0), (4, 1, 1)]
    results = []
    for size, s, r in cases:
        value = optimum(size, s, r)
        require(value <= size * (r + 1), "game exceeds nonadaptive bound")
        if r >= 2 and size >= 2 * (r // 2 + 1) + 1:
            require(value == walk_periods(size, s, r), "unrestricted game contradicts walk theorem")
        if size == 3 and r in (2, 3):
            require(value == size * (r + 1), "small counterexample changed")
        if r <= 1:
            require(value == size + 3 * r, "reference game mismatch")
        results.append({"size": size, "sparsity": s, "switches": r, "minimax": value})
    return results


def sample_case(size, action, r, change_points, flipped=(), erased=()):
    """Changes occur before the indicated period. Recorded values omit labels."""
    plan, observed = [], []
    s = max(1, len(action))

    def read(v):
        p = len(plan)
        plan.append(v)
        bias = sum(t <= p for t in change_points) % 2
        bit = None if p in erased else int(v in action) ^ bias ^ int(p in flipped)
        observed.append(bit)
        return bit

    result = walk_probe(size, s, r, read, len(erased), flips=len(flipped))
    require(result == action, "end-to-end recovery failed")
    return {"size": size, "sparsity": s, "switch_cap": r, "action": action,
            "changes": list(change_points), "flipped": list(flipped), "erased": list(erased),
            "phases": plan, "receipts": observed, "decoded": result,
            "deadline": walk_periods(size, s, r, len(erased), flips=len(flipped))}


def audit():
    fixed = [exhaust_prefix(n, 3) for n in range(5, 11)]
    fixed += [exhaust_prefix(n, r) for n, r in ((5, 2), (7, 4), (7, 5))]
    examples = [sample_case(16, [3, 13], 2, [1, 24]),
                sample_case(16, [], 3, [32, 34, 35]),
                sample_case(16, [1, 3, 7], 4, [1, 24, 25, 49]),
                sample_case(64, [0, 18, 51], 5, [192, 194, 195, 196, 197])]
    examples.append(sample_case(16, [1, 3, 7], 2, [3, 51], [26], [0, 1]))
    examples.append(sample_case(16, [0, 2], 1, [1], [33]))
    # Two pairs of raw tapes sharing every request and all but the final bit.
    for empty, singleton in (
        (sample_case(7, [], 3, [21, 23, 24], [25]),
         sample_case(7, [4], 3, [9, 10, 20], [4])),
        (sample_case(16, [], 5, [80, 82, 83, 84, 85], [86, 88]),
         sample_case(16, [11], 5, [41, 42, 48, 49, 79], [11, 17])),
    ):
        require(empty["phases"] == singleton["phases"]
                and empty["receipts"][:-1] == singleton["receipts"][:-1]
                and empty["receipts"][-1] != singleton["receipts"][-1],
                "odd mixed pair failed to separate at the last sample")
        examples.extend([empty, singleton])
    require(all(len(case["phases"]) == case["deadline"] for case in examples),
            "worst-case fixtures failed to attain their deadlines")
    return {"status": "passed", "prefixes": fixed, "games": check_games(), "examples": examples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    record = audit()
    if args.verify:
        require(record == json.loads(args.output.read_text(encoding="utf-8")), "walk audit changed")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": record["status"], "games": len(record["games"]),
                      "prefix_error_sets": sum(row["error_sets"] for row in record["prefixes"])}))
