"""Frozen control queries and independently labelled acceptance oracles."""

from collections import Counter, defaultdict
from itertools import permutations, product

from observe_outsider import digest
from run_scale import observation_key
from scale_followup import make_query
from scale_followup_observer import DEFAULT_LAYERS, ORDINARY, XOR
from scale_verification_model import LAWS, history_masks, labelled_backgrounds, simulate
from scale_verification_model import independent_cells as unary_cells
from verify import require


STRESS_CAPS = {4: 512, 8: 1024, 12: 1536}
CONFLICT_ASSUMPTION = "Each observed receipt equals the same deterministic f of its observed local input."


def _stress_id(case, frames):
    return f"control/stress/{case}/{frames}"


def control_queries(matrix, indexed):
    """Build requests from observable data and fixed cell caps."""
    for case in matrix["stress_cases"]:
        for frames in matrix["budgets"]:
            row = indexed[case, "passive", frames]
            yield make_query(_stress_id(case, frames), row["history"], "passive", STRESS_CAPS[frames],
                             layers=DEFAULT_LAYERS)

    for pair in matrix["suffix_pairs"]:
        frames = pair["common_prefix"]
        for side in ("a", "b"):
            row = indexed[pair[side], "passive", frames]
            yield make_query(f"control/suffix/{pair['id']}/{side}", row["history"], "passive", 320,
                             layers=DEFAULT_LAYERS)

    passive = indexed["boundary/constant-zero/fifo", "passive", 4]["history"]
    augmented = [tuple([tick % 2] * 7) for tick in range(4)]
    fixtures = (("passive", passive, ORDINARY, 0, 202), ("passive", passive, ORDINARY, 1, 228),
                ("passive", passive, ORDINARY, 2, 254), ("passive", passive, XOR, 1, 264),
                ("passive", passive, XOR, 2, 290), ("x", augmented, ORDINARY, 1, 290))
    for interface, history, kind, layer, exact in fixtures:
        for label, cap in (("equal", exact), ("below", exact - 1)):
            yield make_query(f"control/tiny/{interface}/{kind}/{layer}/{label}", history, interface, cap,
                             layers={kind: (layer,)})


def independent_cells(spec, interface, frames):
    updates = [component["source"] for component in spec["components"]]
    merges = [source for source in updates if isinstance(source, dict)]
    if not merges:
        return unary_cells(spec, interface, frames)
    require(len(merges) == 1 and merges[0]["merge"] == "xor" and spec["external"] is None,
            "independent cost model expects a single ordinary XOR update")
    producers = ("k", *range(len(updates)))
    readouts = 7 if interface == "x" else 4
    total = 3 * len(producers)
    for tick in range(frames):
        uses = Counter(("k", *spec["ports"]))
        if interface == "x":
            uses.update(spec["ports"])
        total += 24 + 4 * readouts
        if tick + 1 < frames:
            uses["k"] += 1
            total += 8 * len(producers)
            for source in updates:
                if isinstance(source, dict):
                    uses[source["left"]] += 1
                    uses[source["right"]] += 2
                    total += 10
                else:
                    uses[source] += 1
        total += sum(abs(uses[signal] - 1) for signal in producers)
    return total


def _labelled_xor(n):
    labels = ("k", *range(n))
    endpoints = tuple(permutations(labels, 2))
    for sink in range(n):
        for left_right, sources, law, phase, initial in product(
                endpoints, product(labels, repeat=n + 2), LAWS, (0, 1), product((0, 1), repeat=n)):
            left, right = left_right
            updates = list(sources[3:])
            updates.insert(sink, {"merge": "xor", "left": left, "right": right})
            yield {"law": law, "clock_phase": phase, "ports": sources[:3], "external": None,
                   "components": [{"source": source, "initial": value}
                                  for source, value in zip(updates, initial, strict=True)]}


def exhaust_small_layers(main, records):
    """Compute minima without canonicalizing wiring or solving native equations."""
    wanted = defaultdict(dict)
    minima = {}
    for row in [*main, *(record["query"] for record in records.values())]:
        interface, history = row["interface"], row["history"]
        key = observation_key(interface, history)
        wanted[interface, len(history)][history_masks(history)] = key
        minima[key] = {ORDINARY: [None] * 3, XOR: [None] * 3}

    counts = {ORDINARY: [0] * 3, XOR: [0] * 3}
    windows = [(index, (1 << frames) - 1, 7 if interface == "x" else 4, interface, frames)
               for (interface, frames), index in wanted.items()]
    for kind, candidates in ((ORDINARY, labelled_backgrounds), (XOR, _labelled_xor)):
        for layer in range(3):
            for spec in candidates(layer):
                counts[kind][layer] += 1
                observations = history_masks(simulate(spec, "x", 12)[0])
                for index, mask, width, interface, frames in windows:
                    key = index.get(tuple(column & mask for column in observations[:width]))
                    if key is None:
                        continue
                    old = minima[key][kind][layer]
                    cells = independent_cells(spec, interface, frames)
                    if old is None or cells < old:
                        minima[key][kind][layer] = cells

    checked = 0
    boundaries = []
    for record in records.values():
        query = record["query"]
        small = minima[observation_key(query["interface"], query["history"])]
        cap = query["budget"]
        for stage in record["result"]["stages"]:
            kind, layer = stage["kind"], stage["layer"]
            if layer > 2 or stage["status"] not in ("completed", "skipped"):
                continue
            checked += 1
            expected = small[kind][layer]
            in_budget = expected if expected is not None and expected <= cap else None
            cells = None if stage["winner"] is None else stage["winner"]["cells"]
            require(cells == in_budget, f"labelled minimum differs from native checkpoint {query['id']}/{kind}/{layer}")
            if query["id"].startswith("control/tiny/"):
                label = query["id"].rsplit("/", 1)[1]
                require(expected == cap + (label == "below"), "boundary fixture has an unexpected labelled minimum")
                coverage = stage["floor"] - 1 if stage["status"] == "skipped" else cap
                excluded = min(coverage, cells - 1) if cells is not None else coverage
                require(excluded == expected - 1, "native boundary has a different exclusion interval")
                boundaries.append({"id": query["id"], "budget": cap, "minimum": expected,
                                   "status": stage["status"], "excluded_through": excluded})
    require(len(boundaries) == 12, "tiny grammar boundary probes are incomplete")
    return {"labelled_worlds": counts, "prefixes": len(minima), "checkpoints": checked, "boundaries": boundaries}, {
        row["observation"]: minima[row["observation"]][ORDINARY] for row in main}


def verify_controls(matrix, worlds, records):
    cases = {case["id"]: case for case in matrix["cases"]}
    stress = []
    for case in matrix["stress_cases"]:
        for frames in matrix["budgets"]:
            world = worlds[case, "passive", frames]
            query_result = records[_stress_id(case, frames)]["result"]
            winners = [(stage["winner"], stage["kind"]) for stage in query_result["stages"] if stage["winner"] is not None]
            require(winners, "stress control did not find an ordinary witness")
            winner, kind = min(winners, key=lambda item: (item[0]["cells"], item[0]["id"]))
            actual = independent_cells(cases[case]["world"], "passive", frames)
            require(winner["cells"] <= actual == world["world_initial_cells"], "stress witness exceeds the true native cost")
            stress.append({"case": case, "frames": frames, "grammar": kind, "witness": winner["id"],
                           "witness_cells": winner["cells"], "world_cells": actual})

    suffix = []
    for pair in matrix["suffix_pairs"]:
        frames, full = pair["common_prefix"], max(matrix["budgets"])
        a, b = (worlds[pair[side], "passive", full]["history"] for side in ("a", "b"))
        require(a[:frames] == b[:frames] and a[frames:] != b[frames:], "suffix fixture is invalid")
        left, right = (records[f"control/suffix/{pair['id']}/{side}"] for side in ("a", "b"))
        require(tuple(map(tuple, left["query"]["history"])) == tuple(map(tuple, right["query"]["history"])) == a[:frames]
                and left["result"] == right["result"] and left["trace"] == right["trace"]
                and any(stage["status"] == "completed" for stage in left["result"]["stages"]),
                "equal prefixes produced different native searches")
        suffix.append({"pair": pair["id"], "common_frames": frames, "result_sha256": digest(left["result"])})
    return {"stress": stress, "suffix": suffix}


def x_conflict_certificates(matrix, indexed):
    certificates = []
    for (case, interface, frames), row in indexed.items():
        if interface != "x":
            continue
        seen = {}
        pair = None
        for tick, observation in enumerate(row["history"], 1):
            for port in range(3):
                local, receipt = observation[port + 4], observation[port + 1]
                point = {"frame": tick, "port": port, "receipt": receipt}
                old = seen.setdefault(local, point)
                if old["receipt"] != receipt:
                    pair = {"case": case, "frames": frames, "observation": row["observation"], "local_input": local,
                            "first": old, "second": point, "assumption": CONFLICT_ASSUMPTION}
                    break
            if pair is not None:
                certificates.append(pair)
                break
    return certificates


def verify_x_conflicts(matrix, worlds, archived):
    x_worlds = {(case, frames): world for (case, interface, frames), world in worlds.items() if interface == "x"}
    expected = set()
    ordinary_controls = 0
    for key, world in x_worlds.items():
        outcomes = {local: set() for local in (0, 1)}
        for frame in world["history"]:
            for local, receipt in zip(frame[4:7], frame[1:4], strict=True):
                outcomes[local].add(receipt)
        conflict = any(len(receipts) > 1 for receipts in outcomes.values())
        if conflict:
            expected.add(key)
        if not world["world_has_external"]:
            require(not conflict, "pure ordinary control violated its shared deterministic receipt law")
            ordinary_controls += 1

    checked = set()
    for certificate in archived:
        key = certificate["case"], certificate["frames"]
        world = x_worlds[key]
        require(key not in checked and certificate["observation"] == world["observation"]
                and certificate["assumption"] == CONFLICT_ASSUMPTION, "invalid x conflict association")
        checked.add(key)
        first, second = certificate["first"], certificate["second"]
        for point in (first, second):
            frame, port = point["frame"], point["port"]
            require(1 <= frame <= key[1] and 0 <= port < 3, "x conflict coordinate is out of range")
            observation = world["history"][frame - 1]
            require(observation[4 + port] == certificate["local_input"] and observation[1 + port] == point["receipt"],
                    "x conflict disagrees with the verified observed bits")
        require(first["receipt"] != second["receipt"], "x conflict receipts are equal")
    require(expected and checked == expected, "x conflict inventory differs from the replayed observations")
    return {"certificates": len(checked), "ordinary_controls_without_conflict": ordinary_controls,
            "x_prefixes_checked": len(x_worlds), "assumption": CONFLICT_ASSUMPTION}
