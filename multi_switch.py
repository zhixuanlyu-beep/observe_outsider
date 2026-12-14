"""Adaptive one-sample walks with multiple changes of binary calibration."""

from functools import reduce
from operator import xor

from switch_probe import _check, _min_errors
from walk_trees import tree_labels


def walk_periods(size, sparsity, switches, erasures=0, *, flips=0):
    """Exact for positive switch budgets in the specified size regime."""
    _check(size, sparsity, switches, erasures, flips)
    effective = switches + 2 * flips
    width = effective // 2 + 1
    if effective < 2 or size < 2 * width + 1:
        raise ValueError("for R=switches+2*flips, walk requires R>=2 and size>=2*floor(R/2)+3")
    saved = int(switches == 1 and flips > 0)
    return size * width + effective + 2 * (effective % 2) + erasures - saved


def _edge(i, j):
    return (i, j) if i < j else (j, i)


def _steps(size, switches):
    return (1, 3) if switches == 3 and size >= 10 else range(1, switches // 2 + 2)


def euler_tour(size, switches):
    """Return the fixed comparison walk without allocating cycle checks."""
    walk_periods(size, 1, switches)
    width = switches // 2 + 1
    adj = [[] for _ in range(size)]
    for step in _steps(size, switches):
        for i in range(size):
            j = (i + step) % size
            adj[i].append(j)
            adj[j].append(i)

    stack = [0]
    tour = []
    used = set()
    while stack:
        i = stack[-1]
        if not adj[i]:
            tour.append(stack.pop())
            continue
        j = adj[i].pop()
        edge = _edge(i, j)
        if edge not in used:
            used.add(edge)
            stack.append(j)
    if len(tour) != size * width + 1 or tour[0] != tour[-1]:
        raise ArithmeticError("incomplete Euler circuit")
    return tour


def design(size, switches):
    """Also construct the local checks for the independent cycle decoder."""
    tour = euler_tour(size, switches)
    steps = _steps(size, switches)
    checks = []
    for step in steps[1:]:
        for i in range(size):
            j = (i + step) % size
            if step - 1 in steps:
                path = [i, (i + 1) % size, j]
            else:
                path = [i, (i + 1) % size, (i + 2) % size, j]
            checks.append([_edge(i, j), *(_edge(a, b) for a, b in zip(path, path[1:]))])
    if switches == 3 and size < 10:
        # A winding defect on the squared cycle can cost exactly three
        # switches. Local triangles alone cannot see it.
        checks.append([_edge(i, (i + 1) % size) for i in range(size)])
    return tour, checks


def feasible_labels(size, switches, comparisons, checks):
    """List all relative labellings (first bit zero) and switches still available.

    A failed cycle needs at least one correction on it. Stop as soon as all
    checks pass. Any undetected odd winding then exceeds the remaining budget.
    """
    labels = {}
    seen = set()
    pending = [frozenset()]
    while pending:
        repairs = pending.pop()
        if repairs in seen:
            continue
        seen.add(repairs)

        def bit(edge):
            return comparisons[edge] ^ (edge in repairs)

        failed = next((cycle for cycle in checks if reduce(xor, map(bit, cycle))), None)
        if failed is not None:
            if len(repairs) < switches:
                pending.extend(repairs | {edge} for edge in failed if edge not in repairs)
            continue

        relative = [0]
        for i in range(1, size):
            relative.append(relative[-1] ^ bit((i - 1, i)))
        if relative[-1] == bit((0, size - 1)):
            labels[tuple(relative)] = switches - len(repairs)
    return labels


def choose_next(labels, previous):
    """Split candidate predictions, using only the current endpoint as anchor."""
    best = None
    score = 0
    for v in range(len(next(iter(labels)))):
        ones = sum(word[previous] ^ word[v] for word in labels)
        balance = min(ones, len(labels) - ones)
        if balance > score:
            best, score = v, balance
    if best is None:
        raise ArithmeticError("distinct relative labels have no separating comparison")
    return best


def advance(labels, i, j, answer):
    remaining = {}
    for word, left in labels.items():
        cost = (word[i] ^ word[j]) != answer
        if left >= cost:
            remaining[word] = left - cost
    return remaining


def _one_change_tail(labels, history, read, flips):
    """Separate two exhausted alternatives from a one-change explanation."""
    center = max(labels, key=labels.get)
    alternatives = [word for word in labels if word != center]
    end, last = history[-1]
    final = last ^ center[end]
    initial_run = next(p for p, (v, bit) in enumerate(history) if bit ^ center[v] == final)
    phases = range(len(center))

    # If a leaf is true, its entire change and substitution allowances
    # were spent inside the prefix. Its future polarity is now fixed.
    def predict(leaf, phase):
        return leaf[phase] ^ center[phase] ^ leaf[end] ^ center[end]

    def observe(phase):
        return read(phase) ^ center[phase] ^ final

    left, right = alternatives
    alternating = [1, 0] * flips + [1]
    if initial_run == 1:
        shared = next(v for v in phases if predict(left, v) == predict(right, v) == 1)
        if observe(shared) != 1:
            return center
        offset = 1
        other = [1, 1, 0] + [0, 1] * (flips - 1)
    else:
        offset = 0
        other = [0, 1, 1] + [0, 1] * (flips - 1)
    split = next(v for v in phases if predict(left, v) != predict(right, v))
    answer = observe(split)
    survivor = left if predict(left, split) == answer else right
    pattern = alternating if alternating[offset] == answer else other
    choices = [next(v for v in phases if predict(survivor, v) == b) for b in (0, 1)]
    for target in pattern[offset + 1:]:
        if observe(choices[target]) != target:
            return center
    return survivor


def walk_probe(size, sparsity, switches, sample, erasures=0, *, flips=0):
    """Recover the support, retrying a phase if sample(phase) returns None."""
    limit = walk_periods(size, sparsity, switches, erasures, flips=flips)
    effective = switches + 2 * flips
    tour = euler_tour(size, effective)
    history = []

    def read(phase):
        nonlocal erasures, limit
        while limit:
            limit -= 1
            value = sample(phase)
            if value is None and erasures:
                erasures -= 1
                continue
            if value not in (0, 1):
                raise ValueError("expected a binary receipt within the erasure budget")
            if flips:
                history.append((phase, value))
            return value
        raise ArithmeticError("walk exceeded its proved deadline")

    previous = tour[0]
    last = read(previous)
    comparisons = {}
    for v in tour[1:]:
        bit = read(v)
        comparisons[_edge(previous, v)] = last ^ bit
        previous, last = v, bit
    labels = tree_labels(size, effective, comparisons)
    if switches == 1 and flips and sorted(labels.values()) == [0, 0, effective - 1]:
        winner = _one_change_tail(labels, history, read, flips)
        labels = {winner: 0}
    while len(labels) > 1:
        v = choose_next(labels, previous)
        bit = read(v)
        labels = advance(labels, previous, v, last ^ bit)
        previous, last = v, bit
    if not labels:
        raise ValueError("no explanation within the switch budget")
    relative = next(iter(labels))
    bias = int(2 * sum(relative) > size)
    support = [v for v, bit in enumerate(relative) if bit != bias]
    if len(support) > sparsity:
        raise ValueError("no sparse orientation")
    if flips:
        residual = (bit ^ relative[v] for v, bit in history)
        if _min_errors(residual, switches) > flips:
            raise ValueError("no calibration fits the original noise budgets")
    return support
