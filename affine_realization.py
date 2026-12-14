"""Construct and certify minimum affine state with a supplied alternating clock."""


def _parity(value):
    return value.bit_count() & 1


def _equations(sequence, order):
    """Return coefficient masks and right hand sides for a common recurrence."""
    return [(sum(sequence[t + index][lane] << index for index in range(order)), sequence[t + order][lane])
            for t in range(len(sequence) - order) for lane in range(len(sequence[t]))]


def _solve(equations):
    """Return a solution mask or the row indices of an inconsistent XOR sum."""
    basis = {}
    for index, (mask, rhs) in enumerate(equations):
        sources = 1 << index
        while mask:
            pivot = mask.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = mask, rhs, sources
                break
            known, value, support = basis[pivot]
            mask ^= known
            rhs ^= value
            sources ^= support
        else:
            if rhs:
                return None, [row for row in range(sources.bit_length()) if (sources >> row) & 1]
    solution = 0
    for pivot, (mask, rhs, _) in sorted(basis.items()):
        solution |= (rhs ^ _parity(mask & solution)) << pivot
    return solution, None


def synthesize_cyclic(receipts, clock_polynomial):
    """Find the exact minimum for a supplied cyclic clock in its Krylov basis.

    The clock polynomial is a packed binary coefficient mask, highest bit first
    in degree. The first d clock vectors are the unit basis. A lower certificate
    refutes the order below the witness by an XOR of equations equal to 0 = 1.
    """
    if type(clock_polynomial) is not int or clock_polynomial < 2:
        raise ValueError("the clock polynomial must be monic and of positive degree")
    if not receipts or not receipts[0]:
        raise ValueError("need at least one frame and one receipt channel")
    width = len(receipts[0])
    if any(len(row) != width or any(bit not in (0, 1) for bit in row) for row in receipts):
        raise ValueError("receipt rows must have the same positive binary width")

    d = clock_polynomial.bit_length() - 1
    taps = [i for i in range(d + 1) if clock_polynomial & (1 << i)]
    difference = [tuple(sum(receipts[t + i][lane] for i in taps) % 2 for lane in range(width))
                  for t in range(len(receipts) - d)]
    low, high = 0, len(difference)
    while low < high:
        order = (low + high) // 2
        coefficients, _ = _solve(_equations(difference, order))
        if coefficients is None:
            low = order + 1
        else:
            high = order
    n = low
    coefficients, _ = _solve(_equations(difference, n))
    obstruction = None
    if n:
        _, obstruction = _solve(_equations(difference, n - 1))
    output = [sum(difference[t][lane] << t for t in range(n)) for lane in range(width)]
    return {"state_bits": n, "recurrence": coefficients, "lower_obstruction": obstruction,
            "output_masks": output, "clock_polynomial": clock_polynomial,
            "feedthrough_masks": [sum(row[lane] << t for t, row in enumerate(receipts[:d])) for lane in range(width)]}


def synthesize(receipts):
    """Specialize to the alternating clock with its first bit normalized to zero."""
    witness = synthesize_cyclic(receipts, 0b101)
    bias = witness.pop("feedthrough_masks")
    witness.pop("clock_polynomial")
    constant = list(receipts[0])
    at_one = [value >> 1 for value in bias] if len(receipts) > 1 else constant
    return {**witness, "constant_output": constant,
            "clock_output": [a ^ b for a, b in zip(constant, at_one, strict=True)]}


def simulate(witness, frames):
    """Replay the companion realization with zero initial state."""
    n = witness["state_bits"]
    state = 0
    for t in range(frames):
        clock = t % 2
        yield tuple(_parity(mask & state) ^ const ^ (clock & slope) for mask, const, slope in zip(
            witness["output_masks"], witness["constant_output"], witness["clock_output"], strict=True))
        if n:
            top = state >> (n - 1)
            state = ((state << 1) & ((1 << n) - 1)) ^ (top * witness["recurrence"]) ^ clock
