"""Distinguish effective causes by partitioning independently verified histories."""

from collections import Counter, defaultdict
from itertools import combinations


LABELS = {(0, 0): "neither", (1, 0): "external-only", (0, 1): "environment-only", (1, 1): "both"}


def label(frame):
    return LABELS[frame["external"], frame["environmental"]]


def profile(record):
    case = record["case"]
    return case["group"], record["interference"]


def history(record, frames, interface):
    observed = record["result"]["frames"][:frames]
    visible = tuple((row["condition"], *row["payload"]) for row in observed)
    if interface == "bound-receipts":
        return visible
    return record["case"]["world"]["target"], visible, tuple(record["audit_x"][:frames])


def causes(record, frames):
    return tuple(label(frame) for frame in record["truth"][:frames])


def profile_witness(record, frames):
    return {"case": record["case"]["id"], "interference": record["interference"],
            "world": record["case"]["world"], "history": history(record, frames, "target-input"),
            "causes": causes(record, frames)}


def earliest_difference(left, right, frames, interface):
    return next((n for n in range(1, frames + 1) if history(left, n, interface) != history(right, n, interface)), None)


def pair_witness(left, right, frames):
    return {"frames": frames, "first_receipt_difference": earliest_difference(left, right, frames, "bound-receipts"),
            "first_augmented_difference": earliest_difference(left, right, frames, "target-input"),
            "left": profile_witness(left, frames), "right": profile_witness(right, frames)}


def partition(records, frames, interface):
    buckets = defaultdict(list)
    for record in records:
        if record["case"]["budget"] >= frames:
            buckets[history(record, frames, interface)].append(record)
    return buckets


def ambiguity(buckets, projection):
    ambiguous = [bucket for bucket in buckets.values() if len({projection(record) for record in bucket}) > 1]
    return {"histories": len(ambiguous), "candidates": sum(map(len, ambiguous))}


def case_verdict(record):
    result = record["result"]
    return {"status": result["status"], "port": result["port"],
            "first_confirmation_frame": result["first_confirmation_frame"]}


def verify_augmented_inference(records):
    """Validate retrospective attribution once both public conditions have appeared."""
    for record in records:
        frames = record["result"]["frames"]
        law = {frame["condition"]: int(sum(frame["payload"]) >= 2) for frame in frames[:2]}
        target = record["case"]["world"]["target"]
        for frame, x, truth in zip(frames, record["audit_x"], record["truth"], strict=True):
            ordinary = law[x]
            inferred = frame["payload"][target] ^ ordinary, ordinary ^ law[frame["condition"]]
            if inferred != (truth["external"], truth["environmental"]):
                raise ValueError(f"augmented attribution fails for {record['case']['id']}")


def identify(records):
    representatives = {}
    for record in records:
        case = record["case"]
        key = profile(record)
        previous = representatives.get(key)
        if previous is None or (case["budget"], case["schedule"] == "fifo") > (
                previous["case"]["budget"], previous["case"]["schedule"] == "fifo"):
            representatives[key] = record
    candidates = list(representatives.values())
    verify_augmented_inference(candidates)

    rows, witnesses = {}, {}
    for frames in (1, 2, 4, 8, 12):
        interfaces = {}
        for interface in ("bound-receipts", "target-input"):
            buckets = partition(candidates, frames, interface)
            interfaces[interface] = {
                "histories": len(buckets), "candidates": sum(map(len, buckets.values())),
                "current_cause_ambiguity": ambiguity(buckets, lambda row: label(row["truth"][frames - 1])),
                "cause_history_ambiguity": ambiguity(buckets, lambda row: causes(row, frames)),
                "physical_connection_ambiguity": ambiguity(buckets, lambda row: row["interference"]),
            }
            for bucket in buckets.values():
                for left, right in combinations(bucket, 2):
                    left_causes, right_causes = map(lambda row: set(causes(row, frames)), (left, right))
                    if interface == "bound-receipts" and {frozenset(left_causes - {"neither"}),
                            frozenset(right_causes - {"neither"})} == {frozenset({"external-only"}), frozenset({"environment-only"})}:
                        left_world, right_world = left["case"]["world"], right["case"]["world"]
                        anomaly = left_world["anomaly"]
                        if anomaly == right_world["anomaly"]:
                            witnesses[f"external_vs_environment_{anomaly}"] = pair_witness(left, right, frames)
                        if {left_world["mechanism"], right_world["mechanism"]} == {"external", "rewired"} and all(
                                left_world[field] == right_world[field] for field in ("law", "trigger", "target")):
                            witnesses["external_vs_environment_rewired"] = pair_witness(left, right, frames)
                    if interface == "target-input" and frames == 1 and {
                            label(left["truth"][0]), label(right["truth"][0])} == {"external-only", "environment-only"}:
                        witnesses.setdefault("first_frame_unknown_law", pair_witness(left, right, frames))
                    if interface == "target-input" and frames == 12 and profile(left)[0] == profile(right)[0] and (
                            left["interference"] != right["interference"]):
                        witnesses.setdefault("silent_connection", pair_witness(left, right, frames))
        rows[str(frames)] = interfaces

    coupled = [row for row in records if row["interference"] == "coupled"]
    truth_classes = Counter(label(frame) for record in records for frame in record["truth"])
    cancelled = [(row, index) for row in coupled for index, frame in enumerate(row["truth"], 1)
                 if label(frame) == "both" and len(set(row["result"]["frames"][index - 1]["payload"])) == 1]
    silent = next((row for row in coupled if row["case"]["schedule"] == "fifo" and
                   row["case"]["budget"] == 8 and case_verdict(row)["status"] == "no-anomaly-witness" and
                   any(label(frame) == "both" for frame in row["truth"])), None)
    if silent is not None:
        detached = representatives[silent["case"]["group"], "detached"]
        quiet = next((row for row in candidates if row["case"]["budget"] >= 8 and
                      set(causes(row, 8)) == {"neither"} and
                      history(silent, 8, "bound-receipts") == history(row, 8, "bound-receipts") and
                      silent["case"]["world"]["target"] == row["case"]["world"]["target"]), None)
        witnesses["both_cancel"] = {**profile_witness(silent, 8), "native_verdict": case_verdict(silent),
                                    "without_coupling": pair_witness(detached, silent, 8)}
        if quiet is not None:
            witnesses["both_vs_neither"] = pair_witness(silent, quiet, 8)
    return {"format": "observe-outsider-environment-identifiability-v1", "native_runs": len(records),
            "causal_profiles": len(candidates), "prefixes": rows, "truth_frame_counts": dict(truth_classes),
            "cancelled_both_frames": len(cancelled), "witnesses": witnesses}
