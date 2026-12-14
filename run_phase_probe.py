"""Construct and independently replay active sparse phase probes in IC."""

import argparse
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import Net, graph_spec, reduce_net
from literal_replay import replay
from observe_outsider import digest, json_line, write_json
from observer import Circuit, atom
from phase_probe import decode_phases, measure, phase_masks
from verify import read_json, read_jsonl_gzip
from verify_scale import read_atom


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("phase-probe-results")


def context(phase, rows):
    return sum(((phase & row).bit_count() % 2) << i for i, row in enumerate(rows))


def calibration_at(case, phase):
    if case["monomials"] is not None:
        return sum((phase & term) == term for term in case["monomials"]) % 2
    return case["baseline"][context(phase, case["contexts"])]


def protocol_masks(case):
    if case["readout"] == "raw":
        return tuple(1 << phase for phase in range(1 << case["m"]))
    rows = phase_masks(case["m"], case["sparsity"])
    return tuple(mask for mask in rows for _ in range(case["repetition"]))


def compile_probe(case):
    net = Net()
    circuit = Circuit(net)
    ledger = Counter(dict.fromkeys(("calibration_tape", "controller_tape", "controller_initial", "controller_logic",
                                    "natural_input_tape", "clamp_command",
                                    "input_cut", "receipt_law", "external_entry", "endogenous_entry",
                                    "parity", "readout", "fanout_and_discard"), 0))

    def allocate(category, operation, *args):
        start = net.next
        value = operation(*args)
        ledger[category] += net.next - start
        return value

    actions, clamped = set(case["actions"]), set(case["clamped"])
    q = 1 << case["m"]
    counter = case["source"] == "counter"
    if counter and (actions != {q - 1} or case["mechanism"] == "ordinary"):
        raise ValueError("the binary counter fixture pulses at the final phase")
    state = [allocate("controller_initial", circuit.constant, 0) for _ in range(case["m"])] if counter else []
    zero = allocate("input_cut", circuit.constant, 0)
    receipts = []
    for phase in range(q):
        calibration = calibration_at(case, phase)
        bias = allocate("calibration_tape", circuit.constant, calibration)
        active = int(phase in actions)
        natural = allocate("natural_input_tape", circuit.constant, calibration ^ active)
        clamp = allocate("clamp_command", circuit.constant, int(phase in clamped))
        cut = allocate("input_cut", circuit.select, clamp, natural, zero)
        ordinary = allocate("receipt_law", circuit.xor, cut, bias)
        if case["mechanism"] == "ordinary":
            receipts.append(ordinary)
        else:
            if counter:
                carry = state[0]
                advance = phase + 1 < q
                follow = [allocate("controller_logic", circuit.negate, state[0])] if advance else []
                for signal in state[1:]:
                    if advance:
                        follow.append(allocate("controller_logic", circuit.xor, signal, carry))
                    carry = allocate("controller_logic", circuit.both, carry, signal)
                action = carry
                state = follow
            else:
                action = allocate("controller_tape", circuit.constant, active)
            entry = "external_entry" if case["mechanism"] == "external" else "endogenous_entry"
            receipts.append(allocate(entry, circuit.xor, ordinary, action))

    parities = {}
    for i, mask in enumerate(protocol_masks(case)):
        if mask not in parities:
            value, *rest = [receipt for phase, receipt in enumerate(receipts) if mask & (1 << phase)]
            for other in rest:
                value = allocate("parity", circuit.xor, value, other)
            parities[mask] = value
        allocate("readout", circuit.output, f"Z{i}", parities[mask])
    allocate("fanout_and_discard", circuit.finish)
    net.check()
    return net, {"initial_cells": len(net.nodes), "by_use": dict(ledger)}


def jobs():
    def case(identifier, m, contexts, baseline, actions, clamped, *, readout="raw", sparsity=1,
             repetition=1, mechanism="external", monomials=None, source="tape"):
        return {"id": identifier, "schedule": "fifo", "m": m, "contexts": list(contexts),
                "baseline": list(baseline), "actions": list(actions), "clamped": list(clamped), "readout": readout,
                "sparsity": sparsity, "repetition": repetition, "mechanism": mechanism, "monomials": monomials,
                "source": source}

    for label, clamped in (("passive", []), ("miss-phase", [i for i in range(8) if i != 3])):
        yield case(f"{label}/absent", 3, (1,), (1, 0), (), clamped, mechanism="ordinary")
        yield case(f"{label}/action", 3, (1,), (1, 0), (3,), clamped)
    for index, baseline in enumerate(product((0, 1), repeat=2)):
        for phase in range(-1, 8):
            actions = () if phase < 0 else (phase,)
            yield case(f"single/{index}/{phase}", 3, (1,), baseline, actions, range(8), readout="parity",
                       mechanism="external" if actions else "ordinary")
    double_actions = ((), (0,), (15,), (0, 15), (4, 13), (1, 9))
    for index, baseline in enumerate(((0, 1), (1, 0))):
        for i, actions in enumerate(double_actions):
            yield case(f"double/{index}/{i}", 4, (1,), baseline, actions, range(16), readout="parity", sparsity=2)
    yield case("small-fibre/left", 3, (1, 2), (0, 0, 0, 0), (0,), range(8))
    yield case("small-fibre/right", 3, (1, 2), (1, 0, 0, 0), (4,), range(8))
    yield case("endogenous-mimic", 4, (1,), (0, 1), (1, 9), range(16), readout="parity", sparsity=2,
               mechanism="endogenous")
    yield case("protected", 3, (1,), (0, 1), (3,), range(8), readout="parity", repetition=3)
    yield case("quadratic/absent", 4, (), (), (), range(16), readout="parity", mechanism="ordinary", monomials=[3, 12])
    yield case("quadratic/action", 4, (), (), (11,), range(16), readout="parity", monomials=[3, 12])
    yield case("quadratic-limit/left", 4, (), (), (3, 7), range(16), monomials=[])
    yield case("quadratic-limit/right", 4, (), (), (11, 15), range(16), monomials=[3])
    for source in ("counter", "tape"):
        yield case(f"controller/{source}", 4, (1,), (1, 0), (15,), range(16), readout="parity", source=source)


def expected_receipts(case):
    """In the cancellation fixture, only a clamped frame can be nonzero."""
    return sum((calibration_at(case, i) ^ int(i in case["actions"])) << i for i in case["clamped"])


def verify_trace(row, case):
    if row["case"] != case or row["status"] != "complete":
        raise ValueError("archived native probe differs from the experiment inventory")
    masks = protocol_masks(case)
    expected = measure(masks, expected_receipts(case))
    view, _ = replay(row)
    outputs = tuple(read_atom(view, f"Z{i}") for i in range(len(masks)))
    if outputs != tuple(row["reading"]) or outputs != expected:
        raise ValueError("native parity readout differs from the clamp model")
    sizes = row["sizes"]
    if sizes["initial_cells"] != row["resources"]["initial_cells"] or sum(sizes["by_use"].values()) != sizes["initial_cells"]:
        raise ValueError("the native cell ledger differs from the initial graph")
    if case["source"] == "counter" and (sizes["by_use"]["controller_initial"] != 3 * case["m"]
                                       or sizes["by_use"]["controller_tape"]):
        raise ValueError("counter fixture unexpectedly used a preloaded action tape")
    return {"case": case, "reading": list(outputs), "sizes": sizes}


def supports(q, s):
    for size in range(s + 1):
        yield from combinations(range(q), size)


def syndrome_table(m, s):
    masks = phase_masks(m, s)
    table = {}
    for phases in supports(1 << m, s):
        reading = measure(masks, sum(1 << phase for phase in phases))
        if reading in table or decode_phases(m, s, reading) != phases:
            raise ValueError("the sparse syndrome collides or fails to decode")
        table[reading] = phases
    return table


def check_coding():
    patterns = context_checks = polynomial_checks = 0
    for m, max_s in ((2, 1), (3, 2), (4, 3), (5, 2)):
        q = 1 << m
        for s in range(1, max_s + 1):
            patterns += len(syndrome_table(m, s))
            masks = phase_masks(m, s)
            for ell in range(min(m - 2, 2) + 1):
                if 2 * s >= 1 << (m - ell):
                    continue
                for rows in combinations(range(1, q), ell):
                    fibres = [0] * (1 << ell)
                    for phase in range(q):
                        fibres[context(phase, rows)] |= 1 << phase
                    for fibre in fibres:
                        if any(measure(masks, fibre)):
                            raise ValueError("phase masks retained a contextual calibration fibre")
                    context_checks += 1
            for term in range(q):
                if 2 * s >= 1 << (m - term.bit_count()):
                    continue
                polynomial = sum(1 << phase for phase in range(q) if (phase & term) == term)
                if any(measure(masks, polynomial)):
                    raise ValueError("phase masks retained a low-degree calibration monomial")
                polynomial_checks += 1
    return {"sparse_patterns_decoded": patterns, "context_projection_checks": context_checks,
            "calibration_monomials_checked": polynomial_checks}


def majority(reading, repeats):
    return tuple(int(sum(reading[i:i + repeats]) > repeats // 2) for i in range(0, len(reading), repeats))


def summarize(rows):
    by_id = {row["case"]["id"]: row for row in rows}
    pairs = (("passive/absent", "passive/action"), ("miss-phase/absent", "miss-phase/action"),
             ("small-fibre/left", "small-fibre/right"), ("double/0/5", "endogenous-mimic"),
             ("quadratic-limit/left", "quadratic-limit/right"))
    if any(by_id[a]["reading"] != by_id[b]["reading"] for a, b in pairs):
        raise ValueError("an intended identifiability counterexample separated")
    tables = {(m, s): syndrome_table(m, s) for m, s in ((3, 1), (4, 1), (4, 2))}
    active = 0
    for row in rows:
        case = row["case"]
        if case["readout"] == "parity":
            reading = majority(row["reading"], case["repetition"])
            if tables[case["m"], case["sparsity"]].get(reading) != tuple(case["actions"]):
                raise ValueError("the independent sparse lookup disagrees with the native probe residual")
            active += 1
    protected = by_id["protected"]["reading"]
    for flipped in range(len(protected)):
        corrupt = [bit ^ int(i == flipped) for i, bit in enumerate(protected)]
        if decode_phases(3, 1, majority(corrupt, 3)) != (3,):
            raise ValueError("a single readout error defeated the protected probe")
    counter, tape = by_id["controller/counter"], by_id["controller/tape"]
    if counter["reading"] != tape["reading"]:
        raise ValueError("autonomous counter and matching tape disagreed at the probe boundary")
    return {"status": "passed", "worlds_replayed": len(rows), "active_worlds_decoded": active,
            "counterexample_pairs": [list(pair) for pair in pairs], "native_word_single_errors_checked": len(protected),
            "counter_probe_cells": counter["sizes"]["initial_cells"], "tape_probe_cells": tape["sizes"]["initial_cells"],
            **check_coding(), "readings_sha256": digest(rows)}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(prefix=".phase-probe-", dir=output) as name:
        directory = Path(name)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for case in jobs():
                net, sizes = compile_probe(case)
                initial = graph_spec(net)
                resources = reduce_net(net)
                trace = resources.pop("trace")
                reading = [atom(net, f"Z{i}") for i in range(len(protocol_masks(case)))]
                row = {"case": case, "sizes": sizes, "initial": initial, "terminal": graph_spec(net), "status": "complete",
                       "resources": resources, "trace": trace, "reading": reading}
                rows.append(verify_trace(row, case))
                stream.write(json_line(row) + "\n")
        result = summarize(rows)
        write_json(directory / "readings.json", rows)
        write_json(directory / "verification.json", result)
        for filename in ("worlds.jsonl.gz", "readings.json", "verification.json"):
            (directory / filename).replace(output / filename)
    return result


def verify_archive(output):
    rows = []
    for row, case in zip(read_jsonl_gzip(output / "worlds.jsonl.gz"), jobs(), strict=True):
        net, sizes = compile_probe(case)
        if sizes != row["sizes"] or digest(graph_spec(net)) != digest(row["initial"]):
            raise ValueError("initial IC graph differs from the declared probe intervention")
        rows.append(verify_trace(row, case))
    result = summarize(rows)
    if rows != read_json(output / "readings.json") or result != read_json(output / "verification.json"):
        raise ValueError("archived readouts or summary differ from independent replay")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
