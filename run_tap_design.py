"""Verify weighted tap placement and compile selected minimum-state witnesses."""

import argparse
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from archive import write_part
from ic_kernel import graph_spec
from observe_outsider import digest, json_line, write_json
from phase_tap_design import optimize_phase_taps
from run_affine_realization import replay_witness
from run_phase_noise import check_trace
from run_visible_realization import check_witness, compile_visible, phase_inputs, rank_profile
from verify import read_json, read_jsonl_gzip
from visible_realization import phase_profile, settled_phase_cost, synthesize_visible


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("tap-design-results")
NATIVE_DESIGNS = (
    ("largest-gap-is-too-expensive", 16, (0, 5, 10), {0: 4, 5: 3, 10: 3}, 6, True, None),
    ("one-tap-without-constant", 10, (0, 6), {3: 1, 6: 1}, 2, False, None),
    ("two-taps-in-one-gap", 10, (0, 6), {3: 1, 6: 1}, 2, True, None),
    ("only-off-target-taps-affordable", 16, (3, 10), {2: 2, 4: 1, 9: 2, 10: 6}, 4, True, None),
    ("settled-window-selects-phase-three", 5, (0, 1), {1: 1, 3: 1}, 1, False, None),
    ("finite-window-selects-phase-one", 5, (0, 1), {1: 1, 3: 1}, 1, False, 5),
)


def subset_optimum(period, receipts, costs, budget, *, constant, finite_rank, frames=None):
    """Exhaust feasible subsets, optionally using data ranks to price each set."""
    phases = sorted(costs)
    best = None
    for size in range(len(phases) + 1):
        for taps in combinations(phases, size):
            spent = sum(costs[tap] for tap in taps)
            if spent > budget:
                continue
            if finite_rank:
                u, y = phase_inputs(period, frames or (2 * period - 1), taps, receipts, constant)
                state = sum(rank_profile(u, y))
            elif frames is not None:
                state = sum(phase_profile(period, frames, taps, receipts, constant=constant))
            else:
                state = settled_phase_cost(period, taps, receipts, constant=constant)
            mask = sum(1 << phases.index(tap) for tap in taps)
            score = state, spent, size, mask, list(taps)
            if best is None or score < best:
                best = score
    state, spent, _, _, selected = best
    return {"state_bits": state, "spent": spent, "taps": selected}


def verify_plan(period, receipts, costs, budget, constant, plan, *, finite_rank, frames=None):
    expected = subset_optimum(period, receipts, costs, budget, constant=constant, finite_rank=finite_rank, frames=frames)
    if any(plan[key] != value for key, value in expected.items()):
        raise ValueError("optimized tap set disagrees with independent subset enumeration")
    if frames is None:
        base = settled_phase_cost(period, plan["taps"], receipts, constant=False)
    else:
        u, y = phase_inputs(period, frames, plan["taps"], receipts, False)
        base = sum(rank_profile(u, y))
    if plan["base_state_bits"] != base or plan["constant_bonus"] != base - expected["state_bits"]:
        raise ValueError("base state or constant correction differs from the trace cost")


def check_small_budgets():
    rng = Random(2027)
    checked = rank_checked = 0
    for period in range(1, 19):
        for case in range(80):
            receipts = sorted(rng.sample(range(period), rng.randrange(1, period + 1)))
            candidates = rng.sample(range(period), rng.randrange(min(period, 8) + 1))
            costs = {phase: rng.randrange(11) for phase in candidates}
            budget = rng.randrange(22)
            constant = bool(case % 2)
            plan = optimize_phase_taps(period, receipts, costs, budget, constant=constant)
            finite_rank = period <= 8 and case < 24
            verify_plan(period, receipts, costs, budget, constant, plan, finite_rank=finite_rank)
            checked += 1
            rank_checked += int(finite_rank)
    return {"budget_instances": checked, "instances_priced_by_finite_ranks": rank_checked}


def check_finite_budgets():
    rng = Random(619)
    checked = rank_checked = 0
    for period in range(1, 19):
        for case in range(80):
            frames = rng.randrange(1, 3 * period + 1)
            receipts = sorted(rng.sample(range(period), rng.randrange(1, period + 1)))
            costs = {phase: rng.randrange(11) for phase in rng.sample(range(period), rng.randrange(min(period, 8) + 1))}
            budget = rng.randrange(22)
            constant = bool(case % 2)
            plan = optimize_phase_taps(period, receipts, costs, budget, constant=constant, frames=frames)
            finite_rank = period <= 8 and case < 24
            verify_plan(period, receipts, costs, budget, constant, plan, finite_rank=finite_rank, frames=frames)
            checked += 1
            rank_checked += int(finite_rank)
    return {"finite_budget_instances": checked, "finite_instances_priced_by_ranks": rank_checked}


def receipt_locations(gaps):
    """Encode positive cyclic gaps by endpoints, with the first gap wrapping."""
    receipts = [0]
    for distance in gaps[1:]:
        receipts.append(receipts[-1] + distance)
    return sum(gaps), receipts


def check_subset_sum_reduction():
    rng = Random(97)
    checked = 0
    for _ in range(100):
        weights = [rng.randrange(1, 20) for _ in range(rng.randrange(2, 11))]
        target = rng.randrange(sum(weights) + 1)
        reachable = 1
        for weight in weights:
            reachable |= reachable << weight
        period, receipts = receipt_locations([2 * weight for weight in weights])
        for constant in (False, True):
            plan = optimize_phase_taps(period, receipts, dict(zip(receipts, weights, strict=True)), target,
                                       constant=constant)
            if (plan["state_bits"] <= period - 2 * target) != bool(reachable & (1 << target)):
                raise ValueError("phase-placement decision differs from the encoded subset-sum instance")
            checked += 1
    return checked


def receipt_budget_oracle(receipts, gaps, costs, budget, max_gap):
    """Independent knapsack recurrence when the eligible taps are receipt phases."""
    labels = {(0, False): (0, 0, 0)}
    for i, (gap, cost) in enumerate(zip(gaps, costs, strict=True)):
        after = {}
        for (spent, hidden_max), (state, count, mask) in labels.items():
            alternatives = [((spent, hidden_max or gap == max_gap), (state + gap, count, mask))]
            if spent + cost <= budget:
                alternatives.append(((spent + cost, hidden_max), (state, count + 1, mask | (1 << i))))
            for key, option in alternatives:
                if key not in after or option < after[key]:
                    after[key] = option
        labels = after
    state, spent, _, mask = min((state - int(bonus), used, count, mask)
                               for (used, bonus), (state, count, mask) in labels.items())
    taps = [r for i, r in enumerate(receipts) if mask & (1 << i)]
    return state, spent, taps


def check_sparse_period():
    """Check a large binary-encoded period without expanding the history."""
    gaps = [10**11 + (i * 3571) % 8191 for i in range(26)]
    costs = [1 + (i * 11) % 17 for i in range(len(gaps))]
    budget = 38
    period, receipts = receipt_locations(gaps)
    candidates = dict(zip(receipts, costs, strict=True))
    plans = {}
    for label, frames in (("settled", None), ("finite", period // 3)):
        plan = optimize_phase_taps(period, receipts, candidates, budget, constant=True, frames=frames)
        if frames is None:
            lengths, longest = gaps, max(gaps)
        else:
            # This sparse window lies within the first period, and its event set is fixed by the receipts.
            observed = [r for r in receipts if r < frames]
            endpoints = [-1, *observed, frames]
            effective = [b - a for a, b in zip(endpoints, endpoints[1:])]
            lengths = [*effective[:-1], *([0] * (len(receipts) - len(observed)))]
            longest = max(effective)
        if (plan["state_bits"], plan["spent"], plan["taps"]) != receipt_budget_oracle(receipts, lengths, costs,
                                                                                       budget, longest):
            raise ValueError("large-period objective differs from knapsack recurrence")
        plans[label] = {"frames": frames, "plan": plan}
    return {"period": period, "candidate_count": len(receipts), "budget": budget, **plans}


def check_short_window_reversal():
    period, receipts, costs, budget = 5, (0, 1), {1: 1, 3: 1}, 1
    settled = optimize_phase_taps(period, receipts, costs, budget, constant=False)
    finite = optimize_phase_taps(period, receipts, costs, budget, constant=False, frames=period)
    u0, y0 = phase_inputs(period, period, (), receipts, False)
    empty_state = sum(rank_profile(u0, y0))
    cases = []
    for tap in costs:
        u, y = phase_inputs(period, period, (tap,), receipts, False)
        cases.append({"tap": tap, "period_window_state_bits": sum(rank_profile(u, y)),
                      "settled_state_bits": settled_phase_cost(period, (tap,), receipts, constant=False)})
    if (settled["taps"] != [3] or finite["taps"] != [1] or empty_state != 2
            or [(row["period_window_state_bits"], row["settled_state_bits"]) for row in cases] != [(1, 4), (2, 3)]):
        raise ValueError("short-window acquisition example did not reverse the settled tap ranking")
    return {"period": period, "receipts": list(receipts), "budget": budget, "no_tap_window_state_bits": empty_state,
            "cases": cases, "finite_plan": finite, "settled_plan": settled}


def native_design(design):
    name, period, receipts, costs, budget, constant, objective_frames = design
    plan = optimize_phase_taps(period, receipts, costs, budget, constant=constant, frames=objective_frames)
    verify_plan(period, receipts, costs, budget, constant, plan, finite_rank=True, frames=objective_frames)
    frames = objective_frames or (2 * period - 1)
    u, observed = phase_inputs(period, frames, plan["taps"], receipts, constant)
    y = [row + (0,) * (3 - len(row)) for row in observed]
    witness = synthesize_visible(u, y)
    if witness["state_bits"] != plan["state_bits"]:
        raise ValueError("optimal design did not attain the predicted state in finite history")
    circuit = check_witness(u, y, witness)
    proof = {"id": name, "period": period, "receipts": list(receipts), "tap_costs": sorted(costs.items()),
             "budget": budget, "constant": constant, "frames": frames, "objective_frames": objective_frames,
             "plan": plan, "witness": witness}
    return proof, u, y, circuit


def summarize(proofs):
    split = {case["id"]: case["plan"] for case in proofs}
    plain = split["one-tap-without-constant"]
    affine = split["two-taps-in-one-gap"]
    if (plain["taps"], affine["taps"], plain["state_bits"], affine["state_bits"]) != ([6], [3, 6], 4, 3):
        raise ValueError("constant correction no longer distinguishes the two tap designs")
    return {"status": "passed", **check_small_budgets(), **check_finite_budgets(),
            "subset_sum_cases": check_subset_sum_reduction(),
            "sparse_period": check_sparse_period(), "short_window_reversal": check_short_window_reversal(),
            "native_worlds_replayed": len(proofs),
            "certificates_sha256": digest(proofs)}


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    proofs = []
    with TemporaryDirectory(prefix=".weighted-taps-", dir=output) as temp:
        directory = Path(temp)
        with write_part(directory / "worlds.jsonl.gz") as stream:
            for design in NATIVE_DESIGNS:
                proof, u, y, circuit = native_design(design)
                row = replay_witness(proof["id"], y, *compile_visible(u, circuit, expose_inputs=True))
                check_trace(row, u, y)
                stream.write(json_line(row) + "\n")
                proofs.append({**proof, "sizes": row["sizes"]})
        result = summarize(proofs)
        write_json(directory / "certificates.json", proofs)
        write_json(directory / "verification.json", result)
        for name in ("worlds.jsonl.gz", "certificates.json", "verification.json"):
            (directory / name).replace(output / name)
    return result


def verify_archive(output):
    proofs = read_json(output / "certificates.json")
    for design, proof, row in zip(NATIVE_DESIGNS, proofs, read_jsonl_gzip(output / "worlds.jsonl.gz"), strict=True):
        expected, u, y, circuit = native_design(design)
        net, sizes = compile_visible(u, circuit, expose_inputs=True)
        if (json_line(proof) != json_line({**expected, "sizes": sizes}) or row["sizes"] != sizes
                or digest(row["initial"]) != digest(graph_spec(net))
                or row["case"] != {"id": proof["id"], "schedule": "fifo", "phase": 0}):
            raise ValueError("archived design or native ledger differs from the recomputed optimum")
        check_trace(row, u, y)
    result = summarize(proofs)
    if result != read_json(output / "verification.json"):
        raise ValueError("tap-design audit differs from the replayed evidence")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true", help="verify an existing archive")
    args = parser.parse_args()
    print(json_line(verify_archive(args.output) if args.verify else run(args.output)))


if __name__ == "__main__":
    main()
