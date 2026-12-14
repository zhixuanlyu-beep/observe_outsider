"""Independent finite-state semantics and labelled enumeration for scale audits."""

from itertools import product
from collections import Counter


LAWS = ((0, 0), (0, 1), (1, 0), (1, 1))
GATES = ((1, 1), (0, 1), (1, 0))
WINDOWS = (0, 2, 4, 8)


def _value(source, k, states):
    if source == "k":
        return k
    if isinstance(source, int):
        return states[source]
    a = _value(source["left"], k, states)
    b = _value(source["right"], k, states)
    return {"xor": a ^ b, "and": a & b, "or": a | b}[source["merge"]]


def simulate(spec, interface, frames):
    states = tuple(component["initial"] for component in spec["components"])
    control = spec["external"]
    law = spec["law"]
    history = []
    acted = False
    for tick in range(frames):
        k = spec["clock_phase"] ^ (tick % 2)
        local = tuple(_value(source, k, states) for source in spec["ports"])
        receipts = [law[value] for value in local]
        if control and (control["window"] == 0 or tick < control["window"]):
            flip = {"open": 1, "k": k, "not_k": 1 ^ k}[control["gate"]]
            receipts[control["port"]] ^= flip
            acted |= bool(flip)
        history.append((k, *receipts, *(local if interface == "x" else ())))
        states = tuple(law[_value(component["source"], k, states)] for component in spec["components"])
    return tuple(history), acted


def history_masks(history):
    return tuple(sum(bit << i for i, bit in enumerate(column)) for column in zip(*history, strict=True))


def labelled_backgrounds(n):
    """Use labelled nodes, including unreachable nodes, without grammar canonicalization."""
    labels = ("k", *range(n))
    for sources in product(labels, repeat=n + 3):
        for law, phase, initial in product(LAWS, (0, 1), product((0, 1), repeat=n)):
            yield {"law": list(law), "clock_phase": phase, "ports": list(sources[n:]), "external": None,
                   "components": [{"source": source, "initial": bit}
                                  for source, bit in zip(sources[:n], initial, strict=True)]}


def independent_cells(spec, interface, frames):
    """Count unary circuits by consumers at each tick, independently of graph allocation."""
    updates = tuple(c["source"] for c in spec["components"])
    signals = ("k", *range(len(updates)))
    control = spec["external"]
    x = interface == "x"
    total = 3 * len(signals)
    if control:
        gate, window = control["gate"], control["window"]
        if window:
            # One affine bit and a cons per slot, then frame destructors and
            # an eraser for the unconsumed tail plus the list terminator.
            total += 4 * max(window, frames) + frames + 2
        elif gate == "open":
            total += 3 + 2 * frames - 1

    for tick in range(frames):
        consumers = Counter(("k", *spec["ports"]))
        total += 3 * 8 + (7 if x else 4) * 4
        if x:
            consumers.update(spec["ports"])
        if tick + 1 < frames:
            consumers.update(("k", *updates))
            total += 8 * len(signals)
        if control:
            total += 10
            if gate != "open":
                consumers["k"] += 1
                if gate == "not_k":
                    total += 8
                elif not window:
                    consumers["k"] += 1
            if window and gate != "open":
                total += 5
            if window or gate == "not_k":
                total += 1
        total += sum(abs(consumers[signal] - 1) for signal in signals)
    return total


def exhaustive_minima(observations, cost, max_layer=2):
    """Index the actual questions and exhaust every labelled 0–2 node world."""
    wanted = {}
    for key, (interface, history) in observations.items():
        wanted.setdefault((interface, len(history)), {})[history_masks(history)] = key
    minima = {key: {"ordinary": [None] * (max_layer + 1), "external": [None] * (max_layer + 1)}
              for key in observations}
    counts = {"ordinary": [0] * (max_layer + 1), "external": [0] * (max_layer + 1)}

    if not observations:
        return minima, counts
    max_frames = max(frames for _, frames in wanted)

    def retain(question, cells, kind, n):
        row = minima[question][kind]
        if row[n] is None or cells < row[n]:
            row[n] = cells

    for n in range(max_layer + 1):
        for world in labelled_backgrounds(n):
            counts["ordinary"][n] += 1
            counts["external"][n] += 3 * len(GATES) * len(WINDOWS)
            k, r0, r1, r2, x0, x1, x2 = history_masks(simulate(world, "x", max_frames)[0])
            for (interface, frames), index in wanted.items():
                mask = (1 << frames) - 1
                signature = tuple(value & mask for value in (k, r0, r1, r2, x0, x1, x2)[:7 if interface == "x" else 4])
                if signature in index:
                    retain(index[signature], cost(world, interface, frames), "ordinary", n)
                for gate_law in GATES:
                    activity = {(1, 1): mask, (0, 1): k & mask, (1, 0): ~k & mask}[gate_law]
                    for duration in WINDOWS:
                        flip = activity if duration == 0 else activity & ((1 << duration) - 1)
                        if not flip:
                            continue
                        for port in range(3):
                            changed = list(signature)
                            changed[port + 1] ^= flip
                            key = index.get(tuple(changed))
                            if key is None:
                                continue
                            control = {"port": port, "gate": {(1, 1): "open", (0, 1): "k", (1, 0): "not_k"}[gate_law],
                                       "window": duration}
                            retain(key, cost({**world, "external": control}, interface, frames), "external", n)
    return minima, counts
