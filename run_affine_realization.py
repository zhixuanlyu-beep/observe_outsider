"""Reproduce exact-state, noise-distance, and native affine witness experiments."""

import argparse
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from affine_realization import simulate, synthesize, synthesize_cyclic
from archive import write_part
from ic_kernel import graph_spec, reduce_net
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from scale_separation_world import PassiveCircuit
from verify import read_json, read_jsonl_gzip
from verify_scale import read_atom


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("affine-realization-results")


def verify_certificate(receipts, record):
    """Check the upper realization and the lower contradiction without synthesis."""
    n = record["state_bits"]
    width = len(receipts[0])
    difference = [[a ^ b for a, b in zip(receipts[t], receipts[t + 2], strict=True)]
                  for t in range(len(receipts) - 2)]
    if not 0 <= n <= len(difference):
        raise ValueError("invalid recurrence order")

    mask = record["recurrence"]
    if (not 0 <= mask < 1 << n or len(record["output_masks"]) != width
            or any(not 0 <= output < 1 << n for output in record["output_masks"])):
        raise ValueError("invalid companion realization")
    if any(len(record[name]) != width or any(bit not in (0, 1) for bit in record[name])
           for name in ("constant_output", "clock_output")):
        raise ValueError("invalid output bias")
    if list(simulate(record, len(receipts))) != list(map(tuple, receipts)):
        raise ValueError("companion realization fails to replay the receipts")
    verify_obstruction(difference, width, n, record["lower_obstruction"])


def verify_obstruction(difference, width, n, support):
    if not n:
        if support is not None:
            raise ValueError("zero states need no lower-bound obstruction")
        return
    order = n - 1
    if (not support or len(support) != len(set(support))
            or any(not 0 <= row < (len(difference) - order) * width for row in support)):
        raise ValueError("invalid indices in the lower-bound obstruction")
    sums = [0] * (order + 1)
    for row in support:
        t, lane = divmod(row, width)
        for i in range(order + 1):
            sums[i] ^= difference[t + i][lane]
    if any(sums[:-1]) or sums[-1] != 1:
        raise ValueError("certificate does not XOR to 0 = 1")


def cyclic_clock_checks():
    """Check the generic clock lift using explicit polynomial matrices and rows."""
    checked = 0
    for polynomial in range(2, 32):
        d = polynomial.bit_length() - 1
        coefficients = [(polynomial >> i) & 1 for i in range(d + 1)]
        for frames in sorted({1, d, d + 1, 2 * d + 3, 3 * d + 7}):
            receipts = [((t // 3) & 1, int((t * t + t + polynomial) % 5 < 2)) for t in range(frames)]
            witness = synthesize_cyclic(receipts, polynomial)
            n = witness["state_bits"]
            feedback = [(witness["recurrence"] >> i) & 1 for i in range(n)]
            u = [1] + [0] * (d - 1)
            state = [0] * n
            for receipt in receipts:
                observed = tuple(sum(value for i, value in enumerate(state) if c >> i & 1) % 2
                                 ^ (sum(value for i, value in enumerate(u) if b >> i & 1) % 2)
                                 for c, b in zip(witness["output_masks"], witness["feedthrough_masks"], strict=True))
                if observed != receipt:
                    raise ValueError("cyclic clock realization differs from its prescribed history")
                if n:
                    shifted = [u[-1], *state[:-1]]
                    state = [bit ^ (state[-1] & a) for bit, a in zip(shifted, feedback, strict=True)]
                u = [bit ^ (u[-1] & a) for bit, a in zip([0, *u[:-1]], coefficients[:-1], strict=True)]
            diff = [[sum(coefficients[j] * receipts[t + j][lane] for j in range(d + 1)) % 2
                     for lane in range(2)] for t in range(frames - d)]
            verify_obstruction(diff, 2, n, witness["lower_obstruction"])
            checked += 1
    return checked


def pulse_receipts(q, frames):
    return [(int(frame % q == 0), 0, 0) for frame in range(1, frames + 1)]


def native_witness(record, frames, phase=0):
    """Lower the affine realization through the frozen state selectors."""
    if len(record["output_masks"]) != 3:
        raise ValueError("the native passive circuit has three receipt ports")
    graph = PassiveCircuit(clock_phase=phase)
    circuit = graph.circuit
    n = record["state_bits"]
    state = [graph.allocate("initial_state", circuit.constant, 0) for _ in range(n)]

    def source(mask, clock, bias):
        terms = [signal for index, signal in enumerate(state) if mask & (1 << index)]
        if clock is not None:
            terms.append(clock)
        if not terms:
            return graph.allocate("merge_logic", circuit.constant, bias)
        first, *rest = terms
        for right in rest:
            first = graph.allocate("merge_logic", circuit.xor, first, right)
        if bias:
            first = graph.allocate("merge_logic", circuit.negate, first)
        return first

    for frame in range(1, frames + 1):
        clock = graph.allocate("merge_logic", circuit.negate, graph.clock) if phase else graph.clock
        outputs = [source(mask, clock if slope else None, offset) for mask, offset, slope in
                   zip(record["output_masks"], record["constant_output"], record["clock_output"], strict=True)]
        graph.output(frame, outputs)
        if frame < frames:
            if n:
                top = 1 << (n - 1)
                feedback = record["recurrence"]
                next_state = [source((top if feedback & 1 else 0), clock, 0)]
                for bit in range(1, n):
                    mask = (1 << (bit - 1)) | (top if feedback & (1 << bit) else 0)
                    next_state.append(source(mask, None, 0))
                state = [graph.identity("updates", signal) for signal in next_state]
            graph.tick()
    return graph.finish(n)


def clock_divided_counter(m, frames):
    """Let the public clock provide the low bit of an ordinary local counter."""
    graph = PassiveCircuit(clock_phase=0)
    circuit = graph.circuit
    state = [graph.allocate("initial_state", circuit.constant, 0) for _ in range(m - 1)]
    zero = graph.allocate("receipt_logic", circuit.constant, 0)
    for frame in range(1, frames + 1):
        carry = graph.clock
        next_state = []
        for signal in state:
            if frame < frames:
                next_state.append(graph.allocate("updates", circuit.xor, signal, carry))
            carry = graph.allocate("merge_logic", circuit.both, carry, signal)
        graph.output(frame, (carry, zero, zero))
        if frame < frames:
            state = next_state
            graph.tick()
    return graph.finish(m - 1)


def replay_witness(case, receipts, net, sizes):
    initial = graph_spec(net)
    resources = reduce_net(net)
    trace = resources.pop("trace")
    row = {"case": {"id": case, "schedule": "fifo", "phase": 0}, "sizes": sizes, "initial": initial,
           "terminal": graph_spec(net), "status": "complete", "resources": resources, "trace": trace}
    check_trace(row, receipts)
    return row


def check_trace(row, receipts):
    view, _ = replay(row)
    for i, expected in enumerate(receipts, 1):
        clock = read_atom(view, f"K{i}")
        observed = tuple(read_atom(view, f"R{i}.{lane}") for lane in range(len(expected)))
        if clock != (row["case"]["phase"] ^ ((i - 1) & 1)) or observed != tuple(expected):
            raise ValueError("native witness replay differs from the certified history")


def small_affine_trajectories(n, frames):
    """Enumerate a scalar affine output as a packed word, bit 0 first."""
    states = range(1 << n)
    clock_mask = sum(1 << t for t in range(1, frames, 2))
    all_ones = (1 << frames) - 1
    for matrix in product(states, repeat=n):
        update = [sum(((mask & x).bit_count() % 2) << i for i, mask in enumerate(matrix)) for x in states]
        for forcing, offset, start in product(states, repeat=3):
            trajectory = [start]
            for t in range(frames - 1):
                trajectory.append(update[trajectory[-1]] ^ (forcing if t % 2 else 0) ^ offset)
            for output in states:
                signal = sum(((output & x).bit_count() % 2) << t for t, x in enumerate(trajectory))
                yield signal, signal ^ clock_mask, signal ^ all_ones, signal ^ clock_mask ^ all_ones


def exhaustive_checks():
    frames = 8
    minima = {}
    noise = []
    for n in range(3):
        words = set()
        for group in small_affine_trajectories(n, frames):
            words.update(group)
        for word in words:
            minima.setdefault(word, n)
        if n < 2:
            for length in range(1, 17):
                target = sum(1 << (pulse - 1) for pulse in range(4, length + 1, 4))
                closest = min((word ^ target).bit_count() for group in small_affine_trajectories(n, length)
                              for word in group)
                if closest != length // 4:
                    raise ValueError("exhaustive pulse distance differs from block bound")
                noise.append({"state_bits": n, "frames": length, "distance": closest})

    for word in range(1 << frames):
        receipts = [(word >> i & 1,) for i in range(frames)]
        record = synthesize(receipts)
        verify_certificate(receipts, record)
        exact = record["state_bits"]
        if (word in minima and exact != minima[word]) or (word not in minima and exact <= 2):
            raise ValueError("finite recurrence order differs from the enumerated affine trajectory")
    return {"scalar_words_checked": 1 << frames, "frames_per_word": frames,
            "realizable_with_at_most_two_states": len(minima), "noise_distances": noise}


def parity_profile():
    profiles = []
    for q in range(3, 17):
        orders = []
        for frames in range(1, 3 * q + 1):
            receipts = pulse_receipts(q, frames)
            record = synthesize(receipts)
            verify_certificate(receipts, record)
            expected = (q - 2) + int(bool(q % 2 and frames >= 2 * q - 1)) if frames >= q else 0
            if record["state_bits"] != expected:
                raise ValueError("pulse profile disagrees with the even/odd threshold")
            orders.append(record["state_bits"])
        profiles.append({"period": q, "orders_from_frame_one": orders})
    return profiles


def joint_counterexample():
    rows = [(0, 0), (0, 0)]
    for t in range(5):
        old = rows[t]
        rows.append((old[0] ^ 1, old[1] ^ int(t == 0)))
    record = synthesize(rows)
    verify_certificate(rows, record)
    scalar = [synthesize([(row[lane],) for row in rows])["state_bits"] for lane in range(2)]
    if scalar != [1, 1] or record["state_bits"] != 2:
        raise ValueError("joint recurrence did not separate from scalar recurrences")
    return {"receipts": rows, "scalar_orders": scalar, "joint_certificate": record}


def projected_clock_counterexample():
    visible, target = [0, 0, 1] * 3, [1, 0, 0] * 3
    memoryless = [list(table[bit] for bit in visible) for table in product((0, 1), repeat=2)]
    full = synthesize_cyclic([(bit,) for bit in target], 0b1001)
    if full["state_bits"] or target in memoryless or target != [1, *visible[:-1]]:
        raise ValueError("the hidden clock coordinate did not account for the projected access gap")
    return {"visible": visible, "receipts": target, "full_clock_state_bits": 0, "projected_clock_state_bits": 1}


def audit_experiments():
    for sequence in product(range(4), repeat=6):
        receipts = [(code & 1, code >> 1) for code in sequence]
        verify_certificate(receipts, synthesize(receipts))
    return {"two_channel_words_checked": 4 ** 6, "exhaustive": exhaustive_checks(),
            "cyclic_clock_histories_checked": cyclic_clock_checks(),
            "period_profiles": parity_profile(), "joint_counterexample": joint_counterexample(),
            "projected_clock_counterexample": projected_clock_counterexample()}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    audits = audit_experiments()
    examples = []
    with TemporaryDirectory(prefix=".affine-realization-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for m in range(2, 7):
                q = 1 << m
                for frames in (q - 1, q, 2 * q):
                    receipts = pulse_receipts(q, frames)
                    record = synthesize(receipts)
                    verify_certificate(receipts, record)
                    if record["state_bits"] != (q - 2 if frames >= q else 0):
                        raise ValueError("pulse realization does not attain the known lower bound")
                    example = {"m": m, "frames": frames, "receipts": receipts, "certificate": record}
                    if frames == 2 * q:
                        ledgers = {}
                        for kind, build in (("affine", lambda: native_witness(record, frames)),
                                            ("boolean", lambda: clock_divided_counter(m, frames))):
                            row = replay_witness(f"m{m}/t{frames}/{kind}", receipts, *build())
                            ledgers[kind] = row["sizes"]
                            stream.write(json_line(row) + "\n")
                        example["native_ledgers"] = ledgers
                    examples.append(example)
        write_json(directory / "certificates.json", examples)
        summary = {"status": "passed", "native_worlds_replayed": sum(len(e.get("native_ledgers", {})) for e in examples),
                   "certificates_checked": len(examples), **audits, "certificates_sha256": digest(examples)}
        write_json(directory / "verification.json", summary)
        for name in ("worlds.jsonl.gz", "certificates.json", "verification.json"):
            (directory / name).replace(output / name)
    return summary


def verify_archive(output):
    examples = read_json(output / "certificates.json")
    summary = read_json(output / "verification.json")
    expected = [(m, frames) for m in range(2, 7) for frames in ((1 << m) - 1, 1 << m, 2 << m)]
    if digest(examples) != summary["certificates_sha256"] or [(e["m"], e["frames"]) for e in examples] != expected:
        raise ValueError("unexpected certificate inventory")
    native = []
    for example in examples:
        m, frames = example["m"], example["frames"]
        receipts = pulse_receipts(1 << m, frames)
        if list(map(tuple, example["receipts"])) != receipts:
            raise ValueError("certificate uses a different pulse history")
        verify_certificate(receipts, example["certificate"])
        if frames == 2 << m:
            native.extend((example, receipts, kind) for kind in ("affine", "boolean"))

    for row, (example, receipts, kind) in zip(read_jsonl_gzip(output / "worlds.jsonl.gz"), native, strict=True):
        m, frames = example["m"], example["frames"]
        cells = row["resources"]["initial_cells"]
        bits = example["certificate"]["state_bits"] if kind == "affine" else m - 1
        if (row["case"] != {"id": f"m{m}/t{frames}/{kind}", "phase": 0, "schedule": "fifo"}
                or row["sizes"] != example["native_ledgers"][kind] or row["sizes"]["state_bits"] != bits
                or sum(row["sizes"]["world_cells_by_use"].values()) != cells
                or row["sizes"]["world_initial_cells"] != cells):
            raise ValueError("native accounting differs from its certificate")
        check_trace(row, receipts)
    replayed = {"status": "passed", "certificates_checked": len(examples), "native_worlds_replayed": len(native)}
    if json_line(summary) != json_line({**replayed, **audit_experiments(), "certificates_sha256": digest(examples)}):
        raise ValueError("saved verification record differs from the replayed audits")
    return replayed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true", help="check the archived certificates and replay the nets")
    args = parser.parse_args()
    if args.verify:
        print(json_line(verify_archive(args.output)))
    else:
        result = run(args.output)
        print(json_line({key: result[key] for key in ("status", "certificates_checked", "native_worlds_replayed",
                                                      "two_channel_words_checked", "certificates_sha256")}))


if __name__ == "__main__":
    main()
