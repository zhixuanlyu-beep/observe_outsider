"""Audit and reproduce the cost of a partially visible clock."""

import argparse
from itertools import product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import graph_spec
from observe_outsider import digest, json_line, write_json
from run_affine_realization import check_trace, replay_witness
from scale_separation_world import PassiveCircuit
from verify import read_json, read_jsonl_gzip
from visible_realization import phase_profile, realize_visible, replay_visible, settled_phase_cost, synthesize_visible


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("visible-realization-results")


def _rank(columns):
    basis = {}
    for word in columns:
        while word:
            first = word & -word
            if first not in basis:
                basis[first] = word
                break
            word ^= basis[first]
    return len(basis)


def rank_profile(inputs, receipts):
    """Recompute rank increments by columns, without the synthesis eliminator."""
    m, p = len(inputs[0]), len(receipts[0])
    frames = len(receipts)
    u = [sum(bit << i for i, bit in enumerate(row)) for row in inputs]
    y = [sum(bit << i for i, bit in enumerate(row)) for row in receipts]
    gains = []
    for k in range(frames + 1):
        columns = [sum(u[t + j] << (m * j) for j in range(k + 1)) |
                   sum(y[t + j] << (m * (k + 1) + p * j) for j in range(k)) for t in range(frames - k)]
        full = [col | y[t + k] << (m * (k + 1) + p * k) for t, col in enumerate(columns)]
        gains.append(_rank(full) - _rank(columns))
        if not gains[-1]:
            return gains


def check_witness(inputs, receipts, witness):
    gains = rank_profile(inputs, receipts)
    m, p = len(inputs[0]), len(receipts[0])
    width = m + p
    records = witness["relations"]
    if (witness["rank_increments"] != gains or len(records) != p
            or witness["state_bits"] != sum(gains) or sum(row["depth"] for row in records) != sum(gains)):
        raise ValueError("minimum state claim differs from the audited rank profile")
    observations = [sum(bit << i for i, bit in enumerate((*u, *y))) for u, y in zip(inputs, receipts, strict=True)]
    for row in records:
        k, mask = row["depth"], row["mask"]
        if not 0 <= k <= len(receipts) or not 0 < mask < (1 << ((k + 1) * width)):
            raise ValueError("a realization relation has invalid depth or coefficients")
        for t in range(len(receipts) - k):
            window = sum(observations[t + j] << (j * width) for j in range(k + 1))
            if (window & mask).bit_count() % 2:
                raise ValueError("a realization relation fails on an observed window")
    circuit = realize_visible(inputs, receipts, witness)
    if list(replay_visible(inputs, circuit)) != list(map(tuple, receipts)):
        raise ValueError("the synthesized circuit fails to reproduce the receipts")
    return circuit


def exhaustive_realizations():
    """Compare against direct matrix enumeration up to two state bits."""
    frames = 4
    checked = 0
    for word, constant in product(range(1 << frames), (False, True)):
        inputs = [(word >> i & 1,) + ((1,) if constant else ()) for i in range(frames)]
        input_masks = [sum(row[i] << t for t, row in enumerate(inputs)) for i in range(len(inputs[0]))]
        minimum = {}
        for n in range(3):
            states = range(1 << n)
            paths = set()
            for coefficients in product(states, repeat=len(input_masks)):
                step = [0] * frames
                for lane, coefficient in enumerate(coefficients):
                    for t, row in enumerate(inputs):
                        if row[lane]:
                            step[t] ^= coefficient
                for matrix in product(states, repeat=n):
                    move = [sum(((x & row).bit_count() % 2) << i for i, row in enumerate(matrix)) for x in states]
                    for start in states:
                        path = [start]
                        for bias in step[:-1]:
                            path.append(move[path[-1]] ^ bias)
                        paths.add(tuple(path))
            for path in paths:
                output_span = {0}
                generators = input_masks + [sum(((x >> i) & 1) << t for t, x in enumerate(path)) for i in range(n)]
                for vector in generators:
                    output_span |= {word ^ vector for word in output_span}
                for pair in product(output_span, repeat=2):
                    minimum.setdefault(pair, n)
        for a, b in product(range(1 << frames), repeat=2):
            receipts = [(a >> t & 1, b >> t & 1) for t in range(frames)]
            result = synthesize_visible(inputs, receipts)
            check_witness(inputs, receipts, result)
            if min(3, result["state_bits"]) != minimum.get((a, b), 3):
                raise ValueError("minimum disagrees with direct enumeration of small state matrices")
            checked += 1
    return checked


def phase_inputs(period, frames, visible, hidden, constant):
    u = [tuple(int(t % period == phase) for phase in visible) + ((1,) if constant else ()) for t in range(frames)]
    y = [tuple(int(t % period == phase) for phase in hidden) for t in range(frames)]
    return u, y


def phase_checks():
    exhaustive = optimal = 0
    for q in range(1, 7):
        subsets = [tuple(i for i in range(q) if mask >> i & 1) for mask in range(1 << q)]
        for visible, hidden, constant in product(subsets, subsets[1:], (False, True)):
            gains = phase_profile(q, 2 * q - 1, visible, hidden, constant=constant)
            u, y = phase_inputs(q, 2 * q - 1, visible, hidden, constant)
            if gains != rank_profile(u, y) or sum(gains) != settled_phase_cost(q, visible, hidden, constant=constant):
                raise ValueError("phase formula disagrees with finite rank elimination")
            exhaustive += 1
        for target, constant in product(subsets[1:], (False, True)):
            gaps = dict(zip(target, (a - b for a, b in zip(target, [target[-1] - q, *target[:-1]], strict=True)),
                            strict=True))
            for budget in range(len(target) + 1):
                selected = sorted(target, key=gaps.get, reverse=True)[:budget]
                actual = settled_phase_cost(q, selected, target, constant=constant)
                best = min(settled_phase_cost(q, s, target, constant=constant) for s in subsets
                           if len(s) == budget and set(s).issubset(target))
                if actual != best:
                    raise ValueError("largest-gap tap selection was not optimal")
                optimal += 1

    rng = Random(17)
    finite = 0
    for q in range(2, 17):
        for frames in sorted({1, q - 1, q, q + 1, 2 * q - 2, 2 * q - 1, 3 * q}):
            for _ in range(8):
                visible = rng.sample(range(q), rng.randrange(q + 1))
                hidden = rng.sample(range(q), rng.randrange(1, q + 1))
                constant = bool(rng.randrange(2))
                u, y = phase_inputs(q, frames, visible, hidden, constant)
                witness = synthesize_visible(u, y)
                check_witness(u, y, witness)
                if witness["rank_increments"] != phase_profile(q, frames, visible, hidden, constant=constant):
                    raise ValueError("truncated phase formula differs from the synthesized witness")
                finite += 1
    return {"exhaustive_phase_pairs": exhaustive, "tap_budgets_checked": optimal, "finite_phase_histories": finite}


def compile_visible(inputs, realization, *, expose_inputs=False):
    """Lower three receipts to the frozen IC compiler, charging each visible frame bit."""
    graph = PassiveCircuit(clock_phase=0)
    graph.ledger["visible_input"] = 0
    circuit = graph.circuit
    state = [graph.allocate("initial_state", circuit.constant, bit) for bit in realization["initial"]]
    zero = graph.allocate("receipt_logic", circuit.constant, 0)

    def form(vector, mask):
        terms = [value for i, value in enumerate(vector) if mask & (1 << i)]
        if not terms:
            return zero
        result, *rest = terms
        for value in rest:
            result = graph.allocate("merge_logic", circuit.xor, result, value)
        return result

    for t, row in enumerate(inputs, 1):
        vector = [graph.allocate("visible_input", circuit.constant, bit) for bit in row] + state
        if expose_inputs:
            for lane, signal in enumerate(vector[:len(row)]):
                graph.allocate("readout", circuit.output, f"I{t}.{lane}", signal)
        graph.output(t, tuple(form(vector, mask) for mask in realization["outputs"]))
        if t < len(inputs):
            state = [graph.identity("updates", form(vector, mask)) for mask in realization["updates"]]
            graph.tick()
    return graph.finish(len(state))


NATIVE_CASES = (("near-tap", (2,), (3,)), ("far-tap", (4,), (3,)),
                ("largest-gap-tap", (13,), (1, 5, 13)), ("shorter-gap-tap", (1,), (1, 5, 13)))


def native_history(visible, receipts):
    u, y = phase_inputs(16, 31, visible, receipts, True)
    return u, [row + (0,) * (3 - len(row)) for row in y]


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    exhaustive = exhaustive_realizations()
    phase = phase_checks()
    proofs = []
    with TemporaryDirectory(prefix=".visible-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for name, visible, receipts in NATIVE_CASES:
                u, y = native_history(visible, receipts)
                witness = synthesize_visible(u, y)
                realization = check_witness(u, y, witness)
                row = replay_witness(name, y, *compile_visible(u, realization))
                stream.write(json_line(row) + "\n")
                proofs.append({"id": name, "period": 16, "frames": 31, "visible_phases": visible,
                               "receipt_phases": receipts, "witness": witness, "sizes": row["sizes"]})
        summary = {"status": "passed", "certificates_checked": len(proofs), "native_worlds_replayed": len(proofs),
                   "exhaustive_input_output_histories": exhaustive, **phase, "certificates_sha256": digest(proofs)}
        write_json(directory / "certificates.json", proofs)
        write_json(directory / "verification.json", summary)
        for name in ("worlds.jsonl.gz", "certificates.json", "verification.json"):
            (directory / name).replace(output / name)
    return summary


def verify_archive(output):
    proofs = read_json(output / "certificates.json")
    for (name, visible, receipts), proof, row in zip(NATIVE_CASES, proofs, read_jsonl_gzip(output / "worlds.jsonl.gz"),
                                                    strict=True):
        u, y = native_history(visible, receipts)
        realization = check_witness(u, y, proof["witness"])
        net, expected_sizes = compile_visible(u, realization)
        sizes = row["sizes"]
        if (proof != {"id": name, "period": 16, "frames": 31, "visible_phases": list(visible),
                      "receipt_phases": list(receipts), "witness": proof["witness"], "sizes": sizes}
                or row["case"] != {"id": name, "phase": 0, "schedule": "fifo"}
                or expected_sizes != sizes or digest(row["initial"]) != digest(graph_spec(net))
                or sizes["state_bits"] != settled_phase_cost(16, visible, receipts, constant=True)
                or sizes["world_cells_by_use"]["visible_input"] != 3 * len(u[0]) * len(u)
                or sizes["world_initial_cells"] != sum(sizes["world_cells_by_use"].values())
                or row["resources"]["initial_cells"] != sizes["world_initial_cells"]):
            raise ValueError("native case or ledger differs from the certified phase comparison")
        check_trace(row, y)
    summary = {"status": "passed", "certificates_checked": len(proofs), "native_worlds_replayed": len(proofs),
               "exhaustive_input_output_histories": exhaustive_realizations(), **phase_checks(),
               "certificates_sha256": digest(proofs)}
    if summary != read_json(output / "verification.json"):
        raise ValueError("verification summary differs from the audited result")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true", help="verify an existing archive")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
