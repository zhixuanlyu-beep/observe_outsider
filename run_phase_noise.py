"""Verify robust state exclusion when phase-tap records can also be wrong."""

import argparse
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from phase_noise import joint_distance, memoryless_input_distance, phase_threshold
from run_affine_realization import replay_witness
from run_visible_realization import check_witness, compile_visible, phase_inputs, rank_profile
from verify import read_json, read_jsonl_gzip
from verify_scale import read_atom
from visible_realization import settled_phase_cost, synthesize_visible


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("phase-noise-results")
NATIVE_CASES = ("phase-reference", "suppress-receipt", "replace-tap")


def exhaustive_distance(inputs, receipts, n, *, constant, trust_receipt=False):
    """Enumerate fixed affine matrices and optimize the latent input per frame.

    Dynamic-programming entries are indexed by the candidate's current state.
    Every initial state is allowed. The optional source of constants is fixed.
    """
    taps = len(inputs[0])
    states = range(1 << n)
    controls = range(1 << taps)
    masks = range(1 << (n + taps + int(constant)))
    pairs = [(x, u, x | (u << n) | (int(constant) << (n + taps))) for x, u in product(states, controls)]
    nominal = [sum(bit << index for index, bit in enumerate(row)) for row in inputs]
    infinity = len(inputs) * (taps + 1) + 1
    best = infinity
    for rows in product(masks, repeat=n):
        successors = [sum(((word & a).bit_count() % 2) << index for index, a in enumerate(rows))
                      for _, _, word in pairs]
        for mask in masks:
            output = [(word & mask).bit_count() % 2 for _, _, word in pairs]
            scores = [0] * len(states)
            for wanted_u, wanted_y in zip(nominal, receipts, strict=True):
                after = [infinity] * len(states)
                for (x, u, _), child, y in zip(pairs, successors, output, strict=True):
                    if trust_receipt and y != wanted_y:
                        continue
                    score = scores[x] + (u ^ wanted_u).bit_count() + int(y != wanted_y)
                    after[child] = min(after[child], score)
                scores = after
            best = min(best, min(scores))
            if not best:
                return 0
    return None if best == infinity else best


def check_terminal_thresholds():
    checked = 0
    for period in range(2, 11):
        for mask, constant in product(range(1 << period), (False, True)):
            taps = tuple(i for i in range(period) if mask >> i & 1)
            u, y = phase_inputs(period, period, taps, (period - 1,), constant)
            finite = sum(rank_profile(u, y))
            if finite != phase_threshold(period, taps, constant=constant):
                raise ValueError("a single terminal-pulse period did not reach the settled state threshold")
            checked += 1
    return checked


def check_end_event_thresholds():
    checked = 0
    for period in range(2, 7):
        subsets = [tuple(i for i in range(period) if mask >> i & 1) for mask in range(1 << period)]
        for taps, receipts, constant in product(subsets, subsets[1:], (False, True)):
            if period - 1 not in taps and period - 1 not in receipts:
                continue
            u, y = phase_inputs(period, period, taps, receipts, constant)
            if sum(rank_profile(u, y)) != settled_phase_cost(period, taps, receipts, constant=constant):
                raise ValueError("a final-frame event did not yield the settled state cost")
            checked += 1
    return checked


def check_joint_distances():
    cases = []
    for period in range(2, 6):
        for size in range(min(2, period) + 1):
            for taps in combinations(range(period), size):
                for const, frames in product((False, True), (period - 1, 2 * period + 1)):
                    cases.extend((period, frames, taps, cap, const) for cap in (0, 1))
    cases.extend((period, 2 * period, taps, 2, constant) for period, taps, constant in
                 ((3, (), False), (3, (), True), (4, (0,), False), (4, (0,), True), (5, (1,), True),
                  (5, (3,), True)))

    minimum = {}
    for period, frames, taps, cap, constant in cases:
        u, y = phase_inputs(period, frames, taps, (period - 1,), False)
        actual = exhaustive_distance(u, [row[0] for row in y], cap, constant=constant)
        expected = joint_distance(period, frames, taps, cap, constant=constant)
        if actual != expected:
            raise ValueError("joint distance differs from exhaustive affine circuits and latent inputs")
        old = minimum.get(cap, 0)
        minimum[cap] = old + 1
    return minimum


def check_input_distances():
    checked = 0
    for period in range(2, 8):
        for size in range(min(3, period) + 1):
            for taps in combinations(range(period), size):
                for constant, frames in product((False, True), (period - 1, period, 2 * period + 1)):
                    u, y = phase_inputs(period, frames, taps, (period - 1,), False)
                    actual = exhaustive_distance(u, [row[0] for row in y], 0, constant=constant, trust_receipt=True)
                    if actual != memoryless_input_distance(period, frames, taps, constant=constant):
                        raise ValueError("input-only distance differs from exhaustive memoryless circuits")
                    checked += 1
    return checked


def unaligned_counterexample():
    taps, period, state_bits = (0,), 4, 1
    u, y = phase_inputs(period, period, taps, (period - 1,), False)
    u, y = u[-1:] + u[:-1], y[-1:] + y[:-1]
    actual = exhaustive_distance(u, [row[0] for row in y], state_bits, constant=True)
    aligned = joint_distance(period, period, taps, state_bits, constant=True)
    if (actual, aligned) != (0, 1):
        raise ValueError("the cropped pulse example did not separate from aligned distance")
    return {"period": period, "start_phase": period - 1, "taps": list(taps), "state_cap": state_bits,
            "actual_distance": actual, "aligned_distance": aligned}


def native_histories():
    period, frames, taps = 8, 40, (0,)
    u, pulse = phase_inputs(period, frames, taps, (period - 1,), True)
    y = [row + (0, 0) for row in pulse]
    altered = [(row[0], 1) for row in pulse]
    return ((NATIVE_CASES[0], u, y), (NATIVE_CASES[1], u, [(0, 0, 0)] * frames),
            (NATIVE_CASES[2], altered, y))


def distance(left, right):
    return sum(sum(a != b for a, b in zip(row, other, strict=True))
               for row, other in zip(left, right, strict=True))


def check_trace(row, inputs, receipts):
    view, _ = replay(row)
    for t, (u, y) in enumerate(zip(inputs, receipts, strict=True), 1):
        input_bits = tuple(read_atom(view, f"I{t}.{lane}") for lane in range(len(u)))
        output_bits = tuple(read_atom(view, f"R{t}.{lane}") for lane in range(len(y)))
        public_clock = read_atom(view, f"K{t}")
        if input_bits != u or output_bits != y or public_clock != ((t - 1) % 2):
            raise ValueError("native transcript differs from the prescribed taps or receipts")


def compare_native(records):
    ref, suppressed, replaced = [record["sizes"]["state_bits"] for record in records]
    if (ref, suppressed, replaced) != (6, 0, 0):
        raise ValueError("native witnesses have unexpected state capacities")
    (_, u, y), (_, u1, y1), (_, u2, y2) = native_histories()
    middle = list(y1)
    for t, receipt in enumerate(y):
        if (t + 1) in (8, 16):
            middle[t] = receipt
    result = {"reference_state_bits": ref, "frames": len(u), "receipt_suppression": {"input_errors": distance(u, u1),
              "receipt_errors": distance(y, y1)}, "tap_replacement": {"input_errors": distance(u, u2),
              "receipt_errors": distance(y, y2)}, "common_radius_three_receipt_errors": [distance(y, middle),
                                                                                        distance(y1, middle)]}
    if (result["receipt_suppression"]["receipt_errors"] != joint_distance(8, 40, (0,), 0, constant=True)
            or result["tap_replacement"]["input_errors"] != memoryless_input_distance(8, 40, (0,), constant=True)
            or sorted(result["common_radius_three_receipt_errors"]) != [2, 3]):
        raise ValueError("native witness distances differ from the joint or input-only optimum")
    return result


def summary(proofs):
    return {"status": "passed", "terminal_thresholds_checked": check_terminal_thresholds(),
            "end_event_thresholds_checked": check_end_event_thresholds(),
            "joint_distance_cases_by_state_cap": {str(cap): count for cap, count in check_joint_distances().items()},
            "input_only_distance_cases": check_input_distances(), "unaligned_counterexample": unaligned_counterexample(),
            "native_worlds_replayed": len(proofs),
            "native_comparison": compare_native(proofs), "certificates_sha256": digest(proofs)}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    proofs = []
    with TemporaryDirectory(prefix=".phase-noise-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for name, u, y in native_histories():
                witness = synthesize_visible(u, y)
                realization = check_witness(u, y, witness)
                row = replay_witness(name, y, *compile_visible(u, realization, expose_inputs=True))
                check_trace(row, u, y)
                stream.write(json_line(row) + "\n")
                proofs.append({"id": name, "inputs": u, "receipts": y, "witness": witness, "sizes": row["sizes"]})
        result = summary(proofs)
        write_json(directory / "certificates.json", proofs)
        write_json(directory / "verification.json", result)
        for name in ("worlds.jsonl.gz", "certificates.json", "verification.json"):
            (directory / name).replace(output / name)
    return result


def verify_archive(output):
    proofs = read_json(output / "certificates.json")
    for (name, u, y), proof, row in zip(native_histories(), proofs, read_jsonl_gzip(output / "worlds.jsonl.gz"),
                                       strict=True):
        sizes = row["sizes"]
        if (proof["id"] != name or list(map(tuple, proof["inputs"])) != u or list(map(tuple, proof["receipts"])) != y
                or row["case"] != {"id": name, "phase": 0, "schedule": "fifo"} or sizes != proof["sizes"]
                or sizes["state_bits"] != proof["witness"]["state_bits"]
                or sizes["world_cells_by_use"]["visible_input"] != 3 * len(u) * len(u[0])
                or sum(sizes["world_cells_by_use"].values()) != row["resources"]["initial_cells"]
                or sizes["world_initial_cells"] != row["resources"]["initial_cells"]):
            raise ValueError("archived witness or cell ledger differs from the phase-noise experiment")
        check_witness(u, y, proof["witness"])
        check_trace(row, u, y)
    result = summary(proofs)
    if result != read_json(output / "verification.json"):
        raise ValueError("audit summary differs from the replayed archive")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true", help="verify an existing archive")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
