"""Replay scale-separation traces and independently audit the claims and ledgers."""

import argparse
from functools import lru_cache
from itertools import product
from pathlib import Path
from random import Random

from literal_replay import replay
from observe_outsider import json_line, write_json
from verify import digest, read_json, read_jsonl_gzip, require
from verify_scale import read_atom


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("scale-separation-results")
FORMAT = "observe-outsider-scale-separation-v1"
KINDS = ("external-counter", "external-tape", "local-counter", "frozen-ring", "direct-ring")


def independent_sizes(m, frames, kind):
    """Price the signals by their consumers, independently of the IC builder."""
    counters = kind in ("external-counter", "local-counter")
    external = kind in ("external-counter", "external-tape")
    ring = kind in ("frozen-ring", "direct-ring")
    steps = frames - 1
    negation_and_xors = (8 + 10 * (m - 1)) * steps
    carry_gates = 5 * (m - 1) * frames
    cells = {"clock": 3 + 8 * steps, "receipt_logic": 24 * frames, "readout": 16 * frames,
             "fanout_and_discard": steps, "initial_state": 0, "updates": 0, "merge_logic": 0,
             "external_entity": 0, "external_entry": 0}

    if ring:
        bits = 3 * frames
        cells["initial_state"] = 3 * bits
        if kind == "frozen-ring":
            cells["updates"] = 8 * bits * steps
            # Three repeated head reads on update frames and all but the final heads discarded.
            cells["fanout_and_discard"] += 3 * steps + bits - 3
    else:
        # The shared quiescent input feeds three selectors on the external side and two on the local side.
        cells["receipt_logic"] += 3
        cells["fanout_and_discard"] += (3 if external else 2) * frames - 1
        if counters:
            bits = m
            # Fanout of bit 0, the remaining bits and the intermediate carries on update frames.
            cells["fanout_and_discard"] += (3 + (m - 1) + 2 * (m - 2)) * steps
            if external:
                cells["external_entity"] = 3 * bits + negation_and_xors + carry_gates
            else:
                cells["initial_state"] = 3 * bits
                cells["updates"] = negation_and_xors
                cells["merge_logic"] = carry_gates
        else:
            bits = frames
            cells["external_entity"] = 3 * bits
        if external:
            cells["external_entry"] = 10 * frames
            cells["fanout_and_discard"] += frames  # XOR takes the action twice.
    return {"world_initial_cells": sum(cells.values()), "world_cells_by_use": cells, "state_bits": bits}


def read_passive(view, frames):
    return [[read_atom(view, f"K{frame}"), *(read_atom(view, f"R{frame}.{port}") for port in range(3))]
            for frame in range(1, frames + 1)]


def audit_world(row, m, frames, kind, expected):
    case = {"id": f"m{m}/t{frames}/{kind}", "m": m, "kind": kind, "schedule": "fifo"}
    require(row["case"] == case and row["frames"] == frames and row["interface"] == "passive"
            and row["status"] == "complete", "unexpected native circuit or frame window")
    sizes = independent_sizes(m, frames, kind)
    require(row["sizes"] == sizes and len(row["initial"]["ids"]) == sizes["world_initial_cells"],
            f"cell allocations differ on {case['id']}")
    view, stats = replay(row)
    require(read_passive(view, frames) == row["history"] == expected, f"passive replay differs on {case['id']}")
    return {"id": case["id"], "sizes": sizes}, stats["steps"]


@lru_cache(maxsize=256)
def hankel_rank(difference):
    """Independently eliminate Hankel columns from the first pivot down."""
    if not difference:
        return 0
    height = (len(difference) + 1) // 2
    columns = [list(difference[start:start + height]) for start in range(len(difference) + 1 - height)]
    rank = 0
    for row in range(height):
        pivot = next((index for index in range(rank, len(columns)) if columns[index][row]), None)
        if pivot is not None:
            columns[rank], columns[pivot] = columns[pivot], columns[rank]
            for index in range(rank + 1, len(columns)):
                if columns[index][row]:
                    columns[index] = [a ^ b for a, b in zip(columns[index], columns[rank], strict=True)]
            rank += 1
    return rank


def audit_prefix(row, history, worlds):
    m, q, frames = row["m"], row["q"], row["frames"]
    require(q == 1 << m and row["history"] == history and row["worlds"] == worlds,
            "prefix does not point to its independently replayed circuits")
    lanes = []
    for port, lane in enumerate(zip(*(frame[1:] for frame in history), strict=True)):
        difference = tuple(a ^ b for a, b in zip(lane, lane[2:]))
        onset = difference.index(1) + 1 if 1 in difference else None
        lanes.append({"port": port, "two_step_difference": list(difference), "first_one_at": onset,
                      "hankel_rank": hankel_rank(difference)})
    delay = max(lane["first_one_at"] or 0 for lane in lanes)
    rank = max(lane["hankel_rank"] for lane in lanes)
    require(delay == (q - 2 if frames >= q else 0), "incorrect delayed-pulse onset")
    if frames == q - 1:
        require(rank == 0 and all(not any(lane["two_step_difference"]) for lane in lanes),
                "a prefix before the first pulse has a spurious state bound")
    if frames == 2 * q:
        require(rank == q - 2, "the two-period Hankel rank does not recover the state bound")
    n = max(delay, rank)
    require(row["affine"] == {"delay_state_bits_lower": delay, "hankel_state_bits_lower": rank,
                             "state_bits_lower": n, "lanes": lanes}, "invalid affine certificate")

    # Clock and n states take 8T-5 cells each. Passive I/O plus the per-frame
    # minimum number of copies uses 44T-4 cells, plus terminal fanout or discard.
    ordinary = (8 * frames - 5) * (n + 1) + 44 * frames - 4 + abs(n - 3)
    external = worlds["external-counter"]["sizes"]["world_initial_cells"]
    require(row["frozen"] == {"ordinary_cells_lower": ordinary, "external_cells": external,
                             "saving_fraction": {"numerator": ordinary - external, "denominator": ordinary},
                             "meets_20_percent": 4 * ordinary >= 5 * external}, "invalid frozen comparison")

    direct = worlds["direct-ring"]["sizes"]["world_initial_cells"]
    common = sum(worlds["external-counter"]["sizes"]["world_cells_by_use"][key]
                 for key in ("clock", "receipt_logic", "readout")) - 3
    require(direct == 58 * frames - 6 and common == 48 * frames - 5,
            "direct ring or external shared-cost formulas differ from the ledgers")
    require(row["direct"] == {"ordinary_cells_upper": direct, "external_common_cells_lower": common,
                             "saving_ceiling": {"numerator": direct - common, "denominator": direct}},
            "invalid direct comparison")

    totals = {kind: world["sizes"]["world_initial_cells"] for kind, world in worlds.items()}
    tape = totals["external-tape"]
    local = totals["local-counter"]
    frozen = totals["frozen-ring"]
    require(external - local == 12 * frames and frozen - direct == (24 * frames + 6) * (frames - 1),
            "paired measurement differs from the entry or update allocation")
    require(row["pairings"] == {
        "timing": {"reference": "external-tape", "candidate": "external-counter",
                   "saving_fraction": {"numerator": tape - external, "denominator": tape}},
        "entry": {"reference": "local-counter", "candidate": "external-counter",
                  "saving_fraction": {"numerator": -12 * frames, "denominator": local}},
        "updates": {"reference": "frozen-ring", "candidate": "direct-ring",
                    "saving_fraction": {"numerator": (24 * frames + 6) * (frames - 1), "denominator": frozen}},
    }, "invalid paired savings")


def exhaustive_affine_checks():
    """Enumerate every labelled affine transition and scalar output for n <= 2."""
    layers = []
    for n in range(3):
        vectors = range(1 << n)
        frames = 2 * n + 6
        checked = largest_onset = largest_rank = 0
        for matrix in product(vectors, repeat=n):
            action = [sum(((mask & x).bit_count() % 2) << i for i, mask in enumerate(matrix)) for x in vectors]
            for coupling, offset, start, phase in product(vectors, vectors, vectors, (0, 1)):
                clocks = [phase ^ (tick % 2) for tick in range(frames)]
                states = [start]
                for clock in clocks[:-1]:
                    states.append(action[states[-1]] ^ (coupling * clock) ^ offset)
                differences = [a ^ b for a, b in zip(states, states[2:])]
                require(all(b == action[a] for a, b in zip(differences, differences[1:])),
                        "affine state difference failed to follow the homogeneous update")
                for output, clock_term, constant in product(vectors, (0, 1), (0, 1)):
                    receipts = [((x & output).bit_count() % 2) ^ (k * clock_term) ^ constant
                                for x, k in zip(states, clocks, strict=True)]
                    diff = tuple(a ^ b for a, b in zip(receipts, receipts[2:]))
                    require(diff == tuple((x & output).bit_count() % 2 for x in differences),
                            "affine receipt differences failed to cancel clock or constant")
                    onset = diff.index(1) + 1 if 1 in diff else 0
                    rank = hankel_rank(diff)
                    require(onset <= n and rank <= n, "small affine circuit violated the state bound")
                    largest_onset = max(largest_onset, onset)
                    largest_rank = max(largest_rank, rank)
                    checked += 1
        require(largest_onset == largest_rank == n, "small affine enumeration did not exercise a tight bound")
        layers.append({"state_bits": n, "frames": frames, "circuits_checked": checked,
                       "largest_first_difference_index": largest_onset, "largest_hankel_rank": largest_rank})
    return layers


def arbitrary_ring_checks():
    from ic_kernel import graph_spec, reduce_net
    from scale_separation_world import compile_ring

    rng = Random(17)
    fixtures = []
    for frames in (1, 2, 3, 7, 16, 31, 64, 128):
        for phase in (0, 1):
            patterns = {"quiescent": [[0, 0, 0] for _ in range(frames)],
                        "asymmetric": [[1, tick % 2, int(tick == frames - 1)] for tick in range(frames)],
                        "seeded": [[rng.getrandbits(1) for _ in range(3)] for _ in range(frames)]}
            for pattern, lanes in patterns.items():
                history = [[phase ^ (tick % 2), *bits] for tick, bits in enumerate(lanes)]
                net, sizes = compile_ring(history, frozen=False)
                require(sizes == independent_sizes(2, frames, "direct-ring")
                        and len(net.nodes) == 58 * frames - 6, "arbitrary-history direct ring exceeded its bound")
                initial = graph_spec(net)
                resources = reduce_net(net)
                trace = resources.pop("trace")
                view, _ = replay({"case": {"schedule": "fifo"}, "initial": initial, "terminal": graph_spec(net),
                                  "trace": trace, "resources": resources, "status": "complete"})
                require(read_passive(view, frames) == history, "direct ring failed to replay an arbitrary history")
                fixtures.append({"frames": frames, "clock_phase": phase, "pattern": pattern,
                                 "history_sha256": digest(history), "initial_cells": resources["initial_cells"]})
    return fixtures


def verify_archive(output):
    manifest = read_json(output / "manifest.json")
    require(manifest == {"format": FORMAT, "interface": "passive", "counter_bits": [2, 3, 4, 5, 6],
                         "world_archive": "worlds.jsonl.gz", "prefixes": "prefixes.json", "summary": "summary.json"},
            "unexpected scale-separation manifest")
    prefixes = read_json(output / manifest["prefixes"])
    indexed = {(row["m"], row["frames"]): row for row in prefixes}
    expected = {(m, frames) for m in range(2, 7) for frames in ((1 << m) - 1, 1 << m, 2 << m)}
    require(len(prefixes) == len(expected) and indexed.keys() == expected, "invalid prefix inventory")

    steps = world_runs = total_frames = 0
    with_worlds = {key: {} for key in indexed}
    for row in read_jsonl_gzip(output / manifest["world_archive"]):
        m, frames, kind = row["case"]["m"], row["frames"], row["case"]["kind"]
        key = m, frames
        require(key in indexed and kind in KINDS and kind not in with_worlds[key], "invalid native world inventory")
        history = [[(frame - 1) % 2, int(frame % (1 << m) == 0), 0, 0] for frame in range(1, frames + 1)]
        with_worlds[key][kind], interactions = audit_world(row, m, frames, kind, history)
        steps += interactions
        world_runs += 1
        total_frames += frames

    first, repeated = [], []
    for (m, frames), row in sorted(indexed.items()):
        worlds = with_worlds[m, frames]
        require(worlds.keys() == set(KINDS), "missing pairing in the native archive")
        q = 1 << m
        history = [[(frame - 1) % 2, int(frame % q == 0), 0, 0] for frame in range(1, frames + 1)]
        audit_prefix(row, history, worlds)
        if row["frozen"]["meets_20_percent"]:
            if frames == q:
                first.append(m)
            if frames == 2 * q:
                repeated.append(m)
    pairs = [[m, m + 1] for m in first if m + 1 in first]
    ceilings = [row["direct"]["saving_ceiling"] for row in prefixes]
    direct_ceiling = all(50 * x["numerator"] < 9 * x["denominator"] for x in ceilings)
    summary = {"world_runs": world_runs, "prefix_certificates": len(prefixes),
               "first_pulse_scales_at_20_percent": first, "adjacent_first_pulse_scales_at_20_percent": pairs,
               "repeated_pulse_scales_at_20_percent": repeated, "direct_ceiling_below_18_percent": direct_ceiling}
    require(summary == read_json(output / manifest["summary"]), "run summary differs from the replayed comparisons")
    return {"format": FORMAT, "status": "passed", "worlds_replayed": world_runs, "frames_replayed": total_frames,
            "interactions_replayed": steps, "pairings_checked": 3 * len(prefixes),
            "pre_pulse_prefixes_checked": sum(row["frames"] == row["q"] - 1 for row in prefixes),
            "certificates_checked": len(prefixes), "two_period_hankel_ranks":[
                {"m": m, "rank": indexed[m, 2 << m]["affine"]["hankel_state_bits_lower"]} for m in range(2, 7)],
            "affine_exhaustive_layers": exhaustive_affine_checks(), "arbitrary_ring_histories": arbitrary_ring_checks(),
            "summary": summary, "prefixes_sha256": digest(prefixes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = verify_archive(args.output)
    write_json(args.output / "verification.json", result)
    print(json_line({key: value for key, value in result.items() if key != "arbitrary_ring_histories"}))


if __name__ == "__main__":
    main()
