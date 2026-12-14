"""Independent exhaustive checks for one-clamp-per-period switch schedules.

The model is deliberately small.  At time ``t`` the observer clamps phase
``word[t]``.  Its receipt is the sparse phase action plus a calibration that
is initially arbitrary and changes at most ``switches`` times.  This module
enumerates the action supports and calibrations without importing the main
project, so its distances can serve as an independent check.
"""

from __future__ import annotations

import json
from functools import lru_cache
from itertools import combinations, permutations, product


@lru_cache(maxsize=None)
def _calibrations(length: int, switches: int) -> tuple[tuple[int, ...], ...]:
    """Return every binary calibration with at most ``switches`` changes."""
    if length < 0:
        raise ValueError("length must be nonnegative")
    if switches < 0:
        raise ValueError("switch allowance must be nonnegative")

    results: list[tuple[int, ...]] = []

    def extend(prefix: tuple[int, ...], changes: int) -> None:
        if len(prefix) == length:
            results.append(prefix)
            return
        if not prefix:
            extend((0,), 0)
            extend((1,), 0)
            return

        extend(prefix + (prefix[-1],), changes)
        if changes < switches:
            extend(prefix + (prefix[-1] ^ 1,), changes + 1)

    extend((), 0)
    return tuple(results)


@lru_cache(maxsize=None)
def _supports(size: int, sparsity: int) -> tuple[frozenset[int], ...]:
    return tuple(
        frozenset(phases)
        for weight in range(sparsity + 1)
        for phases in combinations(range(size), weight)
    )


def _validate(word: tuple[int, ...], size: int, sparsity: int, switches: int) -> None:
    if not isinstance(size, int) or size < 1:
        raise ValueError("size must be a positive integer")
    if not isinstance(sparsity, int) or not 0 <= sparsity <= size:
        raise ValueError("sparsity must be an integer between zero and size")
    if not isinstance(switches, int) or switches < 0:
        raise ValueError("switches must be a nonnegative integer")
    if any(not isinstance(phase, int) or not 0 <= phase < size for phase in word):
        raise ValueError("every schedule entry must be a phase index")


def _observation_masks(
    word: tuple[int, ...], size: int, sparsity: int, switches: int
) -> list[set[int]]:
    """Enumerate all receipt words for each admissible action support."""
    calibrations = _calibrations(len(word), switches)
    action_masks: list[set[int]] = []
    for support in _supports(size, sparsity):
        masks: set[int] = set()
        for calibration in calibrations:
            mask = 0
            for time, phase in enumerate(word):
                bit = int(phase in support) ^ calibration[time]
                mask |= bit << time
            masks.add(mask)
        action_masks.append(masks)
    return action_masks


def exhaustive_distance(word: tuple[int, ...], size: int, sparsity: int, switches: int) -> int:
    """Return the minimum distance between distinct sparse-action worlds.

    For each admissible support, all calibrations with at most ``switches``
    changes are enumerated.  For two different supports, the distance is the
    minimum Hamming distance between their complete receipt words, jointly
    minimizing over both unknown calibrations.  If fewer than two supports are
    admissible, no two distinct worlds exist and ``ValueError`` is raised.
    """
    word = tuple(word)
    _validate(word, size, sparsity, switches)
    observations = _observation_masks(word, size, sparsity, switches)
    if len(observations) < 2:
        raise ValueError("at least two action supports are required")

    distance = len(word)
    for left in range(len(observations)):
        for right in range(left + 1, len(observations)):
            pair_distance = min(
                (first ^ second).bit_count()
                for first in observations[left]
                for second in observations[right]
            )
            distance = min(distance, pair_distance)
    return distance


@lru_cache(maxsize=None)
def _phase_permutations(size: int) -> tuple[tuple[int, ...], ...]:
    return tuple(permutations(range(size)))


def _relabelled_orbits(word: tuple[int, ...], size: int) -> set[tuple[int, ...]]:
    return {
        tuple(permutation[phase] for phase in word)
        for permutation in _phase_permutations(size)
    }


def _search_plans(
    size: int, length: int, sparsity: int, switches: int, *, phase_orbits: bool = False
) -> dict[str, object]:
    """Search all plans, optionally quotienting by phase relabelling."""
    total = size**length
    orbit_sizes: dict[tuple[int, ...], int] = {}
    candidates = product(range(size), repeat=length)
    if phase_orbits:
        for word in candidates:
            orbit = _relabelled_orbits(word, size)
            canonical = min(orbit)
            orbit_sizes[canonical] = len(orbit)
        total = sum(orbit_sizes.values())
        if total != size**length:
            raise ArithmeticError("phase relabelling did not partition the plans")
        candidates = orbit_sizes

    best = -1
    optimum_count = 0
    optimum_orbits = 0
    example = None
    for word in candidates:
        distance = exhaustive_distance(word, size, sparsity, switches)
        weight = orbit_sizes.get(word, 1)
        if distance > best:
            best = distance
            optimum_count = weight
            optimum_orbits = 1
            example = word
        elif distance == best:
            optimum_count += weight
            optimum_orbits += 1

    if example is None:
        raise ArithmeticError("an exhaustive search did not find a plan")
    result = {
        "optimum_distance": best,
        "optimal_plans": optimum_count,
        "total_plans": total,
        "optimal_example": list(example),
        "method": "all plans enumerated modulo phase relabelling" if phase_orbits else "all phase-labelled plans enumerated",
    }
    if phase_orbits:
        result["optimal_orbits"] = optimum_orbits
        result["orbits_checked"] = len(orbit_sizes)
    return result


def adaptive_optimum(size: int, sparsity: int) -> int:
    """Solve the one-switch game by backward induction on all possible beliefs."""
    _validate((), size, sparsity, 1)
    if sparsity == 0:
        return 0
    if 2 * sparsity >= size:
        raise ValueError("complementary actions are indistinguishable")

    actions = _supports(size, sparsity)
    full = (1 << len(actions)) - 1
    masks = [sum(1 << i for i, support in enumerate(actions) if phase in support)
             for phase in range(size)]

    # Four support sets, keyed by current bias and whether a change is left.
    # Before the first response either bias is allowed with a change left.
    initial = (full, full, 0, 0)

    def identified(state):
        a, b, c, d = state
        return (a | b | c | d).bit_count() <= 1

    @lru_cache(maxsize=None)
    def wins(state, depth):
        if identified(state):
            return True
        if depth == 0:
            return False
        free0, free1, spent0, spent1 = state
        # A free trajectory can stay at its level or spend its switch now.
        spent0 |= free1
        spent1 |= free0
        for mask in masks:
            for match in (mask, full ^ mask):
                other = full ^ match
                child = (free0 & match, free1 & other, spent0 & match, spent1 & other)
                if not wins(child, depth - 1):
                    break
            else:
                return True
        return False

    # Two full sweeps are a finite search horizon. Try all smaller depths.
    for depth in range(2 * size + 1):
        if wins(initial, depth):
            wins.cache_clear()
            return depth
    raise ArithmeticError("one-switch game exceeded two sweeps")


def run_oracle() -> dict[str, object]:
    """Run the requested small exhaustive searches and return JSON data."""
    d3 = {
        str(length): _search_plans(3, length, 1, 1)
        for length in (5, 6)
    }
    d4 = {
        str(length): _search_plans(4, length, 1, 1, phase_orbits=True)
        for length in (7, 8)
    }
    return {
        "model": "receipt = action[clamped phase] XOR calibration[time]",
        "distance": "minimum Hamming distance between distinct action-support worlds",
        "D=3,s=1,r=1": d3,
        "D=4,s=1,r=1": d4,
    }


if __name__ == "__main__":
    print(json.dumps(run_oracle(), indent=2, sort_keys=True))
