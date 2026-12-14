"""Build and verify bounded-switch IC fixtures and exhaustive checks."""

import argparse
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from drift_probe import supports
from ic_kernel import graph_spec
from observe_outsider import digest, json_line, write_json
from run_drift_probe import compile_case, generate_trace, replay_observations
from switch_circuit import inspect_live, live_cases, live_trace
from switch_oracle import adaptive_optimum, exhaustive_distance, run_oracle
from switch_probe import adaptive_periods, decode_sweeps, fixed_periods, one_switch_probe
from verify import read_json, read_jsonl_gzip, require


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("switch-probe-results")


def jobs():
    def fixture(name, m, plan, action, changes, flips=(), erased=(), *, noisy=False):
        # Change indices, flips and erasures are zero-based period indices.
        def slots(indices):
            return [(p << m) + plan[p] for p in indices]

        return {"id": name, "schedule": "fifo", "m": m, "contexts": [], "cap": 1,
                "sparsity": 1, "switch_cap": 1, "error_cap": int(noisy), "erasure_cap": int(noisy),
                "periods": [[{"phases": [phase], "pairs": []}] for phase in plan],
                "biases": [[sum(i <= p for i in changes) % 2] for p in range(len(plan))],
                "action": list(action), "flips": slots(flips), "erasures": slots(erased)}

    full = list(range(4)) * 5
    for name, plan in (("full", full), ("short", full[:-1])):
        yield fixture(name + "-empty", 2, plan, [], [3], [7], [15], noisy=True)
        yield fixture(name + "-action", 2, plan, [3], [4], [11], [15], noisy=True)
    grouped = [0, 0, 1, 1, 2, 2, 3, 3]
    yield fixture("grouped-empty", 2, grouped, [], [])
    # Complement the initial bias to cancel a pulse on the first two samples.
    yield fixture("grouped-action", 2, grouped, [0], [0, 2])
    yield fixture("adaptive", 3, [*range(8), 1, 0, 1], [0], [1])


def inspect(row, case):
    net, sizes = compile_case(case)
    require(sizes == row["sizes"] and digest(graph_spec(net)) == digest(row["initial"]),
            "unexpected initial circuit")
    raw = replay_observations(row, case)["raw"]
    size = 1 << case["m"]
    plan = [i % size for i, (clamped, _, _) in enumerate(raw) if clamped]
    bits = [None if erased else bit for clamped, bit, erased in raw if clamped]
    changes = sum(x != y for x, y in zip(case["biases"], case["biases"][1:]))
    require(len(plan) == len(case["periods"]) and changes <= case["switch_cap"],
            "invalid sampling or switch budget")
    name = case["id"]
    decoded = None
    if name == "adaptive":
        # Feed the controller no future receipts and check every next choice.
        used = []

        def read(phase):
            require(phase == plan[len(used)], "adaptive plan diverged from the controller")
            used.append(phase)
            return bits[len(used) - 1]

        decoded = one_switch_probe(size, case["sparsity"], read)
        require(used == plan, "extra adaptive clamps")
    elif name.startswith("full"):
        require(plan == list(range(size)) * 5, "incorrect sweep order")
        decoded = decode_sweeps(bits, size, case["sparsity"], case["switch_cap"],
                                case["error_cap"], case["erasure_cap"])
    if decoded is not None:
        require(decoded == case["action"], "incorrect action")
    return {"case": case, "plan": plan, "receipts": bits, "decoded": decoded,
            "switches": changes, "initial_cells": sizes["initial_cells"]}


def check_adaptive():
    results = []
    for size in (3, 4, 5, 6, 8, 16):
        for s in range(1, (size - 1) // 2 + 1):
            if size == 16 and s > 2:
                continue
            deadline = adaptive_periods(size, s)
            worst = count = 0
            for action in supports(size, s):
                for bias, change in product((0, 1), range(1, deadline + 1)):
                    plan = []

                    def read(phase):
                        bit = int(phase in action) ^ bias ^ int(len(plan) >= change)
                        plan.append(phase)
                        return bit

                    answer = one_switch_probe(size, s, read)
                    require(answer == sorted(action) and len(plan) <= deadline, "adaptive counterexample")
                    worst = max(worst, len(plan))
                    count += 1
            require(worst == deadline, "predicted worst case never reached")
            result = {"size": size, "sparsity": s, "worlds": count, "worst": worst, "bound": deadline}
            if size <= 6:
                optimum = adaptive_optimum(size, s)
                require(optimum == worst, "minimax game contradicts the bounds")
                result["minimax"] = optimum
            results.append(result)
    return results


def check_noise():
    # Enumerate raw tapes directly, including absent errors and endpoint losses.
    results = []
    for size, r, e, d in ((3, 1, 1, 1), (4, 2, 0, 1), (4, 0, 1, 0)):
        n = fixed_periods(size, 1, r, e, d)
        count = 0
        for action in supports(size, 1):
            for change_count in range(r + 1):
                for changes in combinations(range(1, n), change_count):
                    for bias in (0, 1):
                        clean = [int(p % size in action) ^ bias ^ (sum(t <= p for t in changes) % 2)
                                 for p in range(n)]
                        for loss in range(-1, n if d else 0):
                            for flip in range(-1, n if e else 0):
                                if flip == loss >= 0:
                                    continue
                                samples = clean.copy()
                                if loss >= 0:
                                    samples[loss] = None
                                if flip >= 0:
                                    samples[flip] ^= 1
                                require(decode_sweeps(samples, size, 1, r, e, d) == sorted(action),
                                        "mixed noise counterexample")
                                count += 1
        results.append({"size": size, "switches": r, "flips": e, "erasures": d, "worlds": count})
    return results


def summarize(rows):
    by_id = {row["case"]["id"]: row for row in rows}
    alias = by_id["live-two-switches"]
    valid = by_id["live-1-0-7"]
    require(all(alias[key] == valid[key] for key in ("plan", "receipts", "decoded")),
            "out-of-model calibration no longer mimics the singleton")
    for label, distance in (("full", 4), ("short", 3), ("grouped", 0)):
        left, right = (by_id[label + suffix] for suffix in ("-empty", "-action"))
        require(left["plan"] == right["plan"] and left["case"]["action"] != right["case"]["action"],
                "expected a pair of different actions on the same plan")
        require((left["receipts"] == right["receipts"]) == (label != "full"), "wrong collision")
        require(exhaustive_distance(left["plan"], 4, 1, 1) == distance, "unexpected raw distance")
    oracle = run_oracle()
    for size in (3, 4):
        for length, result in oracle[f"D={size},s=1,r=1"].items():
            require(result["optimum_distance"] == int(length) // size - 1, "fixed bound contradicted")
    return {"status": "passed", "native_replays": len(rows), "readings_sha256": digest(rows),
            "live_in_model": sum(1 for case in live_cases()) - 1,
            "out_of_model_alias": [valid["case"]["id"], alias["case"]["id"]],
            "fixed": oracle, "adaptive": check_adaptive(), "noise": check_noise()}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for case in jobs():
                row = generate_trace(case)
                rows.append(inspect(row, case))
                stream.write(json_line(row) + "\n")
            for case in live_cases():
                row = live_trace(case)
                rows.append(inspect_live(row, case))
                stream.write(json_line(row) + "\n")
        result = summarize(rows)
        write_json(directory / "readings.json", rows)
        write_json(directory / "verification.json", result)
        for name in ("worlds.jsonl.gz", "readings.json", "verification.json"):
            (directory / name).replace(output / name)
    return result


def verify_archive(output):
    inventory = [(inspect, case) for case in jobs()] + [(inspect_live, case) for case in live_cases()]
    rows = [check(row, case) for row, (check, case) in
            zip(read_jsonl_gzip(output / "worlds.jsonl.gz"), inventory, strict=True)]
    result = summarize(rows)
    require(rows == read_json(output / "readings.json") and result == read_json(output / "verification.json"),
            "archive differs from replay")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))
