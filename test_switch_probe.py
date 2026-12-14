"""Focused boundary and failure tests for the one-sample protocols."""

from itertools import combinations, product
from io import StringIO
import json
import unittest

from switch_oracle import adaptive_optimum, exhaustive_distance
from switch_probe import adaptive_periods, decode_sweeps, fixed_periods, one_switch_probe
from switch_session import session


class TestSwitchProbe(unittest.TestCase):
    def test_instrument_rejects_misalignment_and_labels(self):
        for message in ("", "{}", '{"period":1,"phase":0,"bit":1}', '{"period":0,"phase":2,"bit":0}',
                        '{"period":0,"phase":0,"bit":0,"action":[3]}', '{"period":0,"phase":0,"bit":null}'):
            output = StringIO()
            with self.assertRaises(ValueError):
                session("adaptive", 4, 1, 1, 0, 0, StringIO(message), output)
            self.assertEqual(output.getvalue().splitlines(), ['{"period":0,"phase":0}'])

    def test_instrument_sessions(self):
        for mode, plan, bits in (("adaptive", [0, 1, 2, 3, 2, 0], [0, 1, 0, 0, 0, 0]),
                                 ("fixed", [0, 1, 2, 3] * 2, [0, 1, 0, 0, 1, 0, 1, 1])):
            source = StringIO("".join(json.dumps({"period": p, "phase": v, "bit": bits[p]}) + "\n"
                                      for p, v in enumerate(plan)))
            output = StringIO()
            session(mode, 4, 1, 1, 0, 0, source, output)
            result = json.loads(output.getvalue().splitlines()[-1])
            self.assertEqual(result, {"periods": len(plan), "action": [1], "erasures": 0})

    def test_erased_periods_include_change(self):
        size, losses = 4, 2
        limit = adaptive_periods(size, 1, losses)
        self.assertEqual(limit, 9)
        worst = 0
        for missing in combinations(range(limit), losses):
            for action, initial, change in product(range(-1, size), (0, 1), range(1, limit + 1)):
                history = []

                def read(phase):
                    p = len(history)
                    history.append(phase)
                    if p in missing:
                        return None
                    return int(phase == action) ^ initial ^ int(p >= change)

                decoded = one_switch_probe(size, 1, read, losses)
                self.assertEqual(decoded, [] if action < 0 else [action])
                worst = max(worst, len(history))
        self.assertEqual(worst, limit)

    def test_calibration_violation(self):
        with self.assertRaises(ValueError):
            decode_sweeps([0, 0, 0, 0, 1, 1, 0, 0], 4, 1, 1)
        with self.assertRaises(ValueError):
            one_switch_probe(4, 1, lambda phase: None, erasures=2)

    def test_scope(self):
        self.assertEqual(adaptive_optimum(4, 0), 0)
        self.assertEqual(exhaustive_distance(tuple(range(4)) * 2, 4, 2, 0), 0)
        for size, s in ((4, 2), (1, 1), (5, -1)):
            with self.assertRaises(ValueError):
                fixed_periods(size, s, 1)
            with self.assertRaises(ValueError):
                adaptive_periods(size, s)

    def test_tail_and_saturated_switch_allowance(self):
        for n in range(1, 12):
            plan = tuple(i % 3 for i in range(n))
            for r in range(3):
                self.assertEqual(exhaustive_distance(plan, 3, 1, r), max(0, n // 3 - r))

    def test_larger_sparsity(self):
        size, s = 13, 6
        self.assertEqual(adaptive_periods(size, s), 18)
        action = [0, 1, 2, 3, 8, 12]
        n = fixed_periods(size, s, switches=3, flips=2, erasures=2)
        samples = [int(i % size in action) ^ int(2 <= i < 48 or i >= 102) for i in range(n)]
        for i in (0, 13):
            samples[i] ^= 1
        for i in (1, n - 1):
            samples[i] = None
        self.assertEqual(decode_sweeps(samples, size, s, 3, 2, 2), action)


if __name__ == "__main__":
    unittest.main()
