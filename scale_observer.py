"""Native affine constraint search with a precompiled, prefix-indexed circuit library."""

from dataclasses import dataclass
from functools import lru_cache

from ic_kernel import Net, graph_spec, reduce_net
from literal_replay import replay
from observe_outsider import digest
from observer import Circuit, atom
from scale_constraints import build_constraints
from scale_grammar import candidate_cost, candidate_id, layer_count, structural_layer
from scale_world import ordinary_cost_floor
from world import bit, pack, take_boundary, unpack


INDEX_FRAMES = 3
KINDS = ("ordinary", "external")


@dataclass(frozen=True)
class Choice:
    kind: str
    layer: int
    id: str
    cells: int
    equations: tuple
    initial: tuple


def _addresses(equations, address_width):
    """Project symbolic constraints onto the fixed prefix used to bind a circuit.

    Each equation introduces at most one new observation wire. Enumerate the
    unconstrained address wires, retaining every allowed extension. This is a
    compile-time operation with no experiment observations.
    """
    rows = {mask.bit_length() - 1: mask for mask in equations if mask.bit_length() <= address_width + 1}
    assignments = [1]
    for wire in range(1, address_width + 1):
        point = 1 << wire
        if wire in rows:
            mask = rows[wire] ^ point
            assignments = [value | (((value & mask).bit_count() & 1) << wire) for value in assignments]
        else:
            assignments += [value | point for value in assignments]
    return [value >> 1 for value in assignments]


@lru_cache(maxsize=6)
def _library(interface, frames, ordinary_limit, external_limit):
    index = {}
    coverage = {}
    address_width = INDEX_FRAMES * (7 if interface == "x" else 4)
    for kind, limit in zip(KINDS, (ordinary_limit, external_limit), strict=True):
        coverage[kind] = []
        for layer in range(limit + 1):
            terms = {}
            structures = 0
            for candidate in structural_layer(kind, layer):
                structures += 1
                equations, initial = build_constraints(candidate, frames, interface)
                cells = candidate_cost(candidate, interface, frames)
                identifier = candidate_id(candidate)
                old = terms.get(equations)
                if old is None or (cells, identifier) < (old.cells, old.id):
                    terms[equations] = Choice(kind, layer, identifier, cells, equations, initial)
            for equations, choice in terms.items():
                for address in _addresses(equations, address_width):
                    index.setdefault(address, []).append(choice)
            coverage[kind].append({"layer": layer, "structures": structures,
                                   "initial_assignments": layer_count(kind, layer), "constraint_classes": len(terms)})
    return index, coverage


def _inputs(net, circuit, count):
    return [circuit.signal(net.boundary(f"I{j}")) for j in range(count)]


@lru_cache(maxsize=2)
def _router(width):
    net = Net()
    circuit = Circuit(net)
    for j, signal in enumerate(_inputs(net, circuit, INDEX_FRAMES * width)):
        circuit.output(f"A{j}", signal)
    circuit.finish()
    net.check()
    return net


def _parity(circuit, inputs):
    def build(mask):
        result = None
        variable_bits = mask >> 1
        while variable_bits:
            bit_mask = variable_bits & -variable_bits
            signal = inputs[bit_mask.bit_length() - 1]
            result = signal if result is None else circuit.xor(result, signal)
            variable_bits ^= bit_mask
        if result is None:
            return circuit.constant(mask & 1)
        return circuit.negate(result) if mask & 1 else result

    return lru_cache(maxsize=None)(build)


def _binary(circuit, value, width):
    return [circuit.constant((value >> n) & 1) for n in range(width)]


def _add(circuit, left, right):
    carry = circuit.constant(0)
    for a, b in zip(left, right, strict=True):
        either = circuit.xor(a, b)
        yield circuit.xor(either, carry)
        carry = circuit.either(circuit.both(a, b), circuit.both(either, carry))


@lru_cache(maxsize=12)
def _search_template(interface, frames, ordinary_limit, external_limit, address):
    index, coverage = _library(interface, frames, ordinary_limit, external_limit)
    address_width = INDEX_FRAMES * (7 if interface == "x" else 4)
    low = (1 << (address_width + 1)) - 1
    assigned = (address << 1) | 1
    residuals = {}
    for choice in index.get(address, ()):
        residual = tuple((mask & ~low) | ((mask & assigned).bit_count() & 1)
                         for mask in choice.equations if mask > low)
        key = (choice.kind, choice.layer, residual)
        previous = residuals.get(key)
        if previous is None or (choice.cells, choice.id) < (previous.cells, previous.id):
            residuals[key] = choice
    choices = sorted(residuals.values(), key=lambda c: (c.cells, c.id))
    net = Net()
    circuit = Circuit(net)
    inputs = _inputs(net, circuit, frames * (7 if interface == "x" else 4))
    parity = _parity(circuit, inputs)
    id_width = max(1, len(choices).bit_length())
    cell_width = max(1, max((c.cells for c in choices), default=0).bit_length())
    state_width = max(0, ordinary_limit, external_limit)
    packet_width = id_width + state_width + 2 * cell_width

    def packet(values):
        return circuit.signal(pack(net, [s.take() for s in values]))

    @lru_cache(maxsize=None)
    def conjunction(equations):
        if len(equations) == 1:
            return parity(equations[0] ^ 1)
        mid = len(equations) // 2
        return circuit.both(conjunction(equations[:mid]), conjunction(equations[mid:]))

    payloads = [packet(_binary(circuit, 0, packet_width))]
    for position, choice in enumerate(choices, 1):
        # A symbolic solver supplies initial bits. The size field is computed
        # in the net from the compiler's required-cell and residual ledgers.
        recovered = [parity(mask) for mask in choice.initial]
        recovered += _binary(circuit, 0, state_width - len(recovered))
        base = ordinary_cost_floor(choice.layer, interface, frames)
        payloads.append(packet([*_binary(circuit, position, id_width), *recovered,
                                *_binary(circuit, base, cell_width),
                                *_binary(circuit, choice.cells - base, cell_width)]))

    def select(label, kind, layer):
        winner = payloads[0]
        for position in range(len(choices), 0, -1):
            choice = choices[position - 1]
            if choice.kind == kind and (layer is None or choice.layer == layer):
                winner = circuit.select(conjunction(choice.equations), winner, payloads[position])
        data = [circuit.signal(port) for port in unpack(net, winner.take(), packet_width)]
        start = id_width + state_width
        size = list(_add(circuit, data[start:start + cell_width], data[start + cell_width:]))
        for i, signal in enumerate((*data[:start], *size)):
            circuit.output(f"{label}.{i}", signal)

    labels = {}
    for kind, limit in zip(KINDS, (ordinary_limit, external_limit), strict=True):
        labels[kind] = [f"{kind}.{layer}" for layer in range(limit + 1)]
        for layer, label in enumerate(labels[kind]):
            select(label, kind, layer)
        select(kind, kind, None)
    circuit.finish()
    net.check()
    return net, choices, labels, (id_width, state_width, cell_width), coverage


def _wire_inputs(template, values):
    net = template.fork()
    for j, value in enumerate(values):
        entry = take_boundary(net, f"I{j}")
        net.link(entry, bit(net, value))
    net.check()
    return net


def _native_run(template, values, limit):
    net = _wire_inputs(template, values)
    start = digest(graph_spec(net))
    resources = reduce_net(net, limit=limit)
    trace = [[int(cell[1:]) for cell in pair] for pair in resources.pop("trace")]
    return net, {"initial_sha256": start, "terminal": graph_spec(net), "resources": resources,
                 "observer_initial_cells": len(template.nodes), "transport_initial_cells": 3 * len(values),
                 "trace": trace}


def _replay(template, values, record, limit):
    initial = graph_spec(_wire_inputs(template, values))
    if (record["initial_sha256"] != digest(initial) or record["observer_initial_cells"] != len(template.nodes)
            or record["transport_initial_cells"] != 3 * len(values)):
        raise ValueError("observer replay template or observation transport differs")
    trace = [[f"c{index}" for index in pair] for pair in record["trace"]]
    terminal = record["resources"]["terminal"]
    if (limit is not None and (len(trace) > limit or (not terminal and len(trace) != limit))) or (limit is None and not terminal):
        raise ValueError("observer trace does not respect its interaction budget")
    terminal_graph = {**record["terminal"], "active": [list(pair) for pair in record["terminal"]["active"]]}
    view, _ = replay({"initial": initial, "terminal": terminal_graph, "trace": trace,
                      "case": {"schedule": "fifo"}, "resources": record["resources"],
                      "status": "complete" if terminal else "interrupted"})

    def read(label):
        cell, port = view.adj["F", label]
        kind = view.kinds[view.index[cell]]
        if port == 0 and kind == "e":
            return 0
        if port == 0 and kind == "g" and view.adj[cell, 1] == (cell, 2):
            return 1
        raise ValueError(f"invalid observer atom at {label}")

    return read


def _number(values):
    return sum(value << j for j, value in enumerate(values))


def _read_result(read, choices, labels, widths):
    id_width, state_width, cell_width = widths

    def winner(label):
        width = id_width + state_width + cell_width
        data = [read(f"{label}.{j}") for j in range(width)]
        position = _number(data[:id_width])
        if position == 0:
            return None
        selected = choices[position - 1]
        cells = _number(data[id_width + state_width:])
        if cells != selected.cells:
            raise ValueError("native size field disagrees with the compiler ledger")
        return {"id": selected.id, "initial": data[id_width:id_width + selected.layer],
                "cells": cells, "layer": selected.layer}

    return {**{kind: winner(kind) for kind in KINDS},
            **{f"{kind}_layers": [winner(label) for label in labels[kind]] for kind in KINDS}}


def _empty():
    return {"ordinary": None, "external": None, "ordinary_layers": [], "external_layers": []}


def _flatten(history):
    return tuple(value for row in history for value in row)


def search_histories(histories, interface, *, ordinary_limit=4, external_limit=2, limit_interactions=None):
    """Bind received bits to independent native reductions of the frozen program."""
    outputs, traces = [], []
    for index, history in enumerate(histories):
        width = 7 if interface == "x" else 4
        values = _flatten(history)
        address_values = values[:INDEX_FRAMES * width]
        router, route_record = _native_run(_router(width), address_values, limit_interactions)
        record = {"index": index, "router": route_record, "search": None}
        result = _empty()
        if route_record["resources"]["terminal"]:
            address = _number(atom(router, f"A{j}") for j in range(len(address_values)))
            template, choices, labels, widths, coverage = _search_template(
                interface, len(history), ordinary_limit, external_limit, address)
            budget = None if limit_interactions is None else limit_interactions - len(route_record["trace"])
            net, search_record = _native_run(template, values, budget)
            record.update({"address": address, "search": search_record})
            if search_record["resources"]["terminal"]:
                result = _read_result(lambda label: atom(net, label), choices, labels, widths)
                result["coverage"] = coverage
        result["native_cells"] = {key: sum(stage[key] for stage in (route_record, record["search"]) if stage is not None)
                                  for key in ("observer_initial_cells", "transport_initial_cells")}
        outputs.append(result)
        traces.append(record)
    return outputs, traces


def replay_search_batch(record, histories, interface, *, ordinary_limit=4, external_limit=2, limit_interactions=None):
    """Replay the routed native trace and read its winning witness atoms."""
    index = record["index"]
    history = histories[index]
    width = 7 if interface == "x" else 4
    values = _flatten(history)
    address_values = values[:INDEX_FRAMES * width]
    route_record = record["router"]
    read_route = _replay(_router(width), address_values, route_record, limit_interactions)
    result = _empty()
    search_record = record["search"]
    if route_record["resources"]["terminal"]:
        address = _number(read_route(f"A{j}") for j in range(len(address_values)))
        if record["address"] != address:
            raise ValueError("observer routed different observation bits in the archive")
        template, choices, labels, widths, coverage = _search_template(
            interface, len(history), ordinary_limit, external_limit, address)
        budget = None if limit_interactions is None else limit_interactions - len(route_record["trace"])
        read = _replay(template, values, search_record, budget)
        if search_record["resources"]["terminal"]:
            result = _read_result(read, choices, labels, widths)
            result["coverage"] = coverage
    elif search_record is not None:
        raise ValueError("observer searched after an interrupted input reduction")
    result["native_cells"] = {key: sum(stage[key] for stage in (route_record, search_record) if stage is not None)
                              for key in ("observer_initial_cells", "transport_initial_cells")}
    return {index: result}
