"""Replay archived primitive IC traces without importing the experimental runtime."""

from concurrent.futures import ProcessPoolExecutor
from functools import partial
import gzip
import hashlib
import json
from pathlib import Path

from literal_replay import replay
from verification_model import verify_aperture, verify_prediction_model


FORMAT_MANIFEST = "observe-outsider-manifest-v1"
FORMAT_ARCHIVE = "observe-outsider-results-v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def archive_paths(directory, manifest):
    parts = manifest["parts"]
    require(isinstance(parts, list) and parts and len(parts) == len(set(parts)) and all(
        isinstance(part, str) and Path(part).name == part and part.endswith(".jsonl.gz") for part in parts
    ), "invalid results archive part names")
    return [directory / part for part in parts]


def archive_rows(directory, manifest):
    for path in archive_paths(directory, manifest):
        yield from read_jsonl_gzip(path)


def ports(spec):
    def endpoint(encoded):
        cell, port = encoded
        return ("F" if cell == "F" else spec["ids"][cell]), port

    return {a: b for first, second in spec["wires"] for x, y in [(endpoint(first), endpoint(second))]
            for a, b in ((x, y), (y, x))}


def verify_assembly(row, observer, observer_wires):
    initial = row["initial"]
    size = len(observer["ids"])
    require(initial["ids"][:size] == observer["ids"] and initial["kinds"][:size] == observer["kinds"],
            "initial observer cells changed")
    wire = ports(initial)
    require(len(row["bindings"]) == 1 and row["bindings"][0]["boundary"] == "OBS_IN",
            "observer must bind only its observation input")
    binding = row["bindings"][0]
    reader, output = tuple(binding["observer_port"]), tuple(binding["world_port"])
    require(observer_wires["F", "OBS_IN"] == reader and wire.get(reader) == output
            and output[0] in initial["ids"][size:], "observer input splice is missing")
    require(set(initial["boundaries"]) == set(observer["boundaries"]) - {"OBS_IN"},
            "initial boundary inventory changed")
    for source, target in observer_wires.items():
        if source != ("F", "OBS_IN") and target != ("F", "OBS_IN"):
            require(wire.get(source) == target, "observer internal or output wire changed")


def expected_frame(world, frame):
    condition = {"alternating": (frame - 1) % 2, "delayed-one": int(frame > 8), "zero": 0}[world["clock"]]
    replies = [world["law"][condition]] * 3
    if condition == world["trigger"]:
        external, clone = world["external"], world["endogenous"]
        if clone is not None:
            replies[clone] ^= 1
        if external is not None and (world["action"] == "on" or (world["action"] == "first-two" and frame <= 2)):
            replies[external] ^= 1
    return condition, replies if world["interface"] == "linked" else sum(replies), frame == world["clear_before"]


def atom(graph, label):
    cell, port = graph.adj["F", label]
    kind = graph.kinds[graph.index[cell]]
    if port == 0 and kind == "e":
        return 0
    if port == 0 and kind == "g" and graph.adj[cell, 1] == (cell, 2):
        return 1
    raise ValueError(f"invalid output Boolean at {label}")


def verify_readout(graph, result, case, frame_model=expected_frame):
    frames = result["frames"]
    require(len(frames) == case["budget"], "frame count differs from the budget")
    for number, frame in enumerate(frames, 1):
        condition, payload, clear = frame_model(case["world"], number)
        require((number, condition, payload, clear) ==
                (frame["frame"], frame["condition"], frame["payload"], frame["clear"]),
                f"visible record differs at frame {number}")
        active, reset, k, mode, a, b, c, conflict, confirmation = [
            atom(graph, f"F{number}.{index}") for index in range(9)
        ]
        require((active, reset, k, mode, a + 2 * b if mode else [a, b, c], conflict, confirmation) ==
                (1, clear, condition, case["world"]["interface"] == "count", payload,
                 frame["conflict"], frame["confirmation"]), f"terminal record differs at frame {number}")
        table = []
        for row in range(2):
            p1, p2, p3, p4, anonymous, x, y, z, ref = [
                atom(graph, f"F{number}.R{row}.{index}") for index in range(9)
            ]
            require(p1 >= p2 >= p3 >= p4, f"nonmonotonic evidence markers at frame {number}")
            table.append({"streak": p1 + p2 + p3 + p4, "verified": bool(p4), "reference": ref if p2 else None,
                          "prediction": (x + 2 * y if anonymous else [x, y, z]) if p2 else None})
        require(frame["table"] == table, f"terminal prediction table differs at frame {number}")
    for number in range(case["budget"] + 1, 13):
        require(atom(graph, f"F{number}.0") == 0, f"unexpected completed frame {number}")

    located, ambiguous, no_anomaly, *sites = [
        atom(graph, f"VERDICT.{tag}") for tag in ("located", "ambiguous", "no_anomaly", "p0", "p1", "p2")
    ]
    require(located + ambiguous + no_anomaly <= 1 and (not located or sum(sites) == 1),
            "contradictory native verdict atoms")
    status = ("located" if located else "ambiguous-source" if ambiguous else
              "no-anomaly-witness" if no_anomaly else "insufficient")
    require((result["status"], result["port"]) == (status, sites.index(1) if located else None),
            "terminal verdict differs")


def verify_row(row, case, observer, observer_wires, observer_digest, limit):
    require(row["case"] == case, "case differs from the frozen matrix")
    require(row["observer_sha256"] == observer_digest, "observer digest differs")
    require(row["status"] in ("complete", "incomplete"), "unknown execution status")
    if limit is not None:
        require(len(row["trace"]) <= limit, "trace exceeds the diagnostic interaction limit")
    if row["initial"] is None or row["terminal"] is None:
        raise ValueError(f"case has no replayable graph ({row['error']})")
    verify_assembly(row, observer, observer_wires)
    verify_aperture(row)
    graph, stats = replay(row)
    if row["status"] == "incomplete":
        raise ValueError(f"case is incomplete ({row['error']})")
    result = row["result"]
    verify_readout(graph, result, case)
    verify_prediction_model(result)
    require({name: result[name] for name in case["expected"]} == case["expected"],
            "result differs from the frozen expectations")
    return {"case": case["id"], "status": result["status"], "steps": stats["steps"],
            "peak_live_cells": stats["peak"], "first_confirmation_frame": result["first_confirmation_frame"],
            "first_confirmation_interaction": stats["first_confirmation_interaction"]}


def verify_part(path, cases, observer, observer_digest, limit):
    observer_wires = ports(observer)
    seen, rows, failures, evidence = [], [], [], {}
    for row in read_jsonl_gzip(path):
        case_id = row.get("case", {}).get("id")
        seen.append(case_id)
        try:
            rows.append(verify_row(row, cases[case_id], observer, observer_wires, observer_digest, limit))
            evidence[case_id] = row["result"]
        except (ValueError, KeyError, TypeError, IndexError, AssertionError) as error:
            failures.append({"case": case_id, "reason": str(error)})
    return seen, rows, failures, evidence


def compare_worlds(matrix, evidence):
    cases = {case["id"]: case for case in matrix["cases"]}
    for case in matrix["cases"]:
        prefix = f"{case['group']}/{case['budget']}"
        require(evidence[case["id"]] == evidence[f"{prefix}/fifo"],
                f"schedule changes logical evidence in {prefix}")
    for budget in matrix["budgets"]:
        for policy in matrix["schedules"]:
            suffix = f"/{budget}/{policy}"
            direct, clone = (f"{group}{suffix}" for group in ("dense-direct", "dense-endogenous-copy"))
            w_direct, w_clone = cases[direct]["world"], cases[clone]["world"]
            require(w_direct["external"] is not None and w_clone["external"] is not None
                    and w_direct["external"] != w_clone["external"] and evidence[direct] == evidence[clone],
                    f"endogenous copy does not give the same evidence from a different aperture{suffix}")
            require(evidence[f"no-external{suffix}"] == evidence[f"silent-external{suffix}"],
                    f"silent aperture changes local evidence{suffix}")
            anonymous = evidence[f"dense-anonymous{suffix}"]
            require(anonymous["status"] == "ambiguous-source" and evidence[direct]["status"] == "located"
                    and anonymous["first_confirmation_frame"] == evidence[direct]["first_confirmation_frame"],
                    f"anonymization control differs{suffix}")


def verify_archive(directory, jobs=1):
    manifest = read_json(directory / "manifest.json")
    require(manifest["format"] == FORMAT_MANIFEST and manifest["archive_format"] == FORMAT_ARCHIVE,
            "unknown archive format")
    matrix = read_json(Path(__file__).resolve().with_name("experiment-matrix.json"))
    observer = manifest["observer"]
    observer_digest = digest(observer)
    require(observer_digest == manifest["observer_sha256"], "observer digest differs")
    require(digest(matrix) == manifest["matrix_sha256"] and manifest["schedules"] == matrix["schedules"]
            and manifest["budgets"] == matrix["budgets"], "frozen matrix or schedules differ")
    cases = {case["id"]: case for case in matrix["cases"]}
    paths = archive_paths(directory, manifest)
    check_part = partial(verify_part, cases=cases, observer=observer,
                         observer_digest=observer_digest, limit=manifest["interaction_limit"])
    if jobs > 1 and len(paths) > 1:
        with ProcessPoolExecutor(max_workers=min(jobs, len(paths))) as executor:
            checked = list(executor.map(check_part, paths))
    else:
        checked = list(map(check_part, paths))

    seen, rows, failures, evidence = [], [], [], {}
    for case_ids, verified, errors, local in checked:
        seen.extend(case_ids)
        rows.extend(verified)
        failures.extend(errors)
        evidence.update(local)
    if seen != list(cases):
        failures.append({"reason": "archive case inventory or order differs from the frozen matrix"})
    if not failures:
        try:
            compare_worlds(matrix, evidence)
        except ValueError as error:
            failures.append({"reason": str(error)})
    return {"format": "observe-outsider-verification-v1", "status": "incomplete" if failures else "passed",
            "cases": len(rows), "primitive_interactions": sum(row["steps"] for row in rows),
            "peak_live_cells": max((row["peak_live_cells"] for row in rows), default=0),
            "failures": failures, "rows": rows}
