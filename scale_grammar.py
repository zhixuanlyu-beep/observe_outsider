"""Frozen canonical grammars for ordinary and single-port external worlds.

The ordinary grammar has a unary form and an extension with one ordered XOR
merge.  The unary form is kept as the historical baseline.  A merge candidate
retains the unary source of every component and identifies one sink whose
source is replaced by the merge.
"""

from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations, product

from scale_world import ordinary_cost_floor, physical_cost


LAWS = ((0, 0), (0, 1), (1, 0), (1, 1))
EXTERNAL_GATES = ("open", "k", "not_k")
EXTERNAL_WINDOWS = (0, 2, 4, 8)
LIMITS = {"ordinary": 4, "external": 2}


@dataclass(frozen=True)
class Component:
    source: tuple


@dataclass(frozen=True)
class External:
    port: int
    gate: str
    window: int


@dataclass(frozen=True)
class Candidate:
    law: tuple
    clock_phase: int
    ports: tuple
    components: tuple
    external: External | None
    merge: tuple | None = None
    merge_sink: int | None = None


def _source(value):
    return ("k", None) if value == -1 else ("state", value)


def _renamings(n, fixed=()):
    """Return node orders and inverse maps, with the clock as the last entry."""
    for movable in permutations(range(len(fixed), n)):
        order = (*fixed, *movable)
        inverse = [0] * n
        for new, old in enumerate(order):
            inverse[old] = new
        yield order, (*inverse, -1)


@lru_cache(maxsize=None)
def canonical_topologies(n):
    """Enumerate node-label permutation orbits with the three ports fixed."""
    renumberings = tuple(_renamings(n))
    seen = set()
    representatives = []
    for vector in product(range(-1, n), repeat=3 + n):
        if vector in seen:
            continue
        port_sources, state_sources = vector[:3], vector[3:]
        representatives.append((tuple(map(_source, port_sources)), tuple(Component(_source(v)) for v in state_sources)))
        for order, inverse in renumberings:
            seen.add(tuple(inverse[source] for source in port_sources)
                     + tuple(inverse[state_sources[old]] for old in order))
    return tuple(representatives)


@lru_cache(maxsize=None)
def _xor_structures(n):
    """Canonicalize ordered merge wiring with component zero as the sink."""
    renumberings = tuple(_renamings(n, (0,)))
    seen = set()
    representatives = []
    sources = (*map(_source, range(n)), _source(-1))
    components = tuple(map(Component, sources))
    for vector in product(range(-1, n), repeat=4 + n):
        if vector[3] == vector[4] or vector in seen:
            continue
        fixed_inputs, state_sources = vector[:5], vector[5:]
        representatives.append((tuple(sources[index] for index in fixed_inputs[:3]),
                                (components[-1], *(components[index] for index in state_sources)),
                                (sources[fixed_inputs[3]], sources[fixed_inputs[4]]), 0))
        for order, inverse in renumberings:
            seen.add(tuple(inverse[source] for source in fixed_inputs)
                     + tuple(inverse[state_sources[old - 1]] for old in order[1:]))
    return tuple(representatives)


def structural_layer(kind, n):
    """Yield all candidates in a layer with their initial values left free."""
    sizes = {"ordinary": range(6), "xor": range(1, 5), "external": range(LIMITS["external"] + 1)}
    if n not in sizes.get(kind, ()):
        raise ValueError("candidate layer exceeds its grammar")
    controls = ((None,) if kind != "external" else
                tuple(External(*values) for values in product(range(3), EXTERNAL_GATES, EXTERNAL_WINDOWS)))
    topologies = (_xor_structures(n) if kind == "xor" else
                  ((ports, components, None, None) for ports, components in canonical_topologies(n)))
    for law, phase, (ports, components, pair, sink), control in product(
            LAWS, (0, 1), topologies, controls):
        yield Candidate(law, phase, ports, components, control, pair, sink)


def layer_count(kind, n):
    if kind == "xor" and n == 0:
        return 0
    controls = 3 * len(EXTERNAL_GATES) * len(EXTERNAL_WINDOWS) if kind == "external" else 1
    structures = len(_xor_structures(n) if kind == "xor" else canonical_topologies(n))
    return structures * len(LAWS) * 2 * controls * (1 << n)


def world_spec(candidate, initial):
    def source(value):
        return "k" if value[0] == "k" else value[1]

    control = candidate.external
    merged = None
    if candidate.merge is not None:
        left, right = candidate.merge
        merged = {"merge": "xor", "left": source(left), "right": source(right)}
    return {"law": list(candidate.law), "clock_phase": candidate.clock_phase,
            "ports": [source(value) for value in candidate.ports],
            "components": [{"source": merged if index == candidate.merge_sink else source(component.source),
                            "initial": bit}
                           for index, (component, bit) in enumerate(zip(candidate.components, initial, strict=True))],
            "external": None if control is None else {"port": control.port, "gate": control.gate, "window": control.window}}


def candidate_id(candidate):
    def encode(source):
        return "k" if source[0] == "k" else str(source[1])

    law = "".join(map(str, candidate.law))
    ports = "".join(map(encode, candidate.ports))
    wiring = "".join(encode(component.source) for component in candidate.components)
    control = candidate.external
    control_suffix = "" if control is None else f"/{control.port}:{control.gate}:{control.window}"
    merge_suffix = ""
    if candidate.merge is not None:
        left, right = map(encode, candidate.merge)
        merge_suffix = f"/m{candidate.merge_sink}:{left}.{right}"
    return f"{law}/{candidate.clock_phase}/{ports}/{wiring}{control_suffix}{merge_suffix}"


def witness_spec(witness):
    law, phase, ports, wiring, *extra = witness["id"].split("/")

    def decode(value):
        return _source(-1 if value == "k" else int(value))

    control = None
    merge = None
    merge_sink = None
    if extra and not extra[0].startswith("m"):
        port, gate, window = extra[0].split(":")
        control = External(int(port), gate, int(window))
        extra = extra[1:]
    if extra:
        sink, endpoints = extra[0][1:].split(":")
        left, right = endpoints.split(".")
        merge = (decode(left), decode(right))
        merge_sink = int(sink)
    candidate = Candidate(tuple(map(int, law)), int(phase), tuple(map(decode, ports)),
                          tuple(Component(decode(value)) for value in wiring), control, merge, merge_sink)
    return world_spec(candidate, witness["initial"])


def candidate_cost(candidate, interface, frames):
    spec = world_spec(candidate, [0] * len(candidate.components))
    return physical_cost(spec, interface, frames)
