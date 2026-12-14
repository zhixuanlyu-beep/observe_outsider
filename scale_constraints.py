"""Compile ordinary wiring into triangular GF(2) observation equations."""


def _compile(candidate, frames, interface):
    """Build raw observation rows and free initial-state columns."""
    width = 7 if interface == "x" else 4
    first_unknown = frames * width + 1
    count = len(candidate.components)
    states = [1 << (first_unknown + n) for n in range(count)]
    low, high = candidate.law
    varying = low ^ high
    external = candidate.external
    equations = [2 ^ candidate.clock_phase]

    def source_index(source):
        return -1 if source[0] == "k" else source[1]

    ports = tuple(map(source_index, candidate.ports))
    predecessors = tuple(source_index(component.source) for component in candidate.components)
    merge = None if candidate.merge is None else tuple(map(source_index, candidate.merge))

    def update(value):
        return (value if varying else 0) ^ low

    for tick in range(frames):
        offset = tick * width + 1
        clock = 2 ^ (tick % 2)
        if tick:
            equations.append((1 << offset) ^ clock)
        signals = (*states, clock)
        local = [signals[index] for index in ports]
        receipts = [update(value) for value in local]
        if external is not None and (not external.window or tick < external.window):
            flip = 1 if external.gate == "open" else clock ^ int(external.gate == "not_k")
            receipts[external.port] ^= flip
        predicted = (*receipts, *local) if interface == "x" else receipts
        for position, expression in enumerate(predicted, 1):
            equations.append(expression ^ (1 << (offset + position)))
        if tick + 1 < frames:
            inputs = [signals[index] for index in predecessors]
            if merge is not None:
                left, right = merge
                inputs[candidate.merge_sink] = signals[left] ^ signals[right]
            states = [update(value) for value in inputs]
    return equations, first_unknown, count


def build_constraints(candidate, frames, interface):
    """Return triangular observation equations and one recovered initial state.

    Mask bit zero is the affine constant. Mask bit j+1 names an observed wire.
    Each returned observation row has a distinct highest wire, so the native
    observer can enumerate its address and evaluate it with ordinary parities.
    Initial-state masks are expressed solely in observed wires. Nonpivot initial
    bits are fixed to zero, which is compatible with every pure observation
    equation because those bits are unconstrained.
    """
    raw, first_unknown, count = _compile(candidate, frames, interface)
    merged = candidate.merge is not None
    if not merged:
        # An observation involves at most one unknown in the unary grammar.
        # Preserve the frozen archive's row order and recovery expressions.
        recovered = [None] * count
        equations = []
        for equation in raw:
            unknown = equation >> first_unknown
            if unknown:
                slot = unknown.bit_length() - 1
                equation ^= 1 << (first_unknown + slot)
                if recovered[slot] is None:
                    recovered[slot] = equation
                    continue
                equation ^= recovered[slot]
            equations.append(equation)
        return tuple(equations), tuple(mask or 0 for mask in recovered)

    # Eliminate only the initial columns. Observation wires remain untouched,
    # so each pure observation row still has its wire pivot. Initial pivot rows
    # are solved afterward with nonpivot initial bits fixed to zero.
    pivots = {}
    observations = []
    for equation in raw:
        while equation >> first_unknown:
            pivot = (equation >> first_unknown).bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = equation
                break
            equation ^= pivots[pivot]
        else:
            observations.append(equation)

    # Solve pivot initial rows low-to-high. Each row has only lower initial
    # columns to its right, which already have masks. Nonpivot initial bits are
    # fixed at zero. The masks are parity expressions over observed wires.
    initial = [0] * count
    for column in range(count):
        row = pivots.get(column)
        if row is None:
            continue
        wire_part = row & ((1 << first_unknown) - 1)
        lower = (row >> first_unknown) & ((1 << column) - 1)
        mask = wire_part
        while lower:
            bit = lower & -lower
            mask ^= initial[bit.bit_length() - 1]
            lower ^= bit
        initial[column] = mask
    return tuple(observations), tuple(initial)
