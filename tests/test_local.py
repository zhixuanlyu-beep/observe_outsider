"""Counterexamples and independent truth-table checks for the local-only interface."""

from itertools import product
import json
from random import Random
import unittest

from assumption_audit import audit
from assumption_audit.__main__ import PREFIXES, observations
from assumption_audit.local import RESULTS, analyze, project, schedule_witness, summarize


def oracle(log, *, unpaired=False):
    """Enumerate 16 laws and, without pairing, match the two sorted bit lists."""
    actual = [r for _, _, r in log]
    costs = []
    for law in product((0, 1), repeat=4):
        predicted = [law[2 * k + x] for k, x, _ in log]
        if unpaired:
            predicted.sort()
            actual.sort()
        costs.append(sum(a != b for a, b in zip(predicted, actual, strict=True)))
    return min(costs)


class LocalAuditTests(unittest.TestCase):
    def test_all_archived_projections(self):
        histories = observations(json.loads(PREFIXES.read_text(encoding="utf-8")))
        result = summarize(histories)
        self.assertEqual(result, json.loads(RESULTS.read_text(encoding="utf-8")))
        self.assertEqual(result["port_events"], 2592)
        self.assertEqual(result["all"]["incompatible"], [20, 11, 0, 0, 18])
        rng = Random(29)
        for history in histories:
            logs = project(history, "paired")
            for view in ("paired", "unpaired"):
                report = analyze(project(history, view), view)
                costs = [oracle(log, unpaired=view == "unpaired") for log in logs]
                self.assertEqual(report["minimum_net_exceptions"], sum(costs))
                self.assertEqual(report["forced_exception_ports"], [i for i, c in enumerate(costs) if c])
            original = analyze(logs)
            for log in logs:
                rng.shuffle(log)
            self.assertEqual(analyze(logs), original)
            # Local names for k need not agree across ports.
            logs[1] = [(1 - k, x, r) for k, x, r in logs[1]]
            renamed = analyze(logs)
            for key in ("forced_exception_ports", "minimum_net_exceptions"):
                self.assertEqual(renamed[key], original[key])

    def test_ragged_streams_and_missing_context(self):
        streams = [[], [[1, 0, 0]], [[0, 1, 0], [0, 1, 1], [0, 1, 0]], [[1, 0, 1], [0, 0, 0]]]
        self.assertEqual(analyze(streams)["forced_exception_ports"], [2])
        no_k = [[(x, r) for _, x, r in log] for log in streams]
        self.assertEqual(analyze(no_k, "hidden-k")["minimum_net_exceptions"], 0)
        # No f(x) can fit the third port. A hidden local k and f(k,x)=k can.
        self.assertEqual({r for x, r in no_k[2] if x == 1}, {0, 1})

    def test_lost_local_pairing(self):
        mixed = [[(0, 0, 0), (0, 0, 1), (0, 1, 0), (0, 1, 1)]]
        self.assertEqual(analyze(mixed)["minimum_net_exceptions"], 2)
        self.assertEqual(analyze([[2, 2, 0, 0, 2]], "unpaired")["minimum_net_exceptions"], 0)
        still_incompatible = analyze([[0, 4, 0, 4, 6]], "unpaired")
        self.assertEqual(still_incompatible["ports"][0]["attainable_ones"], [0, 4, 8])
        self.assertEqual(still_incompatible["minimum_net_exceptions"], 2)

    def test_no_port_or_frame_groups(self):
        frames = [[0, 0, 0, 0, 0], [0, 1, 1, 0, 0]]
        self.assertEqual(audit(frames, "anonymous")["minimum_net_exceptions"], 2)
        bag = [(0, 0, 0)] * 2 + [(0, 0, 1)] * 2
        result = analyze(bag, "pooled")
        self.assertEqual(result["minimum_net_exceptions"], 0)
        self.assertIsNone(result["forced_exception_ports"])
        self.assertEqual(result["witness"]["event_counts"], [2, 2])

    def test_different_schedules_keep_each_local_log(self):
        witness = schedule_witness()
        traces = witness["schedules"]
        self.assertEqual([row["overlap"] for row in traces], [True, False, True])
        self.assertEqual([row["updates"][0] for row in traces], ["A", "B", "AB"])
        for row in traces:
            # Interleaving alone cannot change the per-port evidence.
            projected = {p: [] for p in witness["logs"]}
            for step, outputs in zip(row["updates"], row["held_outputs"], strict=True):
                for i, p in enumerate(("A", "B")):
                    if p in step:
                        k, x, _ = witness["logs"][p][len(projected[p])]
                        projected[p].append([k, x, outputs[i]])
            self.assertEqual(projected, witness["logs"])

    def test_bad_inputs_are_not_treated_as_evidence(self):
        for view, invalid in (("paired", [[[1, 0]]]), ("paired", [[[True, 0, 0]]]),
                              ("hidden-k", [[[0, 0, 1]]]), ("pooled", [[1, 1, 2]]),
                              ("unpaired", [[0, 0, 0, 0, 1]]), ("unpaired", [[-1, 1, 1, 1, 1]])):
            with self.assertRaises(ValueError):
                analyze(invalid, view)
