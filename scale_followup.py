"""Frozen follow-up inputs and the translation from checkpoints to certificates."""

from collections import Counter
from pathlib import Path

from ic_kernel import reduce_net
from observe_outsider import digest
from run_scale import DEFAULT_OUTPUT as DEFAULT_BASELINE
from run_scale import FORMAT as BASELINE_FORMAT
from run_scale import OBSERVER_ARCHIVE, WORLD_ARCHIVE, observation_key, world_jobs
from scale_bounds import certify
from scale_followup_observer import ORDINARY, XOR, search
from scale_grammar import witness_spec
from scale_matrix import load_frozen
from scale_world import compile_world, cost_floor, read_history
from verify import read_json, require


DEFAULT_OUTPUT = Path(__file__).resolve().with_name("scale-followup-results")
FORMAT = "observe-outsider-scale-followup-v1"
TRACE_FILE = "observer.jsonl.gz"
PREFIX_FILE = "prefixes.json"
CONFLICT_FILE = "x-conflicts.json"
MAIN_LAYERS = {ORDINARY: (5,), XOR: (1, 2, 3, 4)}
BOUNDS = tuple(certify(None, None, 1))


def row_key(row):
    return row["case"], row["interface"], row["frames"]


def load_baseline(directory):
    matrix = load_frozen()
    manifest = read_json(directory / "manifest.json")
    require(manifest == {"format": BASELINE_FORMAT, "matrix_sha256": digest(matrix),
                         "limits": {"ordinary_limit": 4, "external_limit": 2, "limit_interactions": None},
                         "world_archive": WORLD_ARCHIVE, "observer_archive": OBSERVER_ARCHIVE,
                         "prefixes": PREFIX_FILE}, "followup requires the completed frozen baseline")
    prefixes = read_json(directory / PREFIX_FILE)
    indexed = {}
    for row, (case, interface, frames) in zip(prefixes, world_jobs(matrix), strict=True):
        require(row_key(row) == (case["id"], interface, frames) and row["group"] == case["group"]
                and row["background_components"] == len(case["world"]["components"])
                and row["world_has_external"] == (case["world"]["external"] is not None)
                and row["observation"] == observation_key(interface, row["history"])
                and len(row["history"]) == frames, "baseline prefix inventory differs from the frozen matrix")
        indexed[row_key(row)] = row
    source = {"matrix_sha256": digest(matrix), "baseline_manifest_sha256": digest(manifest),
              "baseline_prefixes_sha256": digest(prefixes)}
    return matrix, manifest, indexed, source


def main_prefixes(indexed):
    return [row for row in indexed.values() if row["group"] == "main" and row["world_has_external"]
            and row["interface"] == "passive"]


def make_query(identifier, history, interface, budget, *, layers, limit_interactions=None):
    return {"id": identifier, "history": [list(row) for row in history], "interface": interface,
            "budget": budget, "layers": {kind: list(layer) for kind, layer in layers.items()},
            "limit_interactions": limit_interactions}


def main_query(row, limit_interactions):
    if row["U_E"] is None:
        return None
    return make_query(f"main/{row['observation']}/{row['U_E']}", row["history"], "passive", row["U_E"],
                      layers=MAIN_LAYERS, limit_interactions=limit_interactions)


def check_native_witness(winner, kind, interface, history):
    spec = witness_spec(winner)
    merges = sum(isinstance(component["source"], dict) for component in spec["components"])
    require(spec["external"] is None and len(spec["components"]) == winner["layer"]
            and merges == int(kind == XOR), "witness belongs to a different ordinary layer or grammar")
    net, _ = compile_world(spec, interface, len(history))
    require(len(net.nodes) == winner["cells"], "native witness cost differs from the compiled graph")
    reduce_net(net)
    require(read_history(net, interface, len(history)) == tuple(map(tuple, history)),
            "ordinary witness did not replay the prefix")
    return {**winner, "world": spec}


def run_query(query):
    history, interface = query["history"], query["interface"]
    result, trace = search(history, interface, query["budget"], layers=query["layers"],
                           limit_interactions=query["limit_interactions"])
    for stage in result["stages"]:
        if stage["winner"] is not None:
            stage["winner"] = check_native_witness(stage["winner"], stage["kind"], interface, history)
    return {"query": query, "result": result, "trace": trace}


def best_witness(winners):
    return min((winner for winner in winners if winner is not None),
               key=lambda winner: (winner["cells"], winner["id"]), default=None)


def stage_floor(stage, budget):
    return max(stage["floor"], budget + 1) if stage["status"] == "completed" else stage["floor"]


def make_prefix(row, record):
    frames, interface, budget = row["frames"], row["interface"], row["U_E"]
    stages = [] if record is None else record["result"]["stages"]
    unary = [stage for stage in stages if stage["kind"] == ORDINARY]
    xor = [stage for stage in stages if stage["kind"] == XOR]

    ordinary = best_witness([row["ordinary"], *(stage["winner"] for stage in unary)])
    first_unsearched = len(row["ordinary_layers"])
    unary_floor = cost_floor(first_unsearched, interface, frames)
    if unary:
        unary_floor = min(stage_floor(unary[0], budget), cost_floor(first_unsearched + 1, interface, frames))
    unary_certificate = certify(ordinary, row["external"], unary_floor)

    xor_floor = (min(cost_floor(5, interface, frames, merge=True), *(stage_floor(stage, budget) for stage in xor))
                 if xor else cost_floor(1, interface, frames, merge=True))
    expanded_witness = best_witness([ordinary, *(stage["winner"] for stage in xor)])
    expanded_certificate = certify(expanded_witness, row["external"], min(unary_floor, xor_floor))
    original_result = row["result"]
    outcome = None
    if original_result == "ordinary-excluded-at-external":
        outcome = {"ordinary-within-external": "overturned", "ordinary-excluded-at-external": "stronger-grammar",
                   "undecided": "undecided"}[expanded_certificate["result"]]
    return {"case": row["case"], "interface": interface, "frames": frames, "observation": row["observation"],
            "history": row["history"], "baseline_external_witness": row["external"],
            "original": {**{key: row[key] for key in BOUNDS}, "witness": row["ordinary"]},
            "single_predecessor": {**unary_certificate, "witness": ordinary},
            "with_xor": {**expanded_certificate, "witness": expanded_witness},
            "xor_first_unsearched_cost_floor": xor_floor, "checkpoints": stages,
            "search": None if record is None else record["query"]["id"], "original_exclusion_outcome": outcome}


def summarize(prefixes):
    return {"passive_main_records": len(prefixes), "with_external_benchmark": sum(
                row["baseline_external_witness"] is not None for row in prefixes),
            "windows": [{"frames": frames, **{stage: dict(Counter(row[stage]["result"] for row in prefixes
                                                                 if row["frames"] == frames))
                                             for stage in ("original", "single_predecessor", "with_xor")}}
                        for frames in (4, 8, 12)],
            "original_exclusions": [
                {"case": row["case"], "frames": row["frames"], "U_E": row["original"]["U_E"],
                 "original_L_O": row["original"]["L_O"], "unary_L_O": row["single_predecessor"]["L_O"],
                 "expanded_L_O": row["with_xor"]["L_O"], "expanded_U_O": row["with_xor"]["U_O"],
                 "outcome": row["original_exclusion_outcome"]}
                for row in prefixes if row["original_exclusion_outcome"] is not None]}
