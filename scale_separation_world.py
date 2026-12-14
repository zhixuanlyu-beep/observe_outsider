"""Compile delayed-pulse controls using the existing native IC primitives."""

from ic_kernel import Net
from observer import Circuit, atom


class PassiveCircuit:
    """Track the initial allocation of a four-channel passive circuit."""

    def __init__(self, clock_phase):
        self.net = Net()
        self.circuit = Circuit(self.net)
        self.ledger = dict.fromkeys(("clock", "initial_state", "updates", "receipt_logic", "merge_logic",
                                    "external_entity", "external_entry", "fanout_and_discard", "readout"), 0)
        self.clock = self.allocate("clock", self.circuit.constant, clock_phase)

    def allocate(self, category, operation, *args):
        start = self.net.next
        value = operation(*args)
        self.ledger[category] += self.net.next - start
        return value

    def identity(self, category, signal):
        return self.allocate(category, self._identity, signal)

    def _identity(self, signal):
        return self.circuit.select(signal, self.circuit.constant(0), self.circuit.constant(1))

    def output(self, frame, local, pulse=None):
        replies = [self.identity("receipt_logic", signal) for signal in local]
        if pulse is not None:
            replies[0] = self.allocate("external_entry", self.circuit.xor, replies[0], pulse)
        for label, signal in zip(frame_labels(frame), (self.clock, *replies), strict=True):
            self.allocate("readout", self.circuit.output, label, signal)

    def tick(self):
        self.clock = self.allocate("clock", self.circuit.negate, self.clock)

    def finish(self, state_bits):
        self.allocate("fanout_and_discard", self.circuit.finish)
        self.net.check()
        cells = len(self.net.nodes)
        if cells != sum(self.ledger.values()):
            raise ValueError("physical ledger does not cover the initial graph")
        return self.net, {"world_initial_cells": cells, "world_cells_by_use": self.ledger, "state_bits": state_bits}


def frame_labels(frame):
    return (f"K{frame}", *(f"R{frame}.{port}" for port in range(3)))


def read_history(net, frames):
    return tuple(tuple(atom(net, label) for label in frame_labels(frame)) for frame in range(1, frames + 1))


def compile_counter(m, frames, *, external):
    """Share the ripple carry with the detector and expose its last carry."""
    graph = PassiveCircuit(clock_phase=0)
    circuit = graph.circuit
    state_category = "external_entity" if external else "initial_state"
    update_category = "external_entity" if external else "updates"
    carry_category = "external_entity" if external else "merge_logic"
    state = [graph.allocate(state_category, circuit.constant, 0) for _ in range(m)]
    zero = graph.allocate("receipt_logic", circuit.constant, 0)

    for frame in range(1, frames + 1):
        carry = state[0]
        next_state = []
        advance = frame < frames
        if advance:
            next_state.append(graph.allocate(update_category, circuit.negate, state[0]))
        for signal in state[1:]:
            if advance:
                next_state.append(graph.allocate(update_category, circuit.xor, signal, carry))
            carry = graph.allocate(carry_category, circuit.both, carry, signal)
        if external:
            graph.output(frame, (zero, zero, zero), pulse=carry)
        else:
            graph.output(frame, (carry, zero, zero))
        if advance:
            graph.tick()
            state = next_state
    return graph.finish(m)


def compile_tape(q, frames):
    graph = PassiveCircuit(clock_phase=0)
    circuit = graph.circuit
    tape = [graph.allocate("external_entity", circuit.constant, int(frame % q == 0))
            for frame in range(1, frames + 1)]
    zero = graph.allocate("receipt_logic", circuit.constant, 0)
    for frame, pulse in enumerate(tape, 1):
        graph.output(frame, (zero, zero, zero), pulse=pulse)
        if frame < frames:
            graph.tick()
    return graph.finish(frames)


def compile_ring(history, *, frozen):
    """Initialize three identical-length rings from an arbitrary passive history."""
    if not history:
        raise ValueError("a ring needs at least one frame")
    phase = history[0][0]
    for offset, row in enumerate(history):
        if len(row) != 4 or any(bit not in (0, 1) for bit in row) or row[0] != (phase ^ (offset & 1)):
            raise ValueError("a passive frame requires the alternating clock and three binary receipts")

    graph = PassiveCircuit(clock_phase=phase)
    rings = [tuple(graph.allocate("initial_state", graph.circuit.constant, bit) for bit in lane)
             for lane in zip(*(row[1:] for row in history), strict=True)]
    for frame in range(1, len(history) + 1):
        graph.output(frame, tuple(ring[0] for ring in rings))
        if frame < len(history):
            rings = [ring[1:] + ring[:1] for ring in rings]
            if frozen:
                rings = [tuple(graph.identity("updates", signal) for signal in ring) for ring in rings]
            graph.tick()
    return graph.finish(3 * len(history))


def compile_case(m, frames, kind, history=None):
    q = 1 << m
    if m < 2 or frames not in (q - 1, q, 2 * q):
        raise ValueError("invalid delayed-pulse counter size or frame window")
    if kind == "external-counter" or kind == "local-counter":
        return compile_counter(m, frames, external=kind == "external-counter")
    if kind == "external-tape":
        return compile_tape(q, frames)
    if kind in ("frozen-ring", "direct-ring") and history is not None and len(history) == frames:
        return compile_ring(history, frozen=kind == "frozen-ring")
    raise ValueError("unknown world kind or missing ring history")
