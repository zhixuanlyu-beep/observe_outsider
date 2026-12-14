"""Replay adaptive clamps with errors in the raw receipts before parity."""

import argparse
from collections import Counter
from functools import lru_cache
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import Net, graph_spec, reduce_net
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from observer import Circuit, atom
from phase_probe import decode_phases, measure, phase_masks
from run_phase_probe import context
from verify import read_json, read_jsonl_gzip
from verify_scale import read_atom


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("raw-probe-results")


def exact_game(q, errors, calibrations, erasures=0):
    """Small minimax oracle, with phase queries but no clock deadlines."""
    hypotheses = [(action ^ baseline, action) for baseline in calibrations for action in (0, *(1 << i for i in range(q)))]
    lost = errors + 1

    @lru_cache(maxsize=None)
    def wins(counts, remaining, erase_left):
        live = [(count, word, action) for count, (word, action) in zip(counts, hypotheses, strict=True) if count < lost]
        if len({action for _, _, action in live}) <= 1:
            return True
        if not remaining:
            return False
        for phase in range(q):
            if len({word >> phase & 1 for _, word, _ in live}) == 1:
                continue  # Its unanimous branch leaves the state unchanged.
            children = [tuple(min(lost, count + int((word >> phase & 1) != answer))
                              for count, (word, _) in zip(counts, hypotheses, strict=True)) for answer in (0, 1)]
            if all(wins(child, remaining - 1, erase_left) for child in children) and (
                    not erase_left or wins(counts, remaining - 1, erase_left - 1)):
                return True
        return False

    start = (0,) * len(hypotheses)
    for budget in range(q * (2 * errors + erasures + 1) + 1):
        if wins(start, budget, erasures):
            return budget
    raise ValueError("small minimax game exceeded the fixed repetition bound")


def jobs():
    def case(name, cap, corrupt, *, erased=(), fixed=False, actions=(3,)):
        return {"id": name, "schedule": "fifo", "m": 3, "contexts": [1], "baseline": [1, 0],
                "actions": list(actions), "error_cap": cap, "corruption_slots": list(corrupt), "fixed": fixed,
                "erasure_cap": len(erased), "erasure_slots": list(erased)}

    yield case("zero-error", 0, ())
    yield case("one-error/adaptive", 1, (7,))
    yield case("one-error/fixed", 1, (7,), fixed=True)
    yield case("two-errors/adaptive", 2, (7, 15))
    yield case("two-errors/fixed", 2, (7, 15), fixed=True)
    yield case("two-errors/early", 2, (0, 3), actions=())
    yield case("two-errors/unused-budget", 2, (1,))
    yield case("mixed-errors/adaptive", 1, (7,), erased=(15, 23))
    yield case("mixed-errors/fixed", 1, (7,), erased=(15, 23), fixed=True)
    yield case("erasures-only", 0, (), erased=(7, 15))


def compile_case(case):
    """Unroll a live stop decision at each repeated phase opportunity."""
    net = Net()
    circuit = Circuit(net)
    cells = Counter(dict.fromkeys(("calibration_tape", "natural_input_tape", "action_tape", "constants", "sampler_initial",
                                   "sampler_control", "sample_votes", "clamp", "receipt_law", "external_entry",
                                   "raw_error_tape", "raw_error_channel", "raw_erasure_tape", "sample_validity", "parity",
                                   "audit_readout", "public_readout",
                                   "fanout_and_discard"), 0))

    def take(category, operation, *args):
        start = net.next
        out = operation(*args)
        cells[category] += net.next - start
        return out

    q, cap = 1 << case["m"], case["error_cap"]
    erasure_cap = case["erasure_cap"]
    errors = set(case["corruption_slots"])
    erased = set(case["erasure_slots"])
    actions = set(case["actions"])
    zero = take("constants", circuit.constant, 0)
    fixed = take("constants", circuit.constant, 1) if case["fixed"] else None
    baselines = [case["baseline"][context(v, case["contexts"])] for v in range(q)]
    bias = [take("calibration_tape", circuit.constant, b) for b in baselines]
    natural_in = [take("natural_input_tape", circuit.constant, b ^ int(v in actions)) for v, b in enumerate(baselines)]
    action = [take("action_tape", circuit.constant, int(v in actions)) for v in range(q)]
    votes = [[[take("sampler_initial", circuit.constant, 0) for _ in range(cap + 1)] for _ in range(2)] for _ in range(q)]

    def admit(previous, valid):
        first = take("sample_votes", circuit.either, previous[0], valid)
        following = [take("sample_votes", circuit.either, bit, take("sample_votes", circuit.both, valid, before))
                     for bit, before in zip(previous[1:], previous)]
        return [first, *following]

    for slot in range(q * (2 * cap + erasure_cap + 1)):
        phase = slot % q
        zeros, ones = votes[phase]
        if fixed is None:
            done = take("sampler_control", circuit.either, zeros[-1], ones[-1])
            clamp = take("sampler_control", circuit.negate, done)
        else:
            clamp = fixed
        local = take("clamp", circuit.select, clamp, natural_in[phase], zero)
        ordinary = take("receipt_law", circuit.xor, local, bias[phase])
        raw = take("external_entry", circuit.xor, ordinary, action[phase])
        flip = take("raw_error_tape", circuit.constant, int(slot in errors))
        received = take("raw_error_channel", circuit.xor, raw, flip)
        if erasure_cap:
            erasure = take("raw_erasure_tape", circuit.constant, int(slot in erased))
            intact = take("sample_validity", circuit.negate, erasure)
            accepted = take("sample_validity", circuit.both, clamp, intact)
        else:
            erasure, accepted = zero, clamp
        zero_sample = take("sample_votes", circuit.both, accepted, take("sample_votes", circuit.negate, received))
        one_sample = take("sample_votes", circuit.both, accepted, received)
        votes[phase] = [admit(zeros, zero_sample), admit(ones, one_sample)]
        take("audit_readout", circuit.output, f"C{slot}", clamp)
        take("audit_readout", circuit.output, f"Y{slot}", received)
        take("audit_readout", circuit.output, f"E{slot}", erasure)

    for index, mask in enumerate(phase_masks(case["m"], 1)):
        parity, *rest = [pair[1][-1] for phase, pair in enumerate(votes) if mask & (1 << phase)]
        for other in rest:
            parity = take("parity", circuit.xor, parity, other)
        take("public_readout", circuit.output, f"Z{index}", parity)
    take("fanout_and_discard", circuit.finish)
    net.check()
    return net, {"initial_cells": len(net.nodes), "by_use": dict(cells)}


def expected_samples(case):
    """Independent integer counter oracle for clamped and ignored receipts."""
    q, cap = 1 << case["m"], case["error_cap"]
    erasure_cap = case["erasure_cap"]
    votes = [[0, 0] for _ in range(q)]
    actions, error_slots = set(case["actions"]), set(case["corruption_slots"])
    erased_slots = set(case["erasure_slots"])
    audit = []
    actual_errors = actual_erasures = 0
    for slot in range(q * (2 * cap + erasure_cap + 1)):
        phase = slot % q
        clamp = case["fixed"] or max(votes[phase]) <= cap
        unclipped = case["baseline"][context(phase, case["contexts"])] ^ int(phase in actions)
        seen = (unclipped if clamp else 0) ^ int(slot in error_slots)
        erased = slot in erased_slots
        if clamp and erased:
            actual_erasures += 1
        if clamp and not erased:
            votes[phase][seen] += 1
            actual_errors += int(slot in error_slots)
        audit.append([int(clamp), seen, int(erased)])
    if (actual_errors > cap or actual_erasures > erasure_cap
            or any(max(row) <= cap or min(row) > cap for row in votes)):
        raise ValueError("raw-receipt fixture exceeds its corruption allowance or leaves an unknown phase")
    word = sum(int(counts[1] > cap) << i for i, counts in enumerate(votes))
    return audit, measure(phase_masks(case["m"], 1), word), actual_errors, actual_erasures


def inspect_trace(row, case):
    if row["case"] != case or row["status"] != "complete":
        raise ValueError("archived sampler differs from the experiment inventory")
    audit, syndrome, errors, erasures = expected_samples(case)
    view, _ = replay(row)
    observed = [[read_atom(view, f"C{i}"), read_atom(view, f"Y{i}"), read_atom(view, f"E{i}")] for i in range(len(audit))]
    reading = tuple(read_atom(view, f"Z{i}") for i in range(len(syndrome)))
    if observed != audit or reading != syndrome or list(reading) != row["reading"]:
        raise ValueError("native sampler decisions differ from the independent vote counts")
    if decode_phases(case["m"], 1, reading) != tuple(case["actions"]):
        raise ValueError("the corrected syndrome does not identify the action")
    sizes = row["sizes"]
    if sizes["initial_cells"] != row["resources"]["initial_cells"] or sum(sizes["by_use"].values()) != sizes["initial_cells"]:
        raise ValueError("the sampler cell ledger differs from the initial graph")
    slots = [i for i, (clamp, _, _) in enumerate(observed, 1) if clamp]
    return {"case": case, "reading": list(reading), "sizes": sizes, "clamp_samples": len(slots),
            "elapsed_slots": slots[-1], "observed_errors": errors, "observed_erasures": erasures}


def check_games():
    checks = []
    for q, e in product(range(1, 7), range(3)):
        known = exact_game(q, e, (0,))
        if known != q * (e + 1) + e:
            raise ValueError("the exact singleton-query minimax result differs from the proved bound")
        checks.append({"phases": q, "error_cap": e, "erasure_cap": 0, "unknown_constant": False, "queries": known})
    for q, e in product((3, 4), range(2)):
        unknown = exact_game(q, e, (0, (1 << q) - 1))
        if unknown != q * (e + 1) + e:
            raise ValueError("unknown calibration changed the verified minimax query bound")
        checks.append({"phases": q, "error_cap": e, "erasure_cap": 0, "unknown_constant": True, "queries": unknown})
    for q, e, d in product((1, 2, 4), (0, 1), (1, 2)):
        known = exact_game(q, e, (0,), d)
        if known != q * (e + 1) + e + d:
            raise ValueError("mixed-error minimax result differs from the proved bound")
        checks.append({"phases": q, "error_cap": e, "erasure_cap": d, "unknown_constant": False, "queries": known})
    return checks


def summarize(rows):
    by_id = {row["case"]["id"]: row for row in rows}
    for tag, adaptive, fixed in (("one-error", 17, 24), ("two-errors", 26, 40), ("mixed-errors", 19, 40)):
        left, right = by_id[f"{tag}/adaptive"], by_id[f"{tag}/fixed"]
        if (left["clamp_samples"], right["clamp_samples"]) != (adaptive, fixed) or left["elapsed_slots"] != fixed:
            raise ValueError("the worst-case fixtures failed to attain the proved resource bounds")
    return {"status": "passed", "worlds_replayed": len(rows), "games": check_games(),
            "native_resources": {identifier: {key: row[key] for key in ("clamp_samples", "elapsed_slots", "observed_errors",
                                                                         "observed_erasures")}
                                 for identifier, row in by_id.items()}, "readings_sha256": digest(rows)}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(prefix=".raw-probe-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for case in jobs():
                net, sizes = compile_case(case)
                initial = graph_spec(net)
                resources = reduce_net(net)
                tail = resources.pop("trace")
                reading = [atom(net, f"Z{i}") for i in range(1 + case["m"])]
                row = {"case": case, "initial": initial, "terminal": graph_spec(net), "status": "complete", "sizes": sizes,
                       "resources": resources, "trace": tail, "reading": reading}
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
            raise ValueError("the archived graph or cell allocation differs from the prescribed sampler")
        rows.append(inspect_trace(row, case))
    result = summarize(rows)
    if rows != read_json(output / "readings.json") or result != read_json(output / "verification.json"):
        raise ValueError("archived clamp resources differ from replay")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
