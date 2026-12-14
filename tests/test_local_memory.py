"""Cross-check local fits against unpruned complete two-state tables."""

from functools import lru_cache
import json
import unittest

from assumption_audit.local_memory import ROOT, archive, check, fit


@lru_cache(maxsize=None)
def full_table_fit(events):
    # Each of 8 addresses has 4 possible (reply,next state) pairs.
    for table in range(65536):
        state = 0
        for k, x, r in events:
            field = table >> (2 * (4 * state + 2 * k + x))
            if (field & 1) != r:
                break
            state = (field >> 1) & 1
        else:
            return True
    return False


class LocalMemoryTests(unittest.TestCase):
    def test_reset_and_missing_order(self):
        # Identical pairs of inputs; four leading zero cycles then two ones.
        events = [(1 - t % 2, 1, int(t % 2 == 1 or t >= 8)) for t in range(12)]
        self.assertIsNone(fit(events, ordered=True))
        witness = fit(events, ordered=False)
        self.assertEqual(len(witness["table"]), 2)
        self.assertEqual(witness, fit(events[::-1], ordered=False))
        check(events, witness, ordered=False)
        with self.assertRaises(ValueError):
            check(events, witness, ordered=True)
        with self.assertRaises(ValueError):
            check(events[:-1], witness, ordered=False)

    def test_one_input_bag_can_still_fail(self):
        # A constant input yields a constant, a single transient, or alternation.
        events = [(0, 0, bit) for bit in (0, 0, 0, 0, 1, 1)]
        self.assertIsNone(fit(events, ordered=False))
        self.assertEqual(len(fit(events[:4], ordered=False)["table"]), 1)
        with self.assertRaises(ValueError):
            fit([[0, 1, 2]], ordered=True)

    def test_archived_witnesses(self):
        result = archive(certificates=True)
        self.assertEqual(result["windows"], 108)
        self.assertEqual(result["lengths"], [4, 8, 12])
        self.assertEqual(result["incompatible"],
                         {"stream": {"1": [2, 8, 10], "2": [0, 4, 6]},
                          "bag": {"1": [2, 8, 10], "2": [0, 0, 0]}})
        rows = json.loads((ROOT / "scale-results/prefixes.json").read_text(encoding="utf-8"))
        histories = [r["history"] for r in rows if r["interface"] == "x"]
        for h, window in zip(histories, result["certificates"], strict=True):
            for i, port in enumerate(window["ports"]):
                events = tuple((row[0], row[4 + i], row[i + 1]) for row in h)
                static = len(set(events)) == len({(k, x) for k, x, r in events})
                self.assertEqual(port["stream"] is not None, full_table_fit(events))
                self.assertEqual(len(port["bag"]["table"]), 1 if static else 2)
                check(events, port["bag"], ordered=False)
