"""One clamp per period in a single fibre with bounded calibration changes."""


def _check(size, sparsity, *budgets):
    if any(type(x) is not int or x < 0 for x in (size, sparsity, *budgets)):
        raise ValueError("dimensions and budgets must be nonnegative integers")
    if not 0 < 2 * sparsity < size:
        raise ValueError("require 0 < 2*sparsity < size")


def fixed_periods(size, sparsity, switches, flips=0, erasures=0):
    """Minimum length of a fixed plan for the given worst-case budgets."""
    _check(size, sparsity, switches, flips, erasures)
    return size * (switches + 2 * flips + erasures + 1)


def _min_errors(residual, switches):
    """Least substitutions needed to fit a binary step function, ignoring None."""
    # dp[b][j] ends at level b and uses at most j switches.
    dp = [[0] * (switches + 1) for _ in range(2)]
    for bit in residual:
        if bit is None:
            continue
        for j in range(switches, -1, -1):
            for b in (0, 1):
                if j:
                    dp[b][j] = min(dp[b][j], dp[1 - b][j - 1])
                dp[b][j] += bit != b
    return min(row[-1] for row in dp)


def decode_sweeps(receipts, size, sparsity, switches, flips=0, erasures=0):
    """Decode repeated 0,...,size-1 sweeps. Keep a None in each erased slot."""
    minimum = fixed_periods(size, sparsity, switches, flips, erasures)
    if len(receipts) < minimum or len(receipts) % size:
        raise ValueError("need enough complete sweeps")
    if any(bit not in (0, 1, None) for bit in receipts) or receipts.count(None) > erasures:
        raise ValueError("invalid samples or too many erasures")

    # A phase and the reference alternate. Never bridge a missing endpoint.
    different = set()
    for phase in range(1, size):
        last = None
        margin = 0
        for start in range(0, len(receipts), size):
            for bit in (receipts[start], receipts[start + phase]):
                if last is not None and bit is not None:
                    margin += 1 if last != bit else -1
                last = bit
        if margin == 0:
            raise ValueError("inconsistent relative votes")
        if margin > 0:
            different.add(phase)
    action = different if 2 * len(different) < size else set(range(size)) - different
    if len(action) > sparsity:
        raise ValueError("no sparse orientation")
    residual = (None if bit is None else bit ^ (i % size in action)
                for i, bit in enumerate(receipts))
    if _min_errors(residual, switches) > flips:
        raise ValueError("no calibration within the declared budgets")
    return sorted(action)


def adaptive_periods(size, sparsity, erasures=0):
    """Minimax length for at most one switch and flagged losses."""
    _check(size, sparsity, erasures)
    extra = 0
    while (1 << extra) < 2 * sparsity + extra + 1:
        extra += 1
    return size + extra + erasures


def one_switch_probe(size, sparsity, sample, erasures=0):
    """Call sample(phase) once per period. Retry None results within budget."""
    _check(size, sparsity, erasures)

    def read(phase):
        nonlocal erasures
        bit = sample(phase)
        while bit is None and erasures:
            erasures -= 1
            bit = sample(phase)
        if bit not in (0, 1):
            raise ValueError("one-switch probe requires binary samples")
        return bit

    sweep = [read(i) for i in range(size)]
    # If the switch followed j samples, complement those j bits to put
    # the sweep in its final polarity. j=size also represents no switch.
    weight = sum(sweep)
    candidates = []
    for j, bit in enumerate(sweep, 1):
        weight += 1 - 2 * bit
        if min(weight, size - weight) <= sparsity:
            candidates.append(j)
    if not candidates:
        raise ValueError("no sparse one-switch explanation")

    lo, hi = 0, len(candidates)
    live = candidates[-1] == size
    remaining = adaptive_periods(size, sparsity) - size
    while hi - lo > 1:
        if live:
            # The no-switch world can still change on any future question.
            # Reserve 'remaining' leaves on the matching branch for it.
            split = min(hi - 1, (1 << (remaining - 1)) - remaining)
            phase = candidates[split - 1] if split else 0
            if read(phase) != sweep[phase]:
                lo = split
                live = False
            else:
                del candidates[split:hi - 1]
                hi = split + 1
        else:
            mid = (lo + hi) // 2
            phase = candidates[mid - 1]
            if read(phase) != sweep[phase]:  # phase < j
                lo = mid
            else:
                hi = mid
        remaining -= 1
    for i in range(candidates[lo]):
        sweep[i] ^= 1
    polarity = int(2 * sum(sweep) > size)
    action = [i for i, bit in enumerate(sweep) if bit != polarity]
    if len(action) > sparsity:
        raise ValueError("no sparse one-switch explanation")
    return action
