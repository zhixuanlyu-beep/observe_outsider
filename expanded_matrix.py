"""Freeze the expanded outsider-observer experiment and pair predictions."""

from __future__ import annotations

import json
from pathlib import Path


BUDGETS = (4, 8, 12)
SCHEDULES = ("fifo", "lifo", "seeded17")
SEED = 17
FROZEN = Path(__file__).resolve().with_name("expanded-experiment-matrix.json")

LAWS = ((0, 0), (0, 1), (1, 0), (1, 1))
NONCONSTANT_LAWS = ((0, 1), (1, 0))
TRIGGERS = (0, 1)
TARGETS = (0, 1, 2)


def _case_id(law, trigger, target, anomaly, mechanism, budget, schedule):
    return (
        f"law-{law[0]}{law[1]}-k{trigger}-p{target}-"
        f"{anomaly}-{mechanism}/{budget}/{schedule}"
    )


def _expected(law, trigger, target, anomaly, mechanism, budget):
    if budget == 4:
        return {"status": "insufficient", "port": None, "first_confirmation_frame": None}
    constant_law = law[0] == law[1]
    if anomaly == "persistent":
        if mechanism == "external" or not constant_law:
            return {
                "status": "located",
                "port": target,
                "first_confirmation_frame": 7 + trigger,
            }
        return {"status": "no-anomaly-witness", "port": None, "first_confirmation_frame": None}
    if mechanism == "rewired":
        return {"status": "no-anomaly-witness", "port": None, "first_confirmation_frame": None}
    if budget == 8:
        return {
            "status": "located",
            "port": target,
            "first_confirmation_frame": 7 + trigger,
        }
    return {"status": "no-anomaly-witness", "port": None, "first_confirmation_frame": 7 + trigger}


def _case(law, trigger, target, anomaly, mechanism, budget, schedule):
    return {
        "id": _case_id(law, trigger, target, anomaly, mechanism, budget, schedule),
        "group": f"law-{law[0]}{law[1]}-k{trigger}-p{target}-{anomaly}-{mechanism}",
        "world": {
            "law": list(law),
            "trigger": trigger,
            "target": target,
            "anomaly": anomaly,
            "mechanism": mechanism,
        },
        "budget": budget,
        "schedule": schedule,
        "expected": _expected(law, trigger, target, anomaly, mechanism, budget),
    }


def freeze():
    cases = []
    pairs = []
    profiles = [
        (law, trigger, target, "persistent")
        for law in LAWS
        for trigger in TRIGGERS
        for target in TARGETS
    ]
    profiles.extend(
        (law, trigger, 0, "transient")
        for law in NONCONSTANT_LAWS
        for trigger in TRIGGERS
    )

    for law, trigger, target, anomaly in profiles:
        for budget in BUDGETS:
            for schedule in SCHEDULES:
                mechanisms = ("external", "topology")
                if anomaly == "transient" and budget == 8:
                    mechanisms = ("external", "topology", "rewired")
                registered = {
                    mechanism: _case(
                        law, trigger, target, anomaly, mechanism, budget, schedule
                    )
                    for mechanism in mechanisms
                }
                cases.extend(registered.values())
                external = registered["external"]
                topology = registered["topology"]
                equivalent = law[0] != law[1]
                trigger_frame = 1 + trigger
                first_difference = None if equivalent else trigger_frame
                first_audit_difference = trigger_frame if equivalent else None
                first_confirmation = external["expected"]["first_confirmation_frame"]
                conflict_frames = []
                if anomaly == "transient" and budget == 12 and equivalent:
                    conflict_frames = [9 + trigger]
                pairs.append({
                    "id": (
                        f"law-{law[0]}{law[1]}-k{trigger}-p{target}-"
                        f"{anomaly}/{budget}/{schedule}"
                    ),
                    "external": external["id"],
                    "topology": topology["id"],
                    "rewired": registered.get("rewired", {}).get("id"),
                    "expected": {
                        "equivalent": equivalent,
                        "first_reply_difference": first_difference,
                        "first_audit_difference": first_audit_difference,
                        "first_confirmation_frame": first_confirmation,
                        "conflict_frames": conflict_frames,
                    },
                })

    return {
        "format": "observe-outsider-expanded-matrix-v1",
        "budgets": list(BUDGETS),
        "schedules": list(SCHEDULES),
        "seed": SEED,
        "pairs": pairs,
        "cases": cases,
    }


def load_frozen():
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    declared = freeze()
    if frozen != declared:
        raise ValueError("Frozen expanded experiment matrix differs from its declaration")
    return frozen
