"""Exact GF(2) realization from finite visible inputs and receipt observations."""


def _insert(basis, word, relation):
    """Insert a row with provenance, or return its dependency."""
    while word:
        pivot = word.bit_length() - 1
        if pivot not in basis:
            basis[pivot] = word, relation
            return None
        value, used = basis[pivot]
        word ^= value
        relation ^= used
    return relation


def _pack(rows, width):
    return [sum(row[lane] << t for t, row in enumerate(rows)) for lane in range(width)]


def synthesize_visible(inputs, receipts):
    """Return a minimum realization as coefficient relations and state chains.

    One row per frame, even if no input channels are visible. Supply a column
    of ones when affine offsets are free. Relation masks interleave input and
    receipt channels within each time offset, with the oldest offset first.
    """
    if not receipts or not receipts[0] or len(inputs) != len(receipts):
        raise ValueError("need equally long input and receipt histories, and at least one receipt")
    m, p = len(inputs[0]), len(receipts[0])
    for rows, width in ((inputs, m), (receipts, p)):
        if any(len(row) != width or any(bit not in (0, 1) for bit in row) for row in rows):
            raise ValueError("history rows must be binary and have fixed width")

    words = _pack(inputs, m) + _pack(receipts, p)
    frames, width = len(receipts), m + p
    leading_basis = {}
    relations = []
    increments = []
    for depth in range(frames + 1):
        basis = {}
        block = (1 << (frames - depth)) - 1
        # The final output block is last. Its rank increments are the lower certificate.
        for offset in range(depth + 1):
            for lane in range(width if offset < depth else m):
                _insert(basis, (words[lane] >> offset) & block, 1 << (offset * width + lane))

        gain = 0
        for lane in range(p):
            last = depth * width + m
            dependency = _insert(basis, (words[m + lane] >> depth) & block, 1 << (last + lane))
            if dependency is None:
                gain += 1
            elif _insert(leading_basis, dependency >> last, 0) is None:
                relations.append({"depth": depth, "mask": dependency})
        increments.append(gain)
        if not gain:
            break

    return {"state_bits": sum(relation["depth"] for relation in relations), "rank_increments": increments,
            "relations": relations}


def realize_visible(inputs, receipts, witness):
    """Return initial state and transition/output masks, input coordinates first."""
    m, p = len(inputs[0]), len(receipts[0])
    width = m + p
    input_mask = (1 << m) - 1
    joined = [sum(value << i for i, value in enumerate((*u, *y))) for u, y in zip(inputs, receipts, strict=True)]
    chains = []
    leading = {}
    initial = []
    raw_outputs = []
    for index, relation in enumerate(witness["relations"]):
        depth, mask = relation["depth"], relation["mask"]
        taps = [(mask >> (j * width)) & ((1 << width) - 1) for j in range(depth + 1)]
        if _insert(leading, taps[-1] >> m, 1 << index) is not None:
            raise ValueError("dependent leading output rows")
        start = len(initial)
        for j in range(1, depth + 1):
            initial.append(sum((taps[l] & joined[l - j]).bit_count() for l in range(j, depth + 1)) % 2)
        last_stage = (1 << (m + start + depth - 1)) if depth else 0
        raw_outputs.append((taps[-1] & input_mask) | last_stage)
        chains.append((start, taps[:-1]))

    if len(leading) != p:
        raise ValueError("leading rows do not determine all receipts")

    outputs = []
    for lane in range(p):
        mask, support = 1 << lane, 0
        while mask:
            value, used = leading[mask.bit_length() - 1]
            mask ^= value
            support ^= used
        output = 0
        for i, raw in enumerate(raw_outputs):
            if support & (1 << i):
                output ^= raw
        outputs.append(output)

    updates = []
    for start, taps in chains:
        for j, tap in enumerate(taps):
            update = tap & input_mask
            if j:
                update ^= 1 << (m + start + j - 1)
            for lane, output in enumerate(outputs):
                if tap & (1 << (m + lane)):
                    update ^= output
            updates.append(update)
    return {"initial": initial, "updates": updates, "outputs": outputs}


def replay_visible(inputs, realization):
    """Predict using fixed transition masks and only the visible input stream."""
    state = realization["initial"]
    for row in inputs:
        vector = sum(bit << i for i, bit in enumerate((*row, *state)))
        yield tuple((mask & vector).bit_count() % 2 for mask in realization["outputs"])
        state = [(mask & vector).bit_count() % 2 for mask in realization["updates"]]


def phase_profile(period, frames, visible_phases, receipt_phases, *, constant):
    """Compute exact phase-indicator ranks from residues, without elimination."""
    if period < 1 or frames < 1 or not receipt_phases:
        raise ValueError("need a positive period and frame count, and receipt phases")
    if any(not 0 <= phase < period for phase in (*visible_phases, *receipt_phases)):
        raise ValueError("phase must be a residue modulo the period")

    def rank(residues, columns):
        count = sum(phase < columns for phase in residues)
        return count + int(constant and count < columns)

    gains = []
    before = set()
    for depth in range(frames + 1):
        columns = min(period, frames - depth)
        before.update((phase - depth) % period for phase in visible_phases)
        after = before | {(phase - depth) % period for phase in receipt_phases}
        gain = rank(after, columns) - rank(before, columns)
        gains.append(gain)
        if not gain:
            break
        before = after
    return gains


def settled_phase_cost(period, visible_phases, receipt_phases, *, constant):
    """Return the state cost for phase traces of length at least 2*period - 1."""
    visible, receipts = set(visible_phases), set(receipt_phases)
    phases = sorted(visible | receipts)
    preceding = [phases[-1] - period, *phases[:-1]]
    gaps = {phase: phase - before for phase, before in zip(phases, preceding, strict=True)}
    largest = max(gaps.values())
    hidden = receipts - visible
    return sum(gaps[phase] for phase in hidden) - int(constant and any(gaps[phase] == largest for phase in hidden))
