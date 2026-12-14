"""Exhaustive algebra checks for the XOR constraint compiler."""

from itertools import product

from scale_constraints import build_constraints
from scale_grammar import Candidate, Component, structural_layer


def _mask_value(mask, observed):
    return (mask & observed).bit_count() & 1


def _observed_bits(candidate, initial, frames, interface):
    """Evaluate a candidate without using the compiler under test."""
    width = 7 if interface == "x" else 4
    states = list(initial)
    result = []
    merge = getattr(candidate, "merge", None)
    sink = getattr(candidate, "merge_sink", None)

    def value(source):
        if source[0] == "k":
            return clock
        return states[source[1]]

    for tick in range(frames):
        clock = candidate.clock_phase ^ (tick & 1)
        local = tuple(value(source) for source in candidate.ports)
        receipts = [candidate.law[value] for value in local]
        external = candidate.external
        if external is not None and (not external.window or tick < external.window):
            receipts[external.port] ^= (1 if external.gate == "open" else
                                         clock ^ int(external.gate == "not_k"))
        result.extend((clock, *receipts, *(local if interface == "x" else ())))
        updates = []
        for index, component in enumerate(candidate.components):
            if merge is not None and index == sink:
                local_value = value(merge[0]) ^ value(merge[1])
            else:
                local_value = value(component.source)
            updates.append(candidate.law[local_value])
        states = updates
    return result


def _candidate(law, phase, ports, components, merge, sink):
    return Candidate(law, phase, tuple(("k",) if value == "k" else ("state", value) for value in ports),
                     tuple(Component(("k",) if value == "k" else ("state", value)) for value in components),
                     None, merge, sink)


def _check(candidate, frames, interface):
    equations, initial_masks = build_constraints(candidate, frames, interface)
    for assignment in product((0, 1), repeat=len(candidate.components)):
        bits = _observed_bits(candidate, assignment, frames, interface)
        observed = 1
        for index, value in enumerate(bits, 1):
            observed |= value << index
        expected = all(not _mask_value(mask, observed) for mask in equations)
        recovered = tuple(_mask_value(mask, observed) for mask in initial_masks)
        actual = tuple(_observed_bits(candidate, recovered, frames, interface)) == tuple(bits)
        assert expected and actual, (candidate, frames, interface, assignment, equations, initial_masks)


def test_unary_compatibility():
    for candidate in structural_layer("ordinary", 2):
        for frames in (3, 4):
            _check(candidate, frames, "passive")


def test_xor_algebra():
    candidates = (
        _candidate((0, 1), 0, ("k", "k", "k"), (0, "k"), (("state", 0), ("state", 1)), 0),
        _candidate((1, 0), 1, (0, 1, "k"), ("k", "k"), (("state", 0), ("k",)), 1),
        _candidate((0, 0), 0, (0, 1, "k"), (0, 1), (("state", 0), ("state", 1)), 0),
    )
    for candidate in candidates:
        for frames in (3, 4):
            _check(candidate, frames, "passive")
            _check(candidate, frames, "x")


if __name__ == "__main__":
    test_unary_compatibility()
    test_xor_algebra()
    print("scale constraint algebra checks passed")
