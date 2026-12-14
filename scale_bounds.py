"""Translate completed native search layers into cell-budget certificates."""


def certify(ordinary, external, unseen_ordinary_floor):
    """Use the first unsearched ordinary layer's inclusive compiler-cost floor."""
    ordinary_upper = None if ordinary is None else ordinary["cells"]
    external_upper = None if external is None else external["cells"]
    covered = unseen_ordinary_floor - 1
    excluded = covered if ordinary_upper is None else min(covered, ordinary_upper - 1)
    lower = excluded + 1

    ratio = None
    if ordinary_upper is not None and external_upper is not None and ordinary_upper <= external_upper:
        result = "ordinary-within-external"
    elif external_upper is not None and lower > external_upper:
        result = "ordinary-excluded-at-external"
        ratio = {"numerator": lower, "denominator": external_upper}
    else:
        result = "undecided"

    return {
        "U_O": ordinary_upper,
        "U_E": external_upper,
        "L_O": lower,
        "ordinary_budget_covered_through": covered,
        "ordinary_budget_excluded_through": excluded,
        "first_unsearched_ordinary_cost_floor": unseen_ordinary_floor,
        "result": result,
        "gap_lower_ratio": ratio,
    }
