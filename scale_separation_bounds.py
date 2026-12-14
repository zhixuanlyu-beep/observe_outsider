"""State and frozen-cell lower bounds for affine passive circuits over GF(2)."""


def _hankel_rank(bits):
    if not bits:
        return 0
    rows = (len(bits) + 1) // 2
    columns = len(bits) + 1 - rows
    basis = {}
    for start in range(rows):
        vector = sum(bit << column for column, bit in enumerate(bits[start:start + columns]))
        while vector:
            pivot = vector.bit_length() - 1
            if pivot not in basis:
                basis[pivot] = vector
                break
            vector ^= basis[pivot]
    return len(basis)


def affine_certificate(history):
    """Bound the evolving state after period-two clock and constants cancel."""
    if not history:
        raise ValueError("a passive prefix must contain a frame")
    phase = history[0][0]
    for tick, row in enumerate(history):
        if len(row) != 4 or any(bit not in (0, 1) for bit in row) or row[0] != (phase ^ (tick & 1)):
            raise ValueError("a passive prefix needs an alternating clock and three binary receipts")

    lanes = []
    for channel in range(1, 4):
        difference = [later[channel] ^ earlier[channel] for earlier, later in zip(history, history[2:])]
        onset = next((index for index, bit in enumerate(difference, 1) if bit), None)
        lanes.append({"port": channel - 1, "two_step_difference": difference, "first_one_at": onset,
                      "hankel_rank": _hankel_rank(difference)})
    delay = max(lane["first_one_at"] or 0 for lane in lanes)
    rank = max(lane["hankel_rank"] for lane in lanes)
    return {"delay_state_bits_lower": delay, "hankel_state_bits_lower": rank,
            "state_bits_lower": max(delay, rank), "lanes": lanes}


def frozen_cell_floor(n, frames):
    """Price n required states and any fixed XOR network in the frozen compiler.

    Each optional XOR adds ten gate cells and two net signal takes. Even
    in the terminal frame, it can reduce the wiring deficit by at most two.
    The no-XOR allocation and wiring lower bound thus apply to every layer.
    """
    if n < 0 or frames < 1:
        raise ValueError("a cell floor needs nonnegative state and a positive frame count")
    mandatory = (n + 1) * (3 + 8 * (frames - 1)) + 40 * frames
    return mandatory + 4 * (frames - 1) + abs(3 - n)
