"""Cost-capped native search with a replay checkpoint at each grammar layer."""

from functools import lru_cache

from ic_kernel import Net
from observer import Circuit, atom
from scale_constraints import build_constraints
from scale_grammar import candidate_cost, candidate_id, structural_layer
from scale_observer import (INDEX_FRAMES, Choice, _binary, _flatten, _inputs,
                            _native_run, _number, _parity, _replay, _router)
from scale_world import cost_floor
from world import pack, unpack


ORDINARY = "ordinary"
XOR = "xor"
DEFAULT_LAYERS = {ORDINARY: range(5), XOR: range(1, 5)}


def _queries(history, interface, budget, layers, limit):
    width = {"passive": 4, "x": 7}[interface]
    frames = len(history)
    if frames not in (4, 8, 12) or any(len(row) != width or any(bit not in (0, 1) for bit in row)
                                       for row in history):
        raise ValueError("invalid scale prefix")
    if budget < 0 or (limit is not None and limit < 0):
        raise ValueError("search budgets must be nonnegative")
    layers = DEFAULT_LAYERS if layers is None else layers
    limits = {ORDINARY: range(6), XOR: range(1, 5)}
    if any(kind not in limits for kind in layers):
        raise ValueError("unknown followup grammar")
    stages = []
    for kind, supported in limits.items():
        for layer in sorted(set(layers.get(kind, ()))):
            if layer not in supported:
                raise ValueError("followup layer is outside its grammar")
            floor = cost_floor(layer, interface, frames, merge=kind == XOR)
            stages.append({"kind": kind, "layer": layer, "floor": floor,
                           "status": "skipped" if floor > budget else "pending", "winner": None})
    return width, _flatten(history), stages


@lru_cache(maxsize=64)
def _layer_template(kind, layer, interface, frames, budget, address):
    """Bind the address and compile the remaining constraint checks into the net."""
    width = 7 if interface == "x" else 4
    address_mask = (1 << (INDEX_FRAMES * width + 1)) - 1
    known = (address << 1) | 1
    phase = address & 1
    receipts = {(address >> (tick * width + port)) & 1
                for tick in range(INDEX_FRAMES) for port in range(1, 4)}
    compatible = {}
    for candidate in structural_layer(kind, layer):
        if candidate.clock_phase != phase or (candidate.law[0] == candidate.law[1] and receipts != {candidate.law[0]}):
            continue
        cells = candidate_cost(candidate, interface, frames)
        if cells > budget:
            continue
        equations, initial = build_constraints(candidate, frames, interface)
        if any(mask <= address_mask and (mask & known).bit_count() % 2 for mask in equations):
            continue
        residual = tuple((mask & ~address_mask) | ((mask & known).bit_count() & 1)
                         for mask in equations if mask > address_mask)
        identifier = candidate_id(candidate)
        old = compatible.get(residual)
        if old is None or (cells, identifier) < (old.cells, old.id):
            compatible[residual] = Choice(kind, layer, identifier, cells, equations, initial)
    choices = sorted(compatible.values(), key=lambda choice: (choice.cells, choice.id))

    net = Net()
    circuit = Circuit(net)
    inputs = _inputs(net, circuit, frames * width)
    parity = _parity(circuit, inputs)
    id_width = max(1, len(choices).bit_length())
    cell_width = max(1, budget.bit_length())
    packet_width = id_width + layer + cell_width

    def packet(signals):
        return circuit.signal(pack(net, [signal.take() for signal in signals]))

    @lru_cache(maxsize=None)
    def matches(equations):
        if not equations:
            return circuit.constant(1)
        if len(equations) == 1:
            return parity(equations[0] ^ 1)
        middle = len(equations) // 2
        return circuit.both(matches(equations[:middle]), matches(equations[middle:]))

    winner = packet(_binary(circuit, 0, packet_width))
    for position in range(len(choices), 0, -1):
        choice = choices[position - 1]
        payload = packet([*_binary(circuit, position, id_width),
                          *(parity(mask) for mask in choice.initial),
                          *_binary(circuit, choice.cells, cell_width)])
        winner = circuit.select(matches(choice.equations), winner, payload)
    for j, port in enumerate(unpack(net, winner.take(), packet_width)):
        circuit.output(f"W{j}", circuit.signal(port))
    circuit.finish()
    net.check()
    return net, choices, id_width, cell_width


def _winner(read, choices, layer, id_width, cell_width):
    bits = [read(f"W{j}") for j in range(id_width + layer + cell_width)]
    position = _number(bits[:id_width])
    if position == 0:
        return None
    choice = choices[position - 1]
    cells = _number(bits[id_width + layer:])
    if cells != choice.cells:
        raise ValueError("native size field differs from candidate cost")
    return {"id": choice.id, "layer": layer, "initial": bits[id_width:id_width + layer], "cells": cells}


def _execute(history, interface, budget, layers, limit, archived=None):
    width, values, stages = _queries(history, interface, budget, layers, limit)
    result = {"budget": budget, "stages": stages}
    trace = {"router": None, "stages": []}
    remaining = limit

    def run(template, bits, expected):
        nonlocal remaining
        if archived is None:
            net, record = _native_run(template, bits, remaining)

            def read(label):
                return atom(net, label)
        else:
            record = expected
            if record is None:
                raise ValueError("missing native reduction")
            read = _replay(template, bits, record, remaining)
        if remaining is not None:
            remaining -= len(record["trace"])
        return read, record, record["resources"]["terminal"]

    if any(stage["status"] == "pending" for stage in stages):
        address_values = values[:INDEX_FRAMES * width]
        read, trace["router"], terminal = run(_router(width), address_values,
                                              None if archived is None else archived["router"])
        if terminal:
            address = _number(read(f"A{j}") for j in range(len(address_values)))
            trace["address"] = address
            for stage in stages:
                if stage["status"] == "skipped":
                    continue
                kind, layer = stage["kind"], stage["layer"]
                template, choices, id_width, cell_width = _layer_template(kind, layer, interface, len(history),
                                                                         budget, address)
                expected = None if archived is None else archived["stages"][len(trace["stages"])]["native"]
                read, record, terminal = run(template, values, expected)
                trace["stages"].append({"kind": kind, "layer": layer, "native": record})
                stage["status"] = "completed" if terminal else "interrupted"
                if not terminal:
                    break
                stage["winner"] = _winner(read, choices, layer, id_width, cell_width)

    if archived is not None and trace != archived:
        raise ValueError("native stage inventory differs from the requested search")
    return result, trace


def search(history, interface, budget, *, layers=None, limit_interactions=None):
    """Reduce independent checkpoints in order using only the observed bits and caps."""
    return _execute(history, interface, budget, layers, limit_interactions)


def replay_search(trace, history, interface, budget, *, layers=None, limit_interactions=None):
    """Rebuild the candidate nets and replay the archive through the literal checker."""
    result, _ = _execute(history, interface, budget, layers, limit_interactions, trace)
    return result
