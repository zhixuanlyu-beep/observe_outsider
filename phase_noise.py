"""Exact distances for aligned, single-receipt phase traces."""

from visible_realization import settled_phase_cost


def phase_threshold(period, taps, *, constant):
    """State required when the sole requested pulse is at the end of a period."""
    taps = tuple(taps)
    if period < 2 or any(not 0 <= phase < period for phase in taps):
        raise ValueError("need a period of at least two with taps inside it")
    return settled_phase_cost(period, taps, (period - 1,), constant=constant)


def joint_distance(period, frames, taps, state_cap, *, constant):
    """Distance with free candidate inputs and unit errors on taps and receipt."""
    if frames < 1 or state_cap < 0:
        raise ValueError("need a positive horizon and nonnegative state cap")
    threshold = phase_threshold(period, taps, constant=constant)
    return frames // period if state_cap < threshold else 0


def memoryless_input_distance(period, frames, taps, *, constant):
    """Distance when only tap bits may change and charged state is zero.

    The optional affine constant is trusted. None denotes an impossible fit.
    """
    if frames < 1:
        raise ValueError("need a positive horizon")
    taps = set(taps)
    phase_threshold(period, taps, constant=constant)
    if period - 1 in taps or frames < period:
        return 0
    if not taps:
        return None
    cycles, remainder = divmod(frames, period)
    counts = [cycles + int(phase < remainder) for phase in taps]
    linear = cycles + min(counts)
    if constant:
        absent_nonpulse = frames - cycles - sum(counts)
        return min(linear, absent_nonpulse)
    return linear
