"""Exact small-instance minimax oracle for sparse actions with sticky flips.

At each period the observer chooses a phase and receives

    action[phase] XOR calibration[period].

The action is a fixed binary vector of weight at most ``sparsity``.  The
calibration is arbitrary initially and changes at most ``switches`` times.
There are no readout errors.  The observer adapts after every receipt.
"""

from __future__ import annotations

import time
from functools import lru_cache
from itertools import combinations


DEFAULT_TIME_LIMIT = 60.0
DEFAULT_MAX_BELIEFS = 1_000_000


def _validate(size: int, sparsity: int, switches: int) -> None:
    if not isinstance(size, int) or size < 1:
        raise ValueError("size must be a positive integer")
    if not isinstance(sparsity, int) or not 0 <= sparsity <= size:
        raise ValueError("sparsity must be an integer between zero and size")
    if not isinstance(switches, int) or switches < 0:
        raise ValueError("switches must be a nonnegative integer")


def _supports(size: int, sparsity: int) -> tuple[tuple[int, ...], ...]:
    return tuple(
        phases
        for weight in range(sparsity + 1)
        for phases in combinations(range(size), weight)
    )


def optimum(
    size: int,
    sparsity: int,
    switches: int,
    *,
    time_limit: float = DEFAULT_TIME_LIMIT,
    max_beliefs: int = DEFAULT_MAX_BELIEFS,
) -> int:
    """Return the exact worst-case number of adaptive queries.

    The initial calibration is unknown.  A first query can be fixed to phase
    zero, and its receipt can be fixed to zero: the opposite receipt is the
    global bit-complement of every candidate calibration and has the same
    minimax value.  Subsequent states are sets of possible worlds represented
    by bit masks.  A world records its action support, switches already used,
    and current calibration bit.

    The implementation explores the finite reachable belief graph and solves
    its alternating AND/OR game by retrograde layers.  It raises
    ``ArithmeticError`` when the requested instance cannot be identified with
    the stated resources.  A ``TimeoutError`` means the finite graph exceeded
    ``max_beliefs`` or the wall-clock budget.
    """
    _validate(size, sparsity, switches)
    if time_limit <= 0:
        raise ValueError("time_limit must be positive")
    if not isinstance(max_beliefs, int) or max_beliefs < 1:
        raise ValueError("max_beliefs must be a positive integer")
    deadline = time.monotonic() + time_limit
    supports = _supports(size, sparsity)
    if sparsity == 0 or len(supports) < 2:
        return 0

    support_count = len(supports)
    states_per_support = 2 * (switches + 1)
    world_count = support_count * states_per_support
    even_mask = sum(1 << world for world in range(0, world_count, 2))

    observation_masks = [[0, 0] for _ in range(size)]
    transition_masks = [0] * world_count
    for support_index, support in enumerate(supports):
        for used in range(switches + 1):
            for bias in (0, 1):
                world = support_index * states_per_support + 2 * used + bias
                transition_masks[world] = 1 << world
                if used < switches:
                    switched = support_index * states_per_support + 2 * (used + 1) + (bias ^ 1)
                    transition_masks[world] |= 1 << switched
                for phase in range(size):
                    receipt = int(phase in support) ^ bias
                    observation_masks[phase][receipt] |= 1 << world

    @lru_cache(maxsize=None)
    def calibration_successors(belief: int) -> int:
        possible = 0
        remaining = belief
        while remaining:
            lowest = remaining & -remaining
            world = lowest.bit_length() - 1
            possible |= transition_masks[world]
            remaining ^= lowest
        return possible

    @lru_cache(maxsize=None)
    def query(belief: int, phase: int) -> tuple[int, ...]:
        possible = calibration_successors(belief)
        outcomes = (
            possible & observation_masks[phase][receipt]
            for receipt in (0, 1)
        )
        nonempty = tuple(outcome for outcome in outcomes if outcome)
        if not nonempty:
            raise ArithmeticError("a query excluded both receipts")
        return tuple(sorted({complement_invariant(outcome) for outcome in nonempty}))

    def support_is_unique(belief: int) -> bool:
        if not belief:
            return False
        remaining = belief
        found_support = None
        while remaining:
            lowest = remaining & -remaining
            world = lowest.bit_length() - 1
            support = world // states_per_support
            if found_support is None:
                found_support = support
            elif found_support != support:
                return False
            remaining &= remaining - 1
        return True

    def complement_invariant(belief: int) -> int:
        """Normalize the global bias complement of a belief."""
        complement = ((belief & even_mask) << 1) | ((belief >> 1) & even_mask)
        return min(belief, complement)

    initial = 0
    for support_index, support in enumerate(supports):
        # The first observed receipt is normalized to zero.  Thus the initial
        # bias equals the action bit at phase zero, giving one initial world
        # per support.  The complementary receipt branch is isomorphic.
        world = support_index * states_per_support + int(0 in support)
        initial |= 1 << world
    initial = complement_invariant(initial)

    # The first query is already accounted for in ``initial``.  Enumerate the
    # finite graph reachable after that normalized receipt.
    reachable = {initial}
    pending = [initial]
    outcomes_of: dict[int, tuple[tuple[int, ...], ...]] = {}
    while pending:
        if len(reachable) > max_beliefs or time.monotonic() > deadline:
            raise TimeoutError("the reachable belief graph exceeded the configured search limit")
        belief = pending.pop()
        options = []
        for phase in range(size):
            outcomes = query(belief, phase)
            options.append(outcomes)
            for outcome in outcomes:
                if outcome not in reachable:
                    reachable.add(outcome)
                    pending.append(outcome)
        outcomes_of[belief] = tuple(options)

    solved = {belief for belief in reachable if support_is_unique(belief)}
    depth = 0
    while initial not in solved:
        if time.monotonic() > deadline:
            raise TimeoutError("minimax evaluation exceeded the configured search limit")
        newly_solved = {
            belief
            for belief in reachable - solved
            if any(all(outcome in solved for outcome in options) for options in outcomes_of[belief])
        }
        if not newly_solved:
            raise ArithmeticError("the sparse actions cannot be identified with the given switch budget")
        solved.update(newly_solved)
        depth += 1
    return 1 + depth


if __name__ == "__main__":
    import json
    import sys
    import time

    requested = [tuple(map(int, argument.split(","))) for argument in sys.argv[1:]]
    if not requested:
        requested = [(3, 1, 2), (4, 1, 2), (5, 1, 2), (6, 1, 2)]
    results = []
    for size, sparsity, switches in requested:
        started = time.perf_counter()
        value = optimum(size, sparsity, switches)
        results.append({
            "size": size,
            "sparsity": sparsity,
            "switches": switches,
            "optimum": value,
            "seconds": round(time.perf_counter() - started, 3),
        })
    print(json.dumps(results, indent=2))
