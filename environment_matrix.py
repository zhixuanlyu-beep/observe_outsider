"""Freeze both environmental conditions for every audited expansion case."""

import json
from pathlib import Path

from expanded_matrix import load_frozen as load_expansion
from verify import digest


FROZEN = Path(__file__).resolve().with_name("environment-experiment-matrix.json")
MODES = ("detached", "coupled")


def freeze(expansion):
    return {
        "format": "observe-outsider-environment-matrix-v1",
        "expansion_matrix_sha256": digest(expansion),
        "budgets": expansion["budgets"], "schedules": expansion["schedules"], "seed": expansion["seed"],
        "interference": {
            "initial_clock_phase": 1,
            "ordinary_components": 2,
            "clock_period": 2,
            "coupled_slots": "One public phase, equal to the trigger value in this matrix. Transient cases use frames 1-8.",
        },
        "cases": [{"id": f"{case['id']}/{mode}", "base_case": case["id"], "interference": mode}
                  for case in expansion["cases"] for mode in MODES],
    }


def load_frozen(expansion):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    if frozen != freeze(expansion):
        raise ValueError("environment matrix differs from the frozen expansion and interference declaration")
    return frozen


if __name__ == "__main__":
    print(json.dumps(freeze(load_expansion()), ensure_ascii=False, indent=2))
