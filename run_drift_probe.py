"""Replay fixed neutral clamps with calibration that changes every period."""

import argparse
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from drift_probe import (compatible_raw_supports, compatible_supports, decode_raw_paths, fixed_schedule, interval_blocks,
                         noiseless_budget, raw_distance, supports)
from ic_kernel import Net, graph_spec, reduce_net
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from observer import Circuit, atom
from run_phase_probe import context
from verify import read_json, read_jsonl_gzip
from verify_scale import read_atom


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("drift-probe-results")


def jobs():
    def case(name, m, cap, e, d, action, flips=(), erasures=(), *,
             dropped=False, singleton=False, bias_flip=(), pairs_only=False, sparsity=1):
        q = 1 << m
        fibres = [list(range(g, q, 2)) for g in range(2)]
        if singleton:
            periods = [[{"phases": [2 * p + g], "pairs": []} for g in range(2)] for p in range(q // 2)]
        else:
            periods = fixed_schedule(fibres, sparsity, 2 * e + d + 1, cap, pairs_only=pairs_only)
        if dropped:
            periods[0][0] = {"phases": [], "pairs": []}
        biases = [[(p + g) % 2 ^ int((p, g) in bias_flip) for g in range(2)] for p in range(len(periods))]
        return {"id": name, "schedule": "fifo", "m": m, "contexts": [1], "sparsity": sparsity, "error_cap": e, "erasure_cap": d,
                "cap": cap, "periods": periods, "biases": biases, "action": list(action),
                "flips": list(flips), "erasures": list(erasures)}

    yield case("separate-pairs", 3, 2, 1, 0, (0,), (0,))
    yield case("packed-pairs", 3, 4, 1, 0, (0,), (0,))
    yield case("mixed-raw-noise", 3, 4, 1, 1, (7,), (1,), (8,))
    yield case("noiseless-overlap", 4, 3, 0, 0, (4,))
    yield case("odd-cap-erasure", 3, 3, 0, 1, (0,), erasures=(8,))
    yield case("odd-cap-flip", 3, 3, 1, 0, (0,), (0,))
    yield case("odd-cap-pairs", 3, 3, 1, 0, (0,), (0,), pairs_only=True)
    yield case("even-nondivisor-flip", 4, 6, 1, 0, (0,), (0,))
    yield case("odd-nondivisor-mixed", 4, 5, 1, 1, (0, 2, 4), (0,), (16,), sparsity=3)
    yield case("single-sample-empty", 3, 1, 0, 0, (), singleton=True)
    yield case("single-sample-action", 3, 1, 0, 0, (0,), singleton=True, bias_flip=((0, 0),))
    yield case("below-bound-empty", 3, 2, 1, 0, (), (24,), dropped=True)
    yield case("below-bound-action", 3, 2, 1, 0, (0,), (32,), dropped=True)


def compile_case(case):
    net = Net()
    circuit = Circuit(net)
    cells = Counter()

    def take(category, operation, *args):
        start = net.next
        result = operation(*args)
        cells[category] += net.next - start
        return result

    q = 1 << case["m"]
    action = set(case["action"])
    flips, erasures = set(case["flips"]), set(case["erasures"])
    for p, blocks in enumerate(case["periods"]):
        sampled = {v for block in blocks for v in block["phases"]}
        bias = [take("calibration_tape", circuit.constant, bit) for bit in case["biases"][p]]
        received, flags = [], []
        for v in range(q):
            slot = p * q + v
            group = context(v, case["contexts"])
            clamp = take("clamp_tape", circuit.constant, int(v in sampled))
            natural = take("natural_input_tape", circuit.constant, case["biases"][p][group] ^ int(v in action))
            entry = take("action_tape", circuit.constant, int(v in action))
            neutral = take("constants", circuit.constant, 0)
            local = take("clamp", circuit.select, clamp, natural, neutral)
            law = take("receipt_law", circuit.xor, local, bias[group])
            raw = take("external_entry", circuit.xor, law, entry)
            error = take("raw_error_tape", circuit.constant, int(slot in flips))
            seen = take("raw_error_channel", circuit.xor, error, raw)
            flag = take("raw_erasure_tape", circuit.constant, int(slot in erasures))
            received.append(seen)
            flags.append(flag)
            take("audit_readout", circuit.output, f"C{slot}", clamp)
            take("audit_readout", circuit.output, f"Y{slot}", seen)
            take("audit_readout", circuit.output, f"E{slot}", flag)
        for block in blocks:
            for left, right in block["pairs"]:
                bit = take("comparison", circuit.xor, received[left], received[right])
                erased = take("comparison_validity", circuit.either, flags[left], flags[right])
                take("comparison_readout", circuit.output, f"Z{p}_{left}_{right}", bit)
                take("comparison_readout", circuit.output, f"F{p}_{left}_{right}", erased)
    take("fanout_and_discard", circuit.finish)
    net.check()
    return net, {"initial_cells": len(net.nodes), "by_use": dict(cells)}


def read_outputs(net, case, read):
    q = 1 << case["m"]
    raw = [[read(net, f"{port}{slot}") for port in ("C", "Y", "E")]
           for slot in range(q * len(case["periods"]))]
    comparisons = [[left, right, read(net, f"Z{p}_{left}_{right}"), read(net, f"F{p}_{left}_{right}")]
                   for p, blocks in enumerate(case["periods"]) for block in blocks for left, right in block["pairs"]]
    return {"raw": raw, "comparisons": comparisons}


def oracle(case):
    q = 1 << case["m"]
    action = set(case["action"])
    flips, erasures = set(case["flips"]), set(case["erasures"])
    if len(flips) > case["error_cap"] or len(erasures) > case["erasure_cap"]:
        raise ValueError("invalid fixture noise budget")
    raw, comparisons, clamps = [], [], set()
    for p, blocks in enumerate(case["periods"]):
        sampled = set()
        for group, block in enumerate(blocks):
            phases = block["phases"]
            if (len(set(phases)) != len(phases) or len(phases) > case["cap"]
                    or any(context(v, case["contexts"]) != group for v in phases)):
                raise ValueError("invalid period-fibre group")
            endpoints = [v for edge in block["pairs"] for v in edge]
            noisy = case["error_cap"] or case["erasure_cap"]
            if not set(endpoints).issubset(phases) or (noisy and len(set(endpoints)) != len(endpoints)):
                raise ValueError("a comparison is inadmissible or shares a noisy sample")
            sampled.update(phases)
        clamps.update(p * q + v for v in sampled)
        for v in range(q):
            slot = p * q + v
            bit = int(v in action) ^ case["biases"][p][context(v, case["contexts"])] if v in sampled else 0
            raw.append([int(v in sampled), bit ^ int(slot in flips), int(slot in erasures)])
        for block in blocks:
            for left, right in block["pairs"]:
                _, a, e = raw[p * q + left]
                _, b, f = raw[p * q + right]
                comparisons.append([left, right, a ^ b, e | f])
    if not (flips | erasures).issubset(clamps):
        raise ValueError("a corrupted slot was not clamped")
    return {"raw": raw, "comparisons": comparisons}


def replay_observations(row, case):
    if row["case"] != case or row["status"] != "complete":
        raise ValueError("the trace differs from the fixture inventory")
    view, _ = replay(row)
    observations = read_outputs(view, case, read_atom)
    if observations != oracle(case) or observations != row["observations"]:
        raise ValueError("the replay differs from the independent raw observation oracle")
    sizes = row["sizes"]
    if sizes["initial_cells"] != row["resources"]["initial_cells"] or sum(sizes["by_use"].values()) != sizes["initial_cells"]:
        raise ValueError("the experiment cell ledger differs from the initial graph")
    return observations


def inspect_trace(row, case):
    observations = replay_observations(row, case)
    sizes = row["sizes"]
    q = 1 << case["m"]
    fibres = [[v for v in range(q) if context(v, case["contexts"]) == g]
              for g in range(1 << len(case["contexts"]))]
    distance = min(raw_distance(case["periods"], diff) for diff in supports(q, 2 * case["sparsity"]) if diff)
    decoded = compatible_raw_supports(q, case["sparsity"], case["error_cap"], case["periods"], observations["raw"])
    path_decoded = None
    if 2 <= 2 * case["error_cap"] + case["erasure_cap"] + 1 <= distance:
        path_decoded = decode_raw_paths(q, fibres, case["error_cap"], case["periods"], observations["raw"])
        if [path_decoded] != decoded:
            raise ValueError("flow paths and exhaustive raw calibration give different actions")
        normalized = [row.copy() for row in observations["raw"]]
        for p, blocks in enumerate(case["periods"]):
            for block in blocks:
                surviving = [normalized[p * q + v] for v in block["phases"] if not normalized[p * q + v][2]]
                if surviving:
                    anchor = surviving[0][1]
                    for sample in surviving:
                        sample[1] ^= anchor
        if decode_raw_paths(q, fibres, case["error_cap"], case["periods"], normalized) != path_decoded:
            raise ValueError("the block-relative readout lost raw identification")
    if observations["comparisons"]:
        paired = compatible_supports(q, case["sparsity"], case["error_cap"], observations["comparisons"])
        if paired != decoded:
            raise ValueError("the fixture's comparison decoder and raw decoder disagree")
    return {"case": case, "observations": observations, "periods": len(case["periods"]),
            "clamps": sum(row[0] for row in observations["raw"]), "distance": distance, "sizes": sizes,
            "decoded": decoded, "path_decoded": path_decoded}


def exact_partition_budget(size, cap):
    """Independent shortest paths over all partitions reached by co-sampling."""
    subsets = [sum(1 << v for v in subset) for n in range(2, cap + 1) for subset in combinations(range(size), n)]
    levels = [{} for _ in range(size + 1)]
    levels[size][tuple(1 << v for v in range(size))] = (0, 0)
    answer = {}
    for n in range(size, 0, -1):
        for partition, (periods, clamps) in levels[n].items():
            for s in range(1, (size - 1) // 2 + 1):
                if min(block.bit_count() for block in partition) >= 2 * s + 1:
                    previous = answer.get(s, (size, size * cap))
                    answer[s] = (min(periods, previous[0]), min(clamps, previous[1]))
            for subset in subsets:
                merged = 0
                kept = []
                for component in partition:
                    if component & subset:
                        merged |= component
                    else:
                        kept.append(component)
                if len(kept) + 1 == n:
                    continue
                following = tuple(sorted([*kept, merged]))
                target = levels[len(following)]
                before = target.get(following, (size, size * cap))
                target[following] = (min(before[0], periods + 1), min(before[1], clamps + subset.bit_count()))
    return answer


def check_designs():
    noiseless, protected, interval_cuts, raw_cosets = 0, 0, 0, 0
    for size in (4, 8):
        fibre = [list(range(size))]
        for cap in range(2, size + 1):
            for s, exact in exact_partition_budget(size, cap).items():
                periods = fixed_schedule(fibre, s, 1, cap)
                actual = len(periods), sum(len(block["phases"]) for blocks in periods for block in blocks)
                if actual != exact or noiseless_budget(size, s, cap)[:2] != exact:
                    raise ValueError("a noiseless schedule missed independent partition optima")
                if min(raw_distance(periods, diff) for diff in supports(size, 2 * s) if diff) != 1:
                    raise ValueError("a noiseless schedule missed the sparse distance")
                noiseless += 1
            for distance in range(2, 9):
                if cap == 2 and distance % 2:
                    continue
                periods = [[block] for block in interval_blocks(fibre[0], distance, cap)]
                counts = Counter(v for blocks in periods for block in blocks for v in block["phases"])
                if (counts != dict.fromkeys(range(size), distance)
                        or len(periods) != (size * distance + cap - 1) // cap
                        or any(len(block["phases"]) > cap or len(set(block["phases"])) != len(block["phases"])
                               for blocks in periods for block in blocks)):
                    raise ValueError("a cyclic-interval design missed its two resource bounds")
                for difference in supports(size, size - 1):
                    if difference:
                        if raw_distance(periods, difference) < distance:
                            raise ValueError("an interval design missed a nontrivial cut")
                        interval_cuts += 1
            for distance in range(2, 7):
                periods = fixed_schedule(fibre, 1, distance, cap, pairs_only=True)
                comparisons = [pair for blocks in periods for block in blocks for pair in block["pairs"]]
                pair_capacity = cap // 2
                if (len(periods) != (size * distance // 2 + pair_capacity - 1) // pair_capacity
                        or any(len(block["phases"]) != 2 * len(block["pairs"]) or len(block["phases"]) > cap
                               for blocks in periods for block in blocks)
                        or any(sum(v in pair for pair in comparisons) != distance for v in range(size))):
                    raise ValueError("a protected design missed the singleton lower bounds")
                for difference in supports(size, size - 1):
                    if not difference:
                        continue
                    cut = sum((i in difference) != (j in difference) for i, j in comparisons)
                    if not distance <= cut <= raw_distance(periods, difference):
                        raise ValueError("a protected design missed a nontrivial cut")
                    protected += 1

    blocks = [[0, 1, 2], [1, 3], [0, 2, 3]]
    periods = [[{"phases": block}] for block in blocks]
    actions = list(supports(4, 2))
    words = {action: [tuple(int(v in action) ^ b for block, b in zip(blocks, biases, strict=True) for v in block)
                      for biases in product((0, 1), repeat=len(blocks))] for action in actions}
    for a, b in combinations(actions, 2):
        distance = min(sum(x != y for x, y in zip(left, right, strict=True)) for left in words[a] for right in words[b])
        if distance != raw_distance(periods, a ^ b):
            raise ValueError("enumerated calibration words disagree with the raw distance")
        raw_cosets += 1
    return {"noiseless_partition_optima": noiseless, "protected_cut_checks": protected,
            "interval_cut_checks": interval_cuts, "raw_coset_pairs": raw_cosets}


def summarize(rows):
    by_id = {row["case"]["id"]: row for row in rows}
    expected = {"separate-pairs": (6, 24, 3), "packed-pairs": (3, 24, 3),
                "mixed-raw-noise": (4, 32, 4), "noiseless-overlap": (3, 18, 1),
                "odd-cap-erasure": (3, 16, 2), "odd-cap-flip": (4, 24, 3),
                "odd-cap-pairs": (6, 24, 3),
                "even-nondivisor-flip": (4, 48, 3), "odd-nondivisor-mixed": (7, 64, 4)}
    for name, bounds in expected.items():
        row = by_id[name]
        if (row["periods"], row["clamps"], row["distance"]) != bounds or row["decoded"] != [row["case"]["action"]]:
            raise ValueError("a native design missed its claimed resource or identity")
    for tag, distance in (("single-sample", 0), ("below-bound", 2)):
        empty, acted = by_id[f"{tag}-empty"], by_id[f"{tag}-action"]
        if (empty["distance"] != distance or acted["distance"] != distance
                or empty["observations"] != acted["observations"]
                or not all(action in empty["decoded"] for action in ([], [0]))):
            raise ValueError("the native ambiguity witness failed")
    return {"status": "passed", "worlds_replayed": len(rows),
            "block_relative_checks": sum(row["path_decoded"] is not None for row in rows), **check_designs(),
            "native_resources": {name: {key: row[key] for key in ("periods", "clamps", "distance", "sizes")}
                                 for name, row in by_id.items()}, "readings_sha256": digest(rows)}


def generate_trace(case):
    net, sizes = compile_case(case)
    initial = graph_spec(net)
    resources = reduce_net(net)
    trace = resources.pop("trace")
    return {"case": case, "initial": initial, "terminal": graph_spec(net), "status": "complete", "sizes": sizes,
            "resources": resources, "trace": trace, "observations": read_outputs(net, case, atom)}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(prefix=".drift-probe-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for case in jobs():
                row = generate_trace(case)
                rows.append(inspect_trace(row, case))
                stream.write(json_line(row) + "\n")
        result = summarize(rows)
        write_json(directory / "readings.json", rows)
        write_json(directory / "verification.json", result)
        for name in ("worlds.jsonl.gz", "readings.json", "verification.json"):
            (directory / name).replace(output / name)
    return result


def verify_archive(output):
    rows = []
    for row, case in zip(read_jsonl_gzip(output / "worlds.jsonl.gz"), jobs(), strict=True):
        net, sizes = compile_case(case)
        if sizes != row["sizes"] or digest(graph_spec(net)) != digest(row["initial"]):
            raise ValueError("the archived initial graph differs from the prescribed clamp schedule")
        rows.append(inspect_trace(row, case))
    result = summarize(rows)
    if rows != read_json(output / "readings.json") or result != read_json(output / "verification.json"):
        raise ValueError("archived observations differ from replay")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
