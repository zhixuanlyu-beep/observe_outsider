"""Cross-check the online monitor against offline enumeration of raw errors."""

from io import StringIO
from itertools import combinations, product
import json
import unittest

from prefix_supports import PrefixSupports
from run_multi_switch import DEFAULT
from switch_session import session


def compatible(size, s, r, e, plan, bits):
    # Remove erased periods. A calibration extends over gaps at no added cost.
    columns = [0] * size
    received = n = 0
    for v, bit in zip(plan, bits, strict=True):
        if bit is not None:
            columns[v] |= 1 << n
            received |= bit << n
            n += 1
    errors = [sum(1 << j for j in indices)
              for weight in range(e + 1) for indices in combinations(range(n), weight)]
    for weight in range(s + 1):
        for action in combinations(range(size), weight):
            residual = received ^ sum(columns[v] for v in action)
            for error in errors:
                calibration = residual ^ error
                if ((calibration ^ (calibration << 1)) >> 1 & ((1 << max(n - 1, 0)) - 1)).bit_count() <= r:
                    yield action
                    break


class PrefixTests(unittest.TestCase):
    def test_archived_stops(self):
        cases = json.loads(DEFAULT.read_text(encoding="utf8"))["examples"]
        stops = []
        for case in cases:
            params = (case["size"], case["sparsity"], case["switch_cap"], len(case["flipped"]))
            d = len(case["erased"])
            plan, bits = case["phases"], case["receipts"]
            source = StringIO("".join(json.dumps({"period": p, "phase": phase, "bit": bits[p]}) + "\n"
                                      for p, phase in enumerate(plan)))
            output = StringIO()
            session("adaptive", *params, d, source, output, early_stop=True)
            result = json.loads(output.getvalue().splitlines()[-1])
            stop = result["periods"]
            stops.append(stop)
            self.assertEqual(result["action"], case["action"])
            self.assertGreater(len(list(compatible(*params, plan[:stop-1], bits[:stop-1]))), 1)
            self.assertEqual(list(compatible(*params, plan[:stop], bits[:stop])), [tuple(case["action"])])
        self.assertEqual(stops, [22, 37, 33, 194, 35, 35, 28, 28, 91, 91])

    def test_every_short_prefix(self):
        plan = [2, 0, 1, 0, 2, 3]
        for bits in product((0, 1, None), repeat=len(plan)):
            monitor = PrefixSupports(4, 1, 1, 1, len(plan))
            for n, (phase, bit) in enumerate(zip(plan, bits), 1):
                expected = list(compatible(4, 1, 1, 1, plan[:n], bits[:n]))
                if not expected:
                    with self.assertRaises(ValueError):
                        monitor.observe(phase, bit)
                    break
                result = monitor.observe(phase, bit)
                self.assertEqual(result, list(expected[0]) if len(expected) == 1 else None)
                self.assertEqual([a for i, a in enumerate(monitor.actions) if monitor.possible >> i & 1], expected)

    def test_outside_model(self):
        monitor = PrefixSupports(4, 1, 0, 0, 0)
        monitor.observe(0, 0)
        with self.assertRaises(ValueError):
            monitor.observe(0, 1)
        with self.assertRaises(ValueError):
            PrefixSupports(1024, 256, 15, 8, 0)
