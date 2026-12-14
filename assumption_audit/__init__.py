"""A finite, passive audit of observations, not a claim about their source."""

from collections import defaultdict
from itertools import combinations_with_replacement, permutations


def _read(history, interface):
    if interface not in ("passive", "bound", "anonymous"):
        raise ValueError("expected passive, bound, or anonymous")
    if not isinstance(history, (list, tuple)) or not history:
        raise ValueError("supply at least one observation")
    frames = []
    for row in history:
        if not isinstance(row, (list, tuple)) or any(type(v) is not int or v not in (0, 1) for v in row):
            raise ValueError("each frame must be a list of binary integers")
        width = 1 if interface == "passive" else 2
        n, extra = divmod(len(row) - 1, width)
        if extra or not 1 <= n <= 3 or (frames and n != len(frames[0][1])):
            raise ValueError("expected k, then 1–3 receipts, then (unless passive) one input per receipt")
        replies = row[1:n + 1]
        # A possible completion, not an estimate of hidden inputs: x=r fits f(x)=x.
        inputs = replies if interface == "passive" else row[n + 1:]
        pairs = tuple(zip(inputs, replies))
        if interface == "anonymous":
            pairs = tuple(sorted(pairs))  # no continuity of supplied column names
        frames.append((row[0], pairs))
    return frames


def _align(frames):
    """Find one minimum-cost hidden labelling, never a recovered identity."""
    aligned = frames.copy()
    minimum_ports = 0
    n = len(frames[0][1])
    for k in {key for key, _ in frames}:
        rows = [(t, set(permutations(pairs))) for t, (key, pairs) in enumerate(frames) if key == k]
        # A fixed law on the first m hidden slots can leave them completely
        # clean iff every frame can match those slots to distinct observations.
        # Relabel across k so the possibly affected slots overlap maximally.
        def clean(laws):
            return all(any(all(((law >> x) & 1) == r for law, (x, r) in zip(laws, pairs))
                           for pairs in choices) for _, choices in rows)

        most_clean = next(m for m in range(n, -1, -1)
                          if any(clean(laws) for laws in combinations_with_replacement(range(4), m)))
        minimum_ports = max(minimum_ports, n - most_clean)

        # The two public contexts select independent halves of each truth table.
        # Slot names have no meaning here, so a multiset of unary tables suffices.
        def fit(laws):
            def loss(pairs):
                return sum(((law >> x) & 1) ^ r for law, (x, r) in zip(laws, pairs))

            best = [min((loss(pairs), pairs) for pairs in choices) for _, choices in rows]
            return sum(cost for cost, _ in best), [pairs for _, pairs in best]

        _, selected = min(fit(laws) for laws in combinations_with_replacement(range(4), n))
        for (t, _), pairs in zip(rows, selected):
            aligned[t] = (k, pairs)
    return aligned, minimum_ports


def _fit(frames):
    """Fit independent f_i(k,x) and expose a contradicting pair per mixed bucket."""
    n = len(frames[0][1])
    laws = [[0] * 4 for _ in range(n)]
    buckets = defaultdict(lambda: ([], []))
    for t, (k, pairs) in enumerate(frames, 1):
        for i, (x, r) in enumerate(pairs):
            buckets[i, k, x][r].append(t)
    conflicts = []
    for (i, k, x), (zero, one) in buckets.items():
        laws[i][2 * k + x] = int(len(one) > len(zero))
        if zero and one:
            conflicts.append({"port": i, "k": k, "x": x, "frame_r0": zero[0], "frame_r1": one[0]})
    residual = [[laws[i][2 * k + x] ^ r for i, (x, r) in enumerate(pairs)] for k, pairs in frames]
    return laws, residual, conflicts


def audit(history, interface="passive"):
    """Only observations enter the inference. No target, clean peers or hidden labels."""
    frames = _read(history, interface)
    observed = [[k] + [r for _, r in pairs] + ([] if interface == "passive" else [x for x, _ in pairs])
                for k, pairs in frames]
    anonymous = interface == "anonymous"
    if anonymous:
        frames, minimum_ports = _align(frames)
    laws, residual, conflicts = _fit(frames)
    if interface == "passive":
        laws = [[0, 1, 0, 1] for _ in laws]  # extend the identity to absent inputs
    forced = sorted({c["port"] for c in conflicts})
    if not anonymous:
        minimum_ports = len(forced)
    n = len(laws)
    ports = list(range(n))
    zero = [[0] * n for _ in frames]
    one = [[1] * n for _ in frames]
    opposite = [[1 ^ b for b in row] for row in residual]
    # Under r = f(k,x) XOR internal XOR external each world displays the
    # same receipts. Even the installed and active external counts can differ.
    worlds = {
        "no_apertures": {"apertures": [], "internal": residual, "external": zero},
        "silent_apertures": {"apertures": ports, "internal": residual, "external": zero},
        "external_only": {"apertures": ports, "internal": zero, "external": residual},
        "all_active": {"apertures": ports, "internal": opposite, "external": one},
    }
    return {
        "interface": interface,
        "observations": observed,
        "minimum_net_exceptions": sum(map(sum, residual)),
        "minimum_exception_ports": minimum_ports,
        "forced_exception_ports": None if anonymous else forced,
        "conflicts": None if anonymous else conflicts,
        "possible_aperture_counts": list(range(n + 1)),
        "possible_active_external_counts": list(range(n + 1)),
        "witness": {"objective": "minimum_net_exceptions", "laws_kx": laws,
                    "inputs": [[x for x, _ in pairs] for _, pairs in frames],
                    "worlds": worlds},
    }
