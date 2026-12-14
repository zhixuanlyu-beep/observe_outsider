"""Minimum affine state under a weighted phase-tap budget."""

from bisect import bisect_left

def _window_gap(period, frames, right, length):
    """Return the effective maximum gap overall and ending at the right event."""
    if not length or frames is None:
        return length, length
    repeats = (frames - 1 - right) // period
    ending = min(length, right + repeats * period + 1) if repeats >= 0 else 0
    after = right + (repeats + 1) * period
    trailing = max(0, frames - max(0, after - length + 1))
    return max(ending, trailing + 1), ending


def phase_window_cost(period, receipt_phases, visible_phases, *, constant, frames=None):
    """Price a given choice without constructing the finite Hankel matrices."""
    receipts, visible = set(receipt_phases), set(visible_phases)
    events = sorted(receipts | visible)
    hidden = receipts - visible
    previous = [events[-1] - period, *events[:-1]]
    state = largest = hidden_largest = 0
    for left, right in zip(previous, events, strict=True):
        maximum, ending = _window_gap(period, frames, right, right - left)
        largest = max(largest, maximum)
        if right in hidden:
            state += ending
            hidden_largest = max(hidden_largest, ending)
    return state, int(constant and hidden_largest > 0 and hidden_largest == largest)


def _gap_options(period, frames, start, length, taps, limit, budget):
    """Find the cheapest admissible path to each possible last tap."""
    reachable = [(0, 0, 0, 0)]
    for offset, weight, bit in taps:
        phase = (start + offset) % period
        before = [(spent + weight, count + 1, chosen | bit)
                  for previous, spent, count, chosen in reachable
                  if spent + weight <= budget and _window_gap(period, frames, phase, offset - previous)[0] <= limit]
        if before:
            reachable.append((offset, *min(before)))
    options = []
    for end, spent, count, chosen in reachable:
        maximum, ending = _window_gap(period, frames, (start + length) % period, length - end)
        if maximum <= limit:
            options.append((ending, spent, count, chosen))
    return options


def _pareto(labels):
    """For each bonus flag, drop a label dominated in cost and state."""
    smallest = {}
    retained = {}
    for (spent, marked), point in sorted(labels.items()):
        state = point[0]
        if marked not in smallest or state < smallest[marked]:
            smallest[marked] = state
            retained[spent, marked] = point
    return retained


def _merge_options(period, frames, gaps, limit, budget, *, bonus):
    labels = {(0, False): (0, 0, 0)}
    for start, length, taps in gaps:
        after = {}
        for tail, cost, taps_used, added in _gap_options(period, frames, start, length, taps, limit, budget):
            for (spent, marked), (state, count, chosen) in labels.items():
                if spent + cost > budget:
                    continue
                key = spent + cost, marked or (bonus and tail == limit)
                point = state + tail, count + taps_used, chosen | added
                if key not in after or point < after[key]:
                    after[key] = point
        labels = _pareto(after)
        if not labels:
            return None
    return min(((state - int(bonus), spent, count, chosen)
                for (spent, marked), (state, count, chosen) in labels.items() if marked == bonus), default=None)


def optimize_phase_taps(period, receipt_phases, costs, budget, *, constant, frames=None):
    """Minimize state, with ties by spend, tap count, then increasing tap mask.

    Costs are nonnegative integer acquisition weights indexed by phase. A
    finite window starts at phase zero. Omitting frames uses the settled
    objective. Neither objective prices the compiler's initial cells.
    """
    receipts = sorted(set(receipt_phases))
    if type(period) is not int or period < 1 or not receipts or type(budget) is not int or budget < 0:
        raise ValueError("need a positive period, at least one receipt phase, and a nonnegative integer budget")
    if frames is not None and (type(frames) is not int or frames < 1):
        raise ValueError("a finite window must contain a positive integer number of frames")
    if any(type(r) is not int or not 0 <= r < period for r in (*receipts, *costs)):
        raise ValueError("phases must be integer residues inside the period")
    if any(type(weight) is not int or weight < 0 for weight in costs.values()):
        raise ValueError("tap acquisition weights must be nonnegative integers")

    phases = sorted(phase for phase, cost in costs.items() if cost <= budget)
    previous = [receipts[-1] - period, *receipts[:-1]]
    gaps = [(left, right - left, []) for left, right in zip(previous, receipts, strict=True)]
    for i, phase in enumerate(phases):
        index = bisect_left(receipts, phase) % len(receipts)
        offset = (phase - previous[index]) % period or period
        gaps[index][2].append((offset, costs[phase], 1 << i))
    for _, _, taps in gaps:
        taps.sort()

    best = _merge_options(period, frames, gaps, period, budget, bonus=False)
    if constant:
        limits = set()
        for start, length, taps in gaps:
            limits.update(_window_gap(period, frames, (start + length) % period, length - offset)[1]
                          for offset in [0, *(offset for offset, _, _ in taps)] if offset < length)
        limits.discard(0)
        for limit in sorted(limits):
            candidate = _merge_options(period, frames, gaps, limit, budget, bonus=True)
            if candidate is not None and candidate < best:
                best = candidate

    state, spent, _, mask = best
    selected = [phase for i, phase in enumerate(phases) if mask & (1 << i)]
    base, bonus = phase_window_cost(period, receipts, selected, constant=constant, frames=frames)
    if state != base - bonus:
        raise ValueError("optimized gap cost differs from the phase window formula")
    return {"taps": selected, "spent": spent, "state_bits": state, "base_state_bits": base,
            "constant_bonus": base - state}
