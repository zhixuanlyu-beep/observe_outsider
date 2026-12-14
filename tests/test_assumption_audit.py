"""Independent oracles for the assumption-removal pilot."""

from collections import Counter
from functools import lru_cache
from itertools import permutations, product
import json
import unittest

from assumption_audit import audit
from assumption_audit.__main__ import HERE, PREFIXES, observations, scores, summary


@lru_cache(maxsize=None)
def _all_tables(frame):
    """No splitting by k or quotienting slots: score all 16**n complete tables."""
    n = (len(frame) - 1) // 2
    slots = tuple(zip(frame[1:n + 1], frame[n + 1:]))
    choices = set(permutations(slots))
    return tuple(min(sum(r != ((table >> (frame[0] * 2 + x)) & 1)
                         for (r, x), table in zip(order, tables)) for order in choices)
                 for tables in product(range(16), repeat=n))


def _enumerate_assignments(history):
    """Exponential in frames, so use only on small synthetic tests."""
    n = (len(history[0]) - 1) // 2
    minimum = n
    for assignment in product(permutations(range(n)), repeat=len(history)):
        records = [set() for _ in range(n)]
        for row, order in zip(history, assignment):
            for i, index in enumerate(order):
                records[i].add((row[0], row[n + 1 + index], row[1 + index]))
        minimum = min(minimum, sum(len(records_i) > len({(k, x) for k, x, _ in records_i})
                                   for records_i in records))
    return minimum


class AssumptionAuditTests(unittest.TestCase):
    def check_worlds(self, history, result):
        witness = result["witness"]
        laws = witness["laws_kx"]
        n = len(laws)
        for world in witness["worlds"].values():
            cost = 0
            for frame, inputs, internal, external in zip(
                    history, witness["inputs"], world["internal"], world["external"], strict=True):
                self.assertTrue(all(i in world["apertures"] for i, bit in enumerate(external) if bit))
                outputs = [laws[i][2 * frame[0] + inputs[i]] ^ internal[i] ^ external[i]
                           for i in range(n)]
                cost += sum(i ^ e for i, e in zip(internal, external))
                if result["interface"] == "passive":
                    self.assertEqual(outputs, frame[1:])
                else:
                    predicted = list(zip(inputs, outputs))
                    actual = list(zip(frame[1 + n:], frame[1:1 + n]))
                    if result["interface"] == "anonymous":
                        self.assertCountEqual(predicted, actual)
                    else:
                        self.assertEqual(predicted, actual)
            self.assertEqual(cost, result["minimum_net_exceptions"])

    def test_same_observation_different_causes(self):
        # One port, identical visible k and x, opposite replies.
        rows = [[0, 0, 0], [0, 1, 0]]
        result = audit(rows, "bound")
        self.assertEqual(result["minimum_net_exceptions"], 1)
        self.assertEqual(result["forced_exception_ports"], [0])
        self.assertEqual(result["possible_active_external_counts"], [0, 1])
        self.assertEqual(result["possible_aperture_counts"], [0, 1])
        self.check_worlds(rows, result)
        # An omitted private state, initially 0 and toggled every frame,
        # explains the same data with no residual. No x observation also suffices.
        state = 0
        replies = []
        for _ in rows:
            replies.append(state)
            state ^= 1
        self.assertEqual(replies, [r for k, r, x in rows])
        self.assertEqual(audit([row[:2] for row in rows])["minimum_net_exceptions"], 0)

    def test_anonymous_swap_and_unavoidable_change(self):
        for before, after, expected in (([0, 1], [1, 0], 0), ([0, 0], [1, 1], 2)):
            rows = [[0, *bits, 0, 0] for bits in (before, after)]
            self.assertEqual(audit(rows, "bound")["forced_exception_ports"], [0, 1])
            report = audit(rows, "anonymous")
            self.assertEqual(report["minimum_net_exceptions"], expected)
            self.assertEqual(report["minimum_exception_ports"], expected)
            self.assertIsNone(report["forced_exception_ports"])
            self.check_worlds(rows, report)

    def test_missing_coverage_and_unknown_laws(self):
        self.assertEqual(audit([[1, 0, 1, 0, 0]], "bound")["minimum_net_exceptions"], 0)
        self.assertEqual(audit([[0, 0, 0], [1, 1, 0]], "bound")["minimum_net_exceptions"], 0)
        # Pairing x and r is retained: permuting r alone changes this record.
        rows = [[0, 0, 1, 0, 0], [0, 0, 0, 0, 1], [0, 0, 1, 0, 1]]
        permuted = [rows[0], rows[1], [0, 1, 0, 1, 0]]
        self.assertEqual(audit(rows, "anonymous"), audit(permuted, "anonymous"))
        changed = rows[:2] + [[0, 1, 0, 0, 1]]
        self.assertEqual(audit(rows, "anonymous")["minimum_net_exceptions"], 1)
        self.assertEqual(audit(changed, "anonymous")["minimum_net_exceptions"], 0)

    def test_distinct_minima_can_require_different_witnesses(self):
        rows = [[0, 0, 0, 0, 0], [0, 0, 1, 0, 0], [0, 0, 1, 0, 0], [0, 0, 0, 0, 1],
                [0, 0, 0, 1, 1], [0, 0, 1, 1, 1], [0, 0, 1, 1, 1]]
        answer = audit(rows, "anonymous")
        self.assertEqual((answer["minimum_net_exceptions"], answer["minimum_exception_ports"]), (2, 1))
        self.assertEqual(answer["witness"]["objective"], "minimum_net_exceptions")
        # Independent enumeration. k=0 throughout, so four unary laws suffice.
        costs = {}
        for laws in product(range(4), repeat=2):
            for orders in product(((0, 1), (1, 0)), repeat=len(rows)):
                changes = [sum(row[1 + order[i]] != ((laws[i] >> row[3 + order[i]]) & 1)
                               for row, order in zip(rows, orders)) for i in range(2)]
                ports = sum(bool(n) for n in changes)
                costs[ports] = min(costs.get(ports, 99), sum(changes))
        self.assertEqual(costs, {1: 3, 2: 2})

    def test_distinct_affected_ports(self):
        frames = list(product((0, 1), repeat=5))
        for a, b in product(frames, repeat=2):
            probe = [a, b, (1, 1, 0, 0, 1)]
            self.assertEqual(audit(probe, "anonymous")["minimum_exception_ports"],
                             _enumerate_assignments(probe))

    def test_archive_against_all_complete_tables(self):
        histories = observations(json.loads(PREFIXES.read_text(encoding="utf-8")))
        self.assertEqual(summary(histories), json.loads((HERE / "results.json").read_text(encoding="utf-8")))
        self.assertEqual(len(histories), 108)
        counts = Counter()
        for history in histories:
            bound = audit(history, "bound")
            anonymous = audit(history, "anonymous")
            # Directly enumerate whole truth tables for each labelled port.
            minimum = sum(min(sum(row[i + 1] != ((law >> (2 * row[0] + row[i + 4])) & 1)
                                  for row in history) for law in range(16)) for i in range(3))
            self.assertEqual(minimum, bound["minimum_net_exceptions"])
            totals = map(sum, zip(*(_all_tables(tuple(row)) for row in history)))
            self.assertEqual(min(totals), anonymous["minimum_net_exceptions"])
            counts["bound"] += bool(minimum)
            counts["anonymous"] += bool(anonymous["minimum_net_exceptions"])
            self.check_worlds(history, bound)
            self.check_worlds(history, anonymous)
            raw = [row[:4] for row in history]
            self.check_worlds(raw, audit(raw))
        self.assertEqual(counts, {"bound": 20, "anonymous": 18})

    def test_no_ground_truth_and_strict_input(self):
        h = [[0, 0, 1, 0, 0, 0, 1]]
        rows = [{"interface": "x", "history": h, "external": x, "case": str(x)} for x in [True, False]]
        self.assertEqual(summary(observations(rows[:1])), summary(observations(rows[1:])))
        self.assertEqual(scores(h)[2], 0)
        for bad in ([], {"history": h}, [[0, 2]], [[0, True]], [[0, 0], [0, 1, 1]], [[1]]):
            with self.assertRaises(ValueError):
                audit(bad)
