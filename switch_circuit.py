"""Compile a small adaptive policy into a native IC circuit for D=4, s=1."""

from functools import lru_cache
from itertools import product

from ic_kernel import Net, graph_spec, reduce_net
from literal_replay import replay
from observer import Circuit
from switch_probe import one_switch_probe
from verify import digest, require
from verify_scale import read_atom


SIZE = 4
DEADLINE = 7


def live_cases():
    for action, bias, boundary in product(range(-1, SIZE), (0, 1), range(1, DEADLINE + 1)):
        yield {"id": f"live-{action}-{bias}-{boundary}", "schedule": "fifo",
               "action": [] if action == -1 else [action],
               "biases": [bias ^ (p >= boundary) for p in range(DEADLINE)]}
    yield {"id": "live-two-switches", "schedule": "fifo",
           "action": [], "biases": [0, 1, 0, 0, 0, 0, 0]}


class _NextPhase(Exception):
    pass


@lru_cache(maxsize=None)
def _policy(history):
    """Return the next query and final support mask for a possible prefix."""
    prior = iter(history)

    def read(phase):
        bit = next(prior, None)
        if bit is None:
            raise _NextPhase(phase)
        return bit

    try:
        result = one_switch_probe(SIZE, 1, read)
    except _NextPhase as request:
        return request.args[0], 0
    except ValueError:  # unreachable branch for a valid tape
        return None, 0
    return None, sum(1 << phase for phase in result)


def compile_live(case):
    net = Net()
    circuit = Circuit(net)
    zero, one = circuit.constant(0), circuit.constant(1)
    history = []

    @lru_cache(maxsize=None)
    def select(depth, left, right):
        return left if left is right else circuit.select(history[depth], left, right)

    def decision(output, prefix=()):
        if len(prefix) == len(history):
            return one if output(*_policy(prefix)) else zero
        return select(len(prefix), decision(output, prefix + (0,)), decision(output, prefix + (1,)))

    for p, bias in enumerate(case["biases"]):
        calibration = circuit.constant(bias)
        seen = []
        for phase in range(SIZE):
            clamp = decision(lambda query, mask: query == phase)
            acted = int(phase in case["action"])
            local = circuit.select(clamp, circuit.constant(bias ^ acted), zero)
            receipt = circuit.xor(circuit.xor(local, calibration), circuit.constant(acted))
            circuit.output(f"C{p}_{phase}", clamp)
            circuit.output(f"Y{p}_{phase}", receipt)
            seen.append(circuit.both(clamp, receipt))
        history.append(circuit.any(seen))
    for phase in range(SIZE):
        circuit.output(f"A{phase}", decision(lambda query, mask: mask & (1 << phase)))
    circuit.finish()
    net.check()
    return net


def live_trace(case):
    net = compile_live(case)
    initial = graph_spec(net)
    resources = reduce_net(net)
    trace = resources.pop("trace")
    return {"case": case, "initial": initial, "terminal": graph_spec(net),
            "resources": resources, "trace": trace, "status": "complete"}


def inspect_live(row, case):
    require(row["case"] == case and row["status"] == "complete", "incorrect live fixture")
    require(digest(graph_spec(compile_live(case))) == digest(row["initial"]), "unexpected live circuit")
    view, _ = replay(row)
    plan, bits = [], []
    for p, bias in enumerate(case["biases"]):
        selected = []
        for v in range(SIZE):
            clamp = read_atom(view, f"C{p}_{v}")
            receipt = read_atom(view, f"Y{p}_{v}")
            require(receipt == (clamp & (bias ^ (v in case["action"]))), "wrong live receipt")
            if clamp:
                selected.append(v)
                bits.append(receipt)
        require(len(selected) <= 1 and (not selected or len(plan) == p), "invalid live timing")
        plan.extend(selected)
    decoded = [v for v in range(SIZE) if read_atom(view, f"A{v}")]
    cursor = iter(zip(plan, bits, strict=True))

    def read(phase):
        requested, bit = next(cursor)
        require(requested == phase, "compiled controller chose a different phase")
        return bit

    require(one_switch_probe(SIZE, 1, read) == decoded and next(cursor, None) is None,
            "live control diverged from sequential sampling")
    expected = [1] if case["id"] == "live-two-switches" else case["action"]
    require(decoded == expected, "unexpected live outcome")
    return {"case": case, "plan": plan, "receipts": bits, "decoded": decoded,
            "initial_cells": row["resources"]["initial_cells"]}
