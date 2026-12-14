"""Compile the autonomous scale worlds into literal three-symbol IC nets."""

from collections import Counter
from functools import lru_cache

from ic_kernel import Net
from observer import Circuit, atom
from world import bit, pack, unpack


INTERFACES = ("passive", "x")
WINDOWS = (4, 8, 12)


def history_labels(interface, frames):
    if interface not in INTERFACES or frames not in WINDOWS:
        raise ValueError("unknown scale interface or frame window")
    return tuple((f"K{t}", *(f"R{t}.{p}" for p in range(3)),
                  *(f"X{t}.{p}" for p in range(3) if interface == "x"))
                 for t in range(1, frames + 1))


def read_history(net, interface, frames):
    return tuple(tuple(atom(net, label) for label in labels) for labels in history_labels(interface, frames))


def compile_world(spec, interface, frames):
    """Expand a fixed graph. No observation or update is evaluated by the assembler."""
    labels = history_labels(interface, frames)
    net = Net()
    circuit = Circuit(net)
    ledger = Counter({name: 0 for name in ("clock", "initial_state", "updates", "receipt_logic", "merge_logic",
                                           "external_entity", "external_entry", "fanout_and_discard", "readout")})

    def measured(category, op, *args):
        start = net.next
        result = op(*args)
        ledger[category] += net.next - start
        return result

    law = tuple(spec["law"])
    if law not in ((0, 0), (0, 1), (1, 0), (1, 1)):
        raise ValueError("the shared unary law must contain two bits")
    components = spec["components"]
    states = [measured("initial_state", circuit.constant, c["initial"]) for c in components]
    k = measured("clock", circuit.constant, spec["clock_phase"])
    control = spec["external"]
    if control is not None:
        window = control["window"]
        gate = control["gate"]
        if window:
            def shift_line():
                start = pack(net, [bit(net, int(t < window)) for t in range(max(frames, window))])
                return [circuit.signal(port) for port in unpack(net, start, frames)]

            enables = measured("external_entity", shift_line)
        elif gate == "open":
            initial = measured("external_entity", circuit.constant, 1)

        def action(tick):
            if gate == "open":
                return enables[tick] if window else initial
            source = k if gate == "k" else circuit.negate(k)
            return circuit.both(enables[tick], source) if window else source

    def source(value):
        if value == "k":
            return k
        if isinstance(value, int):
            return states[value]
        combine = {"xor": circuit.xor, "and": circuit.both, "or": circuit.either}[value["merge"]]
        left, right = source(value["left"]), source(value["right"])
        return measured("merge_logic", combine, left, right)

    def update(value):
        return circuit.select(value, *(circuit.constant(v) for v in law))

    for tick, row_labels in enumerate(labels):
        local = [source(value) for value in spec["ports"]]
        replies = [measured("receipt_logic", update, value) for value in local]
        if control is not None:
            shift = measured("external_entity", action, tick)
            port = control["port"]
            replies[port] = measured("external_entry", circuit.xor, replies[port], shift)
        output = (k, *replies, *(local if interface == "x" else ()))
        for label, signal in zip(row_labels, output, strict=True):
            measured("readout", circuit.output, label, signal)
        if tick + 1 < frames:
            states = [measured("updates", update, source(c["source"])) for c in components]
            k = measured("clock", circuit.negate, k)

    measured("fanout_and_discard", circuit.finish)
    net.check()
    if len(net.nodes) != sum(ledger.values()):
        raise ValueError("world cell ledger does not account for every allocated cell")
    return net, {"world_initial_cells": len(net.nodes), "world_cells_by_use": dict(ledger),
                 "transport_cells": 0, "background_components": len(components)}


def _source_counts(sources, n):
    counts = [0] * (n + 1)
    for source in sources:
        counts[0 if source == "k" else source + 1] += 1
    return counts


def _wires(uses):
    return sum(amount - 1 if amount else 1 for amount in uses)


@lru_cache(maxsize=None)
def _simple_cost(predecessors, ports, gate, window, interface, frames, merge=None):
    n = len(predecessors) + (merge is not None)
    output_uses = _source_counts(ports, n)
    state_uses = _source_counts(predecessors, n)
    extra = 0
    if merge is not None:
        left, right = merge
        state_uses[0 if left == "k" else left + 1] += 1
        state_uses[0 if right == "k" else right + 1] += 2
        extra = 10 * (frames - 1)
    x = interface == "x"
    last = [amount * (1 + x) for amount in output_uses]
    last[0] += 1
    earlier = [a + b for a, b in zip(last, state_uses, strict=True)]
    earlier[0] += 1

    if gate is not None:
        extra += 10 * frames
        if window:
            extra += 4 * max(window, frames) + frames + 2
            if gate != "open":
                extra += 5 * frames
                last[0] += 1
                earlier[0] += 1
            extra += frames
        elif gate == "open":
            extra += 3 + (2 * frames - 1)
        elif gate == "k":
            last[0] += 2
            earlier[0] += 2
        else:
            last[0] += 1
            earlier[0] += 1
            extra += frames
        if gate == "not_k":
            extra += 8 * frames

    clock = 3 + 8 * (frames - 1)
    states = n * (3 + 8 * (frames - 1))
    receipt_and_readout = frames * (3 * 8 + (7 if x else 4) * 4)
    return clock + states + receipt_and_readout + (_wires(earlier) * (frames - 1) + _wires(last)) + extra


def physical_cost(spec, interface, frames):
    """Count the compiler's exact cell allocations before building the graph."""
    predecessors = tuple(c["source"] for c in spec["components"])
    ports = tuple(spec["ports"])
    merged = [source for source in predecessors if isinstance(source, dict)]
    if any(isinstance(source, dict) for source in ports) or len(merged) > 1:
        return compile_world(spec, interface, frames)[1]["world_initial_cells"]
    merge = None
    if merged:
        source = merged[0]
        left, right = source["left"], source["right"]
        if source["merge"] != "xor" or not all(value == "k" or isinstance(value, int) for value in (left, right)):
            return compile_world(spec, interface, frames)[1]["world_initial_cells"]
        predecessors = tuple(item for item in predecessors if not isinstance(item, dict))
        merge = (left, right)
    external = spec["external"]
    gate, window = (None, 0) if external is None else (external["gate"], external["window"])
    return _simple_cost(predecessors, ports, gate, window, interface, frames, merge)


def ordinary_cost_floor(n, interface, frames):
    """Historical clock, state, receipt and readout cells for n components.

    Native observer templates encode this value, so it remains the frozen
    baseline for the scale archive.  ``cost_floor`` supplies tightened bounds.
    """
    clock = 3 + 8 * (frames - 1)
    state = n * (3 + 8 * (frames - 1))
    receipt_and_readout = frames * (3 * 8 + (7 if interface == "x" else 4) * 4)
    return clock + state + receipt_and_readout


def cost_floor(n, interface, frames, merge=False):
    """Bound fanout and discard cells by the absolute net consumer surplus.

    There are n+1 clock and state signals per frame. Each update frame adds
    n+1 consumers for the clock and states. An XOR replaces a single update
    input with three takes (one left and two right) and ten logic cells.
    """
    if interface not in INTERFACES or frames not in WINDOWS:
        raise ValueError("unknown scale interface or frame window")
    if n < 0 or (merge and n < 1):
        raise ValueError("invalid component count for the selected grammar")
    base = ordinary_cost_floor(n, interface, frames)
    final_uses = 7 if interface == "x" else 4
    update_cost = final_uses + (12 if merge else 0)
    return base + update_cost * (frames - 1) + abs(final_uses - (n + 1))
