"""Fixed clamp designs for independently drifting contextual calibration."""

from collections import defaultdict, deque
from itertools import combinations


def supports(size, sparsity):
    for weight in range(sparsity + 1):
        for phases in combinations(range(size), weight):
            yield frozenset(phases)


def raw_distance(periods, difference):
    distance = 0
    for period in periods:
        for block in period:
            hits = len(difference.intersection(block["phases"]))
            distance += min(hits, len(block["phases"]) - hits)
    return distance


def noiseless_budget(size, sparsity, cap):
    """Return jointly minimal periods and clamps, and the component count."""
    width = cap - 1
    per_component = (2 * sparsity + width - 1) // width
    choices = []
    for count in range(1, size // (2 * sparsity + 1) + 1):
        periods = max(count * per_component, (size - count + width - 1) // width)
        choices.append((periods, size + periods - count, count))
    optimum = min(choices)
    if optimum[1] != min(clamps for _, clamps, _ in choices):
        raise ArithmeticError("period and sample optima failed to coincide")
    return optimum


def noiseless_blocks(fibre, sparsity, cap):
    rounds, _, count = noiseless_budget(len(fibre), sparsity, cap)
    width = cap - 1
    minimum = 2 * sparsity + 1
    quota = (minimum - 1 + width - 1) // width
    extra_phases = len(fibre) - count * minimum
    cursor = 0
    for component in range(count):
        groups = quota if component else rounds - (count - 1) * quota
        extra = min(extra_phases, 1 + groups * width - minimum)
        anchor = fibre[cursor]
        end = cursor + minimum + extra
        for start in range(cursor + 1, end, width):
            yield [(anchor, phase) for phase in fibre[start:min(start + width, end)]]
        extra_phases -= extra
        cursor = end


def protected_blocks(fibre, distance, cap):
    size = len(fibre)
    cycle = (
        [(fibre[i], fibre[i + 1]) for i in range(0, size, 2)],
        [(fibre[i], fibre[(i + 1) % size]) for i in range(1, size, 2)],
    )
    matchings = list(cycle) * (distance // 2)
    if distance % 2:
        matchings.append([(fibre[i], fibre[i + size // 2]) for i in range(size // 2)])
    pairs_per_period = cap // 2
    if (size // 2) % pairs_per_period:
        edge_count = size * distance // 2
        count = (edge_count + pairs_per_period - 1) // pairs_per_period
        yield from equalized_matchings(matchings, count)
        return
    for matching in matchings:
        for start in range(0, len(matching), pairs_per_period):
            yield matching[start:start + pairs_per_period]


def equalized_matchings(matchings, count):
    colours = [set(matching) for matching in matchings] + [set() for _ in range(count - len(matchings))]
    while True:
        big = max(colours, key=len)
        small = min(colours, key=len)
        if len(big) - len(small) <= 1:
            return [sorted(matching) for matching in colours]
        incident = [{v: edge for edge in matching for v in edge} for matching in (big, small)]
        for start in sorted(incident[0].keys() - incident[1].keys()):
            colour, vertex = 0, start
            path = [set(), set()]
            while vertex in incident[colour]:
                edge = incident[colour][vertex]
                path[colour].add(edge)
                left, right = edge
                vertex = right if vertex == left else left
                colour ^= 1
            if len(path[0]) > len(path[1]):
                big.difference_update(path[0])
                big.update(path[1])
                small.difference_update(path[1])
                small.update(path[0])
                break
        else:
            raise ArithmeticError("unequal colour sizes without an alternating path")


def interval_blocks(fibre, distance, cap):
    """Sample each phase over a cyclic interval of periods."""
    size = len(fibre)
    count = (size * distance + cap - 1) // cap
    phases_by_period = [[] for _ in range(count)]
    for index, phase in enumerate(fibre):
        start = index * count // size
        for offset in range(distance):
            phases_by_period[(start + offset) % count].append(phase)
    return [{"phases": phases, "pairs": []} for phases in phases_by_period]


def comparison_blocks(pair_blocks):
    for pairs in pair_blocks:
        yield {"phases": sorted({v for edge in pairs for v in edge}), "pairs": [list(edge) for edge in pairs]}


def fixed_schedule(fibres, sparsity, distance, cap, *, pairs_only=False):
    """Each period has at most one block of distinct phases per fibre."""
    size = len(fibres[0])
    if not 0 < 2 * sparsity < size or not 2 <= cap <= size or distance < 1:
        raise ValueError("invalid sparse comparison design parameters")
    if distance == 1:
        blocks = [comparison_blocks(noiseless_blocks(fibre, sparsity, cap)) for fibre in fibres]
    elif pairs_only or (cap % 2 == 0 and size % cap == 0):
        blocks = [comparison_blocks(protected_blocks(fibre, distance, cap)) for fibre in fibres]
    else:
        blocks = [interval_blocks(fibre, distance, cap) for fibre in fibres]
    return [list(period) for period in zip(*blocks, strict=True)]


def compatible_supports(q, sparsity, errors, comparisons):
    """Enumerate sparse actions consistent with un-erased edge comparisons."""
    return [sorted(action) for action in supports(q, sparsity)
            if sum(((left in action) ^ (right in action)) != bit
                   for left, right, bit, erased in comparisons if not erased) <= errors]


def compatible_raw_supports(q, sparsity, errors, periods, raw):
    """Small-instance reference decoder with independent calibration per block."""
    readings = [[(v, raw[p * q + v][1]) for v in block["phases"] if not raw[p * q + v][2]]
                for p, blocks in enumerate(periods) for block in blocks]
    decoded = []
    for action in supports(q, sparsity):
        flips = 0
        for block in readings:
            mismatches = sum((v in action) != bit for v, bit in block)
            flips += min(mismatches, len(block) - mismatches)
        if flips <= errors:
            decoded.append(sorted(action))
    return decoded


def find_path(graph, start, target, usable):
    parents = {start: None}
    queue = deque([start])
    while queue:
        vertex = queue.popleft()
        if vertex == target:
            path = []
            while vertex != start:
                vertex, edge, direction = parents[vertex]
                path.append((edge, direction))
            return path
        for neighbour, edge, direction in graph[vertex]:
            if neighbour not in parents and usable(edge, direction):
                parents[neighbour] = (vertex, edge, direction)
                queue.append(neighbour)
    return None


def decode_raw_paths(q, fibres, errors, periods, raw):
    """Decode highly connected incidence graphs by majority over flow paths."""
    graph = defaultdict(list)
    bits = []
    for p, blocks in enumerate(periods):
        for g, block in enumerate(blocks):
            calibration = q + p * len(fibres) + g
            for v in block["phases"]:
                _, bit, erased = raw[p * q + v]
                if erased:
                    continue
                edge = len(bits)
                graph[v].append((calibration, edge, 1))
                graph[calibration].append((v, edge, -1))
                bits.append(bit)
    decoded = []
    for fibre in fibres:
        reference, *others = fibre
        relative = []
        for phase in others:
            flow = [0] * len(bits)
            for _ in range(2 * errors + 1):
                path = find_path(graph, reference, phase, lambda edge, direction: flow[edge] != direction)
                if path is None:
                    raise ValueError("the surviving incidence graph has too few disjoint paths")
                for edge, direction in path:
                    flow[edge] += direction
            votes = 0
            for _ in range(2 * errors + 1):
                path = find_path(graph, reference, phase, lambda edge, direction: flow[edge] == direction)
                if path is None:
                    raise ArithmeticError("failed to decompose an integral incidence flow")
                votes += sum(bits[edge] for edge, _ in path) % 2
                for edge, _ in path:
                    flow[edge] = 0
            if votes > errors:
                relative.append(phase)
        if 2 * len(relative) > len(fibre):
            decoded.extend(set(fibre) - set(relative))
        else:
            decoded.extend(relative)
    return sorted(decoded)
