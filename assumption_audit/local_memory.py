"""Check one- and two-state explanations of separate, finite local streams."""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIGEST = "6809e49edd59b5bc4eb046d5853dd120dc8510c98144b3644817f0edad9aafb8"


def replay(table, inputs):
    """Initial state 0. One transition per local input, with no clock or extra steps."""
    state = 0
    result = []
    for k, x in inputs:
        r, state = table[state][2 * k + x]
        result.append((k, x, r))
    return tuple(result)


def _arrange(table, events):
    """Find a traversal consuming the exact multiset, including repeated events."""
    counts = Counter(events)
    symbols = sorted(counts)

    @lru_cache(maxsize=None)
    def walk(state, remaining):
        if not any(remaining):
            return ()
        for i, (k, x, r) in enumerate(symbols):
            reply, nxt = table[state][2 * k + x]
            if remaining[i] and reply == r:
                rest = remaining[:i] + (remaining[i] - 1,) + remaining[i + 1:]
                suffix = walk(nxt, rest)
                if suffix is not None:
                    return ((k, x),) + suffix
        return None

    return walk(0, tuple(counts[s] for s in symbols))


def fit(events, *, ordered):
    """Fit one named port in one window. None means no machine of at most two states."""
    events = tuple(tuple(row) for row in events)
    if not events or any(len(e) != 3 or any(type(v) is not int or v not in (0, 1) for v in e)
                         for e in events):
        raise ValueError("expected a nonempty sequence of binary (k,x,r) triples")
    if not ordered:
        events = tuple(sorted(events))
    inputs = tuple((k, x) for k, x, _ in events)
    observed = [set() for _ in range(4)]
    for k, x, r in events:
        observed[2 * k + x].add(r)
    if all(len(values) <= 1 for values in observed):
        return {"table": [[(next(iter(values), 0), 0) for values in observed]], "inputs": inputs}

    # Mixed input keys need opposite outputs in the two states. On other keys
    # the unused output may always copy the observed bit without changing a run.
    choices = []
    for values in observed:
        bit = next(iter(values), 0)
        choices.append(((0, 1), (1, 0)) if len(values) == 2 else ((bit, bit),))
    for outputs in product(*choices):
        for transitions in range(256):  # one next-state bit at each of 2 x 4 entries
            table = [[(outputs[j][s], (transitions >> (4 * s + j)) & 1)
                      for j in range(4)] for s in range(2)]
            if ordered:
                if replay(table, inputs) == events:
                    return {"table": table, "inputs": inputs}
            else:
                order = _arrange(table, events)
                if order is not None:
                    return {"table": table, "inputs": order}
    return None


def check(events, witness, *, ordered):
    """Check an upper certificate by driving the table with only the supplied inputs."""
    table = witness["table"]
    if not 1 <= len(table) <= 2 or any(len(row) != 4 for row in table):
        raise ValueError("invalid state table")
    for row in table:
        for reply, nxt in row:
            if reply not in (0, 1) or not 0 <= nxt < len(table):
                raise ValueError("invalid transition")
    actual = replay(table, witness["inputs"])
    expected = tuple(map(tuple, events))
    matches = actual == expected if ordered else Counter(actual) == Counter(expected)
    if not matches:
        raise ValueError("witness changed the local observations")


def archive(*, certificates=False):
    rows = json.loads((ROOT / "scale-results/prefixes.json").read_text(encoding="utf-8"))
    histories = [r["history"] for r in rows if r["interface"] == "x"]
    digest = sha256(json.dumps(histories, separators=(",", ":")).encode()).hexdigest()
    if digest != DIGEST:
        raise ValueError("unexpected observation archive")
    results = []
    counts = Counter()
    for window, history in enumerate(histories, 1):
        # Project once. From here on there are no frame numbers, or cross-port joins.
        streams = [tuple((row[0], row[4 + i], row[1 + i]) for row in history) for i in range(3)]
        record = {"window": window, "ports": []}
        for events in streams:
            port = {}
            for mode in ("stream", "bag"):
                ordered = mode == "stream"
                witness = fit(events, ordered=ordered)
                if witness is not None:
                    check(events, witness, ordered=ordered)
                port[mode] = witness
            record["ports"].append(port)
        for mode in ("stream", "bag"):
            for cap in (1, 2):
                if any(p[mode] is None or len(p[mode]["table"]) > cap for p in record["ports"]):
                    counts[mode, cap, len(history)] += 1
        results.append(record)
    lengths = sorted(set(map(len, histories)))
    result = {"observations_sha256": digest, "windows": len(results), "lengths": lengths,
              "incompatible": {mode: {str(cap): [counts[mode, cap, n] for n in lengths]
                                       for cap in (1, 2)} for mode in ("stream", "bag")}}
    if certificates:
        result["certificates"] = results
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--certificates", action="store_true", help="include input orders and tables")
    print(json.dumps(archive(certificates=parser.parse_args().certificates), indent=2))
