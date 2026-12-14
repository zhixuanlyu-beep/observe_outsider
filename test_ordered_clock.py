"""Exact worst-case deadlines for the ordered phase clock.

The tests enumerate every finite belief reachable by the small adaptive
protocols.  A skipped slot advances the clock without changing a belief.
This gives a direct check of the elapsed-slot deadline, independent of the
query-count minimax searches in ``run_raw_probe``.
"""

from functools import lru_cache
from itertools import combinations
import unittest


def supports(phases, sparsity):
    """Return the bit masks of all actions with at most ``sparsity`` ones."""
    return tuple(
        sum(1 << phase for phase in selected)
        for weight in range(sparsity + 1)
        for selected in combinations(range(phases), weight)
    )


def fixed_plan_identifies(plan, phases, sparsity, flips, erasures):
    """Enumerate a fixed plan's complete observation sets.

    ``None`` entries in ``plan`` are skipped clock slots.  The calibration is
    one stable bit.  Every placement of at most the stated flips and erasures
    is included.  Two action supports identify correctly precisely when their
    observation sets are disjoint.
    """
    actions = supports(phases, sparsity)
    sampled = [(slot, phase) for slot, phase in enumerate(plan) if phase is not None]
    observations = {}
    for action in actions:
        readings = set()
        for calibration in (0, 1):
            clean = tuple((action >> phase & 1) ^ calibration for _, phase in sampled)
            for flip_count in range(flips + 1):
                for flipped in combinations(range(len(clean)), flip_count):
                    available = [index for index in range(len(clean)) if index not in flipped]
                    for erase_count in range(erasures + 1):
                        for erased in combinations(available, erase_count):
                            word = list(clean)
                            for index in flipped:
                                word[index] ^= 1
                            for index in erased:
                                word[index] = None
                            readings.add(tuple(word))
        observations[action] = readings

    for index, left in enumerate(actions):
        for right in actions[index + 1:]:
            if observations[left] & observations[right]:
                return False
    return True


def fixed_identifiable(length, phases, sparsity, flips, erasures):
    """Return the first working fixed plan of this clock length, if any."""
    for mask in range(1 << length):
        plan = tuple(slot % phases if mask >> slot & 1 else None for slot in range(length))
        if fixed_plan_identifies(plan, phases, sparsity, flips, erasures):
            return plan
    return None


def belief_deadline(phases, sparsity, flips, erasures, *, limit):
    """Return the exact adaptive deadline, or ``None`` through ``limit``.

    A world is an action support and an initial calibration bit.  A belief
    entry is the minimum number of flips used by that world.  The observed
    history fixes the global erasure count, so one shared erasure count is
    sufficient.
    """
    actions = supports(phases, sparsity)
    worlds = tuple((action_index, action, calibration)
                   for action_index, action in enumerate(actions)
                   for calibration in (0, 1))
    initial_belief = (0,) * len(worlds)

    @lru_cache(maxsize=None)
    def can_identify(remaining, phase, belief, erased):
        live = [index for index, used in enumerate(belief) if used <= flips]
        if len({worlds[index][0] for index in live}) <= 1:
            return True
        if not remaining:
            return False

        next_phase = (phase + 1) % phases
        if can_identify(remaining - 1, next_phase, belief, erased):
            return True
        if erased < erasures and not can_identify(
                remaining - 1, next_phase, belief, erased + 1):
            return False
        for outcome in (0, 1):
            following = tuple(
                min(flips + 1, used + (((action >> phase) & 1) ^ calibration != outcome))
                for used, (_, action, calibration) in zip(belief, worlds, strict=True)
            )
            if any(used <= flips for used in following) and not can_identify(
                    remaining - 1, next_phase, following, erased):
                return False
        return True

    for length in range(limit + 1):
        if can_identify(length, 0, initial_belief, 0):
            return length
    return None


class TestOrderedClockFixed(unittest.TestCase):
    """Exhaust fixed clock plans, including skipped slots."""

    def test_fixed_bound_and_predecessor(self):
        cases = (
            (3, 1, 0, 0),
            (3, 1, 1, 0),
            (3, 1, 0, 1),
            (3, 1, 1, 1),
            (4, 1, 0, 0),
            (4, 1, 1, 0),
            (4, 1, 0, 1),
        )
        for phases, sparsity, flips, erasures in cases:
            with self.subTest(phases=phases, flips=flips, erasures=erasures):
                deadline = phases * (2 * flips + erasures + 1)
                self.assertIsNotNone(fixed_identifiable(
                    deadline, phases, sparsity, flips, erasures))
                self.assertIsNone(fixed_identifiable(
                    deadline - 1, phases, sparsity, flips, erasures))

    def test_fixed_skip_changes_the_witness(self):
        phases, flips = 3, 1
        deadline = phases * (2 * flips + 1)
        self.assertIsNone(fixed_identifiable(deadline - 1, phases, 1, flips, 0))
        plan = fixed_identifiable(deadline, phases, 1, flips, 0)
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan), deadline)


class TestOrderedClockAdaptive(unittest.TestCase):
    """Exact adaptive minimax deadlines with one skipped-slot action."""

    def test_adaptive_bound_and_predecessor(self):
        cases = (
            (3, 1, 0, 0),
            (3, 1, 1, 0),
            (3, 1, 0, 1),
            (3, 1, 1, 1),
            (4, 1, 0, 0),
            (4, 1, 1, 0),
            (4, 1, 0, 1),
            (5, 1, 0, 0),
            (5, 1, 1, 0),
            (5, 1, 0, 1),
            (6, 1, 0, 0),
            (6, 1, 1, 0),
        )
        for phases, sparsity, flips, erasures in cases:
            with self.subTest(phases=phases, flips=flips, erasures=erasures):
                deadline = phases * (2 * flips + erasures + 1)
                self.assertEqual(
                    belief_deadline(phases, sparsity, flips, erasures, limit=deadline),
                    deadline,
                )
                self.assertIsNone(
                    belief_deadline(phases, sparsity, flips, erasures, limit=deadline - 1)
                )

    def test_larger_sparse_actions(self):
        cases = (
            (5, 2, 0, 0),
            (5, 2, 1, 0),
            (5, 2, 0, 1),
            (6, 2, 0, 0),
        )
        for phases, sparsity, flips, erasures in cases:
            with self.subTest(phases=phases, sparsity=sparsity, flips=flips, erasures=erasures):
                deadline = phases * (2 * flips + erasures + 1)
                self.assertEqual(
                    belief_deadline(phases, sparsity, flips, erasures, limit=deadline),
                    deadline,
                )
                self.assertIsNone(
                    belief_deadline(phases, sparsity, flips, erasures, limit=deadline - 1)
                )


if __name__ == "__main__":
    unittest.main()
