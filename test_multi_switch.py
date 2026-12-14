"""Boundary checks for the adaptive comparison walk."""

import json
from functools import lru_cache
from io import StringIO
from itertools import chain, combinations
from random import Random
import unittest

from multi_switch import design, feasible_labels, walk_periods, walk_probe
from run_multi_switch import sample_case
from switch_session import session
from walk_trees import tree_labels, tree_parents


def singleton_game(size, switches, flips, deadline):
    """Solve the raw-answer game at L-1 and L without using the walk design."""
    # Each state stores the least flips for each switch allowance and final
    # level, truncated at 'dead'. Compile reachable states to integer IDs.
    dead = flips + 1
    states = [(dead,) * (2 * (switches + 1)), (0,) * (2 * (switches + 1))]
    ids = {state: i for i, state in enumerate(states)}
    transitions = []
    while len(transitions) < len(states):
        costs = states[len(transitions)]
        pair = []
        for bit in (0, 1):
            child = []
            for i, stay in enumerate(costs):
                change = costs[(i - 2) ^ 1] if i >= 2 else dead
                child.append(min(dead, min(stay, change) + ((i % 2) != bit)))
            key = tuple(child)
            if key not in ids:
                ids[key] = len(states)
                states.append(key)
            pair.append(ids[key])
        transitions.append(pair)

    # Each possible residual suffix of one action maps to a distinct reply
    # suffix even with feedback. Different actions require disjoint suffixes.
    counts = [[int(i != 0) for i in range(len(states))]]
    for _ in range(deadline):
        before = counts[-1]
        counts.append([before[a] + before[b] for a, b in transitions])
    opposite = [ids[tuple(row[i ^ 1] for i in range(len(row)))] for row in states]

    @lru_cache(maxsize=None)
    def wins(empty, singles, left):
        if bool(empty) + len(singles) <= 1:
            return True
        if counts[left][empty] + sum(counts[left][s] for s in singles) > 1 << left:
            return False
        choices = []
        # Dead singletons can be omitted from the state, but their phases
        # remain available as a common reference. Include that query once.
        for i in range(len(singles) + int(len(singles) < size)):
            if 0 < i < len(singles) and singles[i] == singles[i - 1]:
                continue
            branches = []
            for bit in (0, 1):
                child = [transitions[s][bit ^ (i == j)] for j, s in enumerate(singles)]
                zero = transitions[empty][bit]
                if opposite[zero] < zero:
                    zero = opposite[zero]
                    child = [opposite[x] for x in child]
                ordered = tuple(sorted(x for x in child if x))
                weight = counts[left - 1][zero] + sum(counts[left - 1][s] for s in ordered)
                branches.append((weight, zero, ordered))
            # Search balanced queries first, harder response first.
            choices.append(sorted(branches, reverse=True))
        return any(all(wins(z, child, left - 1) for _, z, child in branches)
                   for branches in sorted(choices))

    result = tuple(wins(1, (1,) * size, t) for t in (deadline - 1, deadline))
    wins.cache_clear()
    return result


class WalkTests(unittest.TestCase):
    def test_mixed_minimax(self):
        for n, r, deadline in ((5, 1, 14), (6, 1, 16), (7, 1, 18), (7, 2, 25), (7, 3, 28)):
            with self.subTest(size=n, switches=r):
                self.assertEqual(singleton_game(n, r, 1, deadline), (False, True))
                self.assertEqual(walk_periods(n, 1, r, flips=1), deadline)

    def test_continuation_lemma(self):
        # Enumerate actual calibrations and flips, independent of the game.
        for r in range(1, 8):
            for e in range(4):
                n = r + 2 * e + 1
                reachable = set()
                flips = [sum(1 << p for p in indices)
                         for k in range(e + 1) for indices in combinations(range(n), k)]
                for k in range(r + 1):
                    for changes in combinations(range(n), k):
                        level = word = 0
                        for p in range(n):
                            level ^= p in changes
                            word |= level << p
                        reachable.update(word ^ errors for errors in flips)
                missing = set(range(1 << n)) - reachable
                alternating = sum(1 << i for i in range(0, n, 2))
                if r >= 2 or not e:
                    self.assertEqual(missing, {alternating})
                else:
                    self.assertGreater(len(missing), 1)
                    self.assertIn(alternating, missing)
                if (r, e) == (1, 1):
                    self.assertEqual(missing, {0b0011, 0b0101})

    def test_tree_packings(self):
        for size in range(5, 42):
            for r in range(2, size - 1):
                width = r // 2 + 1
                if size < 2 * width + 1:
                    continue
                tour, _ = design(size, r)
                unused = {tuple(sorted(edge)) for edge in zip(tour, tour[1:])}
                for root, parent, order in tree_parents(size, width, steps_13=(size >= 10 and r == 3)):
                    seen = {root}
                    for v in order:
                        self.assertIn(parent[v], seen)
                        self.assertNotIn(v, seen)
                        seen.add(v)
                        unused.remove(tuple(sorted((v, parent[v]))))
                    self.assertEqual(len(seen), size)
                self.assertEqual(len(unused), width)

    def test_no_clean_tree(self):
        # Every tree except the last has two false comparisons. The only
        # usable tree has one, and the decoder must find which edge it is.
        for size, width in ((7, 3), (64, 8), (257, 32)):
            switches = 2 * width - 1
            tour, _ = design(size, switches)
            original = tuple(int(i % 4 == 1) for i in range(size))
            errors = set()
            for root, parent, order in tree_parents(size, width):
                for v in order[:1 if root == width - 1 else 2]:
                    errors.add(tuple(sorted((parent[v], v))))
            self.assertEqual(len(errors), switches)
            edges = (tuple(sorted(pair)) for pair in zip(tour, tour[1:]))
            observed = {(a, b): original[a] ^ original[b] ^ ((a, b) in errors) for a, b in edges}
            candidates = tree_labels(size, switches, observed)
            self.assertEqual(candidates[original], 0)
            for word, remaining in candidates.items():
                actual = sum(word[a] ^ word[b] ^ bit for (a, b), bit in observed.items())
                self.assertEqual(actual, switches - remaining)

    def test_many_switches_and_substitutions(self):
        size, r, e = 1024, 15, 8
        deadline = walk_periods(size, 256, r, flips=e)
        self.assertEqual(deadline, 16417)
        changes = [i * deadline // (r + 1) for i in range(1, r + 1)]
        flips = [i * deadline // (e + 1) + 1 for i in range(1, e + 1)]
        result = sample_case(size, list(range(0, size, 4)), r, changes, flips)
        self.assertEqual(result["decoded"], result["action"])
        self.assertEqual(len(result["phases"]), 16385)

    def test_cuts_through_seventeen_phases(self):
        for size in range(5, 18):
            for switches in range(2, size - 1):
                width = switches // 2 + 1
                if size < 2 * width + 1:
                    continue
                tour, _ = design(size, switches)
                adj = [0] * size
                for a, b in zip(tour, tour[1:]):
                    adj[a] |= 1 << b
                    adj[b] |= 1 << a
                self.assertEqual({row.bit_count() for row in adj}, {2 * width})
                # Complement symmetry fixes the last vertex outside the cut.
                # Add a single vertex and remove twice its internal degree.
                cuts = [0] * (1 << (size - 1))
                for mask in range(1, len(cuts)):
                    v = (mask & -mask).bit_length() - 1
                    cuts[mask] = cuts[mask & (mask - 1)] + 2 * width - 2 * (mask & adj[v]).bit_count()
                    side = min(mask.bit_count(), size - mask.bit_count())
                    if side == 1:
                        self.assertEqual(cuts[mask], 2 * width)
                    else:
                        strict = side > 2 and (width >= 3 or (switches == 3 and size >= 10))
                        self.assertGreaterEqual(cuts[mask], 4 * width - 2 + 2 * strict)

    def test_winding_alias(self):
        # Edges incident on a seam in the squared cycle. Local checks
        # are all even, yet there are five distinct relative explanations.
        tour, checks = design(5, 3)
        observed = {tuple(sorted(pair)): int(i in (0, 5, 7))
                    for i, pair in enumerate(zip(tour, tour[1:]))}
        self.assertEqual([sum(observed[e] for e in check) % 2 for check in checks], [0] * 5 + [1])
        labels = feasible_labels(5, 3, observed, checks)
        self.assertEqual(tree_labels(5, 3, observed), labels)
        self.assertEqual(len(labels), 5)
        self.assertEqual(set(labels.values()), {0})
        self.assertEqual(sample_case(5, [], 3, [1, 6, 8])["decoded"], [])

    def test_outside_theorem(self):
        with self.assertRaises(ValueError):
            walk_periods(3, 1, 2)
        with self.assertRaises(ValueError):
            walk_probe(16, 1, 3, lambda v: None, erasures=2)
        with self.assertRaises(ValueError):
            walk_probe(8, 1, 2, lambda v: int(v in (0, 1)))

    def test_switch_with_raw_noise(self):
        for flip in range(11):
            for erase in range(11):
                if erase == flip:
                    continue
                case = sample_case(8, [1, 4], 1, [4], [flip], [erase])
                self.assertLessEqual(len(case["receipts"]), case["deadline"])

    def test_mixed_tail(self):
        for size in range(5, 11):
            deadline = 2 * size + 4
            worst = 0
            for change in range(1, deadline + 1):
                for flip in range(-1, deadline):
                    plan = []

                    def read(v):
                        p = len(plan)
                        plan.append(v)
                        return int(v in (0, 1)) ^ (p >= change) ^ (p == flip)

                    self.assertEqual(walk_probe(size, 2, 1, read, flips=1), [0, 1])
                    worst = max(worst, len(plan))
            self.assertEqual(worst, deadline)

    def test_longer_mixed_patterns(self):
        for flips in (2, 3, 4):
            size = 2 * flips + 3
            prefix = size * (flips + 1) + 1
            for change in (1, 2, prefix - 1):
                for start in (0, 1):
                    changes = [prefix + start + 2 * i for i in range(flips)]
                    case = sample_case(size, [0, 2], 1, [change], changes)
                    self.assertEqual(case["decoded"], [0, 2])

    def test_active_session(self):
        case = sample_case(16, [0, 2], 3, [32, 34, 35])
        source = StringIO("".join(json.dumps({"period": i, "phase": v, "bit": bit}) + "\n"
                                  for i, (v, bit) in enumerate(zip(case["phases"], case["receipts"], strict=True))))
        output = StringIO()
        session("adaptive", 16, 2, 3, 0, 0, source, output)
        self.assertEqual(json.loads(output.getvalue().splitlines()[-1]),
                         {"action": [0, 2], "periods": 37, "erasures": 0})

    def test_every_small_transcript(self):
        # Test the raw callback path, including both initial levels and
        # changes after the controller has entered its adaptive tail.
        limit = walk_periods(5, 2, 2)
        for weight in range(3):
            for action in combinations(range(5), weight):
                for changes in chain.from_iterable(combinations(range(1, limit), n) for n in range(3)):
                    for initial in (0, 1):
                        plan = []

                        def read(v):
                            bit = initial ^ (v in action) ^ (sum(t <= len(plan) for t in changes) % 2)
                            plan.append(v)
                            return int(bit)

                        self.assertEqual(walk_probe(5, 2, 2, read), list(action))

    def test_larger_walks(self):
        rng = Random(3221)
        for r in range(2, 8):
            for size in (2 * (r // 2 + 1) + 1, 17, 64):
                s = (size - 1) // 2
                limit = walk_periods(size, s, r)
                action = sorted(rng.sample(range(size), s))
                changes = sorted(rng.sample(range(1, limit), r))
                self.assertEqual(sample_case(size, action, r, changes)["decoded"], action)


if __name__ == "__main__":
    unittest.main()
