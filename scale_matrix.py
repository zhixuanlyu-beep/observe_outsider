"""Freeze the native IC scale experiment and its world declarations.

The matrix is intentionally flat.  A runner expands every world into its six
observation combinations (three prefixes by two interfaces), while an
independent verifier can replay the same rows without importing the observer
search.  The ordinary and external members of each seed pair use the same
background circuit and clock phase.
"""

from __future__ import annotations

import json
from pathlib import Path
from random import Random
from typing import Any


FORMAT = "observe-outsider-scale-matrix-v1"
SEED = 20261211
BUDGETS = (4, 8, 12)
INTERFACES = ("passive", "x")
SCHEDULES = ("fifo", "lifo", "seeded17")
COMPONENT_COUNTS = (1, 2, 3, 4, 5, 8)
LAWS = ((0, 0), (0, 1), (1, 0), (1, 1))
MATRIX_PATH = Path(__file__).resolve().with_name("scale-experiment-matrix.json")


def _component(source: Any, initial: int) -> dict[str, Any]:
    return {"source": source, "initial": initial}


def _world(law: tuple[int, int], phase: int, sources: tuple[Any, ...],
           initial: tuple[int, ...], ports: tuple[Any, ...],
           external: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "law": list(law),
        "clock_phase": phase,
        "components": [_component(source, bit) for source, bit in zip(sources, initial, strict=True)],
        "ports": list(ports),
        "external": external,
    }


def _ordinary_main(seed: int, count: int) -> dict[str, Any]:
    """Use a frozen seed for wiring, initial state and public clock phase."""
    rng = Random(seed)
    sources = tuple(rng.choice(("k", *(j for j in range(count) if j != i))) for i in range(count))
    initial = tuple(rng.randrange(2) for _ in range(count))
    ports = (rng.choice(("k", *range(count))), count - 1, rng.randrange(count))
    return _world(LAWS[seed % len(LAWS)], rng.randrange(2), sources, initial, ports)


def _external_main(seed: int, background: dict[str, Any]) -> dict[str, Any]:
    """Pair an ordinary background with a local single-port control entity."""
    target = seed % 3
    gate = ("open", "k", "not_k")[seed % 3]
    window = (0, 2, 4, 8)[(seed // 2) % 4]
    return {
        **background,
        "external": {"port": target, "gate": gate, "window": window},
    }


def _case(case_id: str, group: str, world: dict[str, Any], *,
          schedule: str = "fifo", description: str, expectation: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": case_id,
        "group": group,
        "world": world,
        "budget": 12,
        "schedule": schedule,
        "description": description,
        "expected": expectation,
    }


def _stress_cases() -> list[dict[str, Any]]:
    """Four ordinary pressure cases outside the finite candidate syntax."""
    cases = []
    definitions = (
        ("clock-feedback-3", 3, ("xor", "k", 0), (1, 0, 0)),
        ("clock-feedback-4", 4, ("xor", "k", 0), (0, 0, 0, 0)),
        ("period-7-shared", 3, ("xor", 1, 2), (0, 1, 0)),
        ("period-15-shared", 4, ("xor", 2, 3), (0, 0, 1, 0)),
    )
    for name, count, (merge, left, right), initials in definitions:
        sources = ["k"] + [index - 1 for index in range(1, count)]
        sources[0] = {"merge": merge, "left": left, "right": right}
        world = _world(LAWS[1], 0, tuple(sources), initials,
                       ("k", 0, count - 1))
        world["stress"] = {
            "name": name,
            "outside_candidate_syntax": True,
            "merge": {"kind": merge, "left": left, "right": right},
        }
        cases.append(_case(
            f"stress/{name}/fifo", "stress", world,
            description="ordinary feedback pressure case with a two-input merge",
            expectation={
                "candidate_syntax_covered": False,
                "ordinary_explanation_within_grammar": None,
                "boundary": "outside grammar",
            },
        ))
    return cases


def freeze() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    for count in COMPONENT_COUNTS:
        for repetition in range(2):
            seed = SEED + 37 * (count * 2 + repetition) + 11 * count
            background = _ordinary_main(seed, count)
            ordinary_id = f"main/n{count}/seed-{seed}/ordinary"
            external_id = f"main/n{count}/seed-{seed}/external"
            external = _external_main(seed, background)
            ordinary = _case(
                ordinary_id, "main", background,
                schedule=SCHEDULES[seed % len(SCHEDULES)],
                description=f"autonomous ordinary background with {count} components",
                expectation={
                    "pair": external_id,
                    "background": "ordinary",
                    "external": None,
                    "component_count": count,
                },
            )
            controlled = _case(
                external_id, "main", external,
                schedule=SCHEDULES[seed % len(SCHEDULES)],
                description=f"same background with a local control entity and {count} components",
                expectation={
                    "pair": ordinary_id,
                    "background": "ordinary",
                    "external": external["external"],
                    "component_count": count,
                },
            )
            cases.extend((ordinary, controlled))
            pairs.append({
                "id": f"main/n{count}/seed-{seed}",
                "ordinary": ordinary_id,
                "external": external_id,
                "background_equal": background == {**external, "external": None},
                "component_count": count,
            })

    # A swap cycle with identity updates produces 1-k on one ordinary port.
    identity = LAWS[1]
    acceptance_background = _world(
        identity, 0, (1, 0), (1, 0), (0, "k", "k"),
    )
    acceptance_control = _world(
        identity, 0, (), (), ("k", "k", "k"),
        external={"port": 0, "gate": "open", "window": 0},
    )
    acceptance_a = _case(
        "acceptance/equivalent-ordinary/fifo", "acceptance", acceptance_background,
        description="identity feedback witness on the passive prefix",
        expectation={"pair": "acceptance/equivalent-external/fifo",
                      "same_prefix": True},
    )
    acceptance_b = _case(
        "acceptance/equivalent-external/fifo", "acceptance", acceptance_control,
        description="local gate witness with the same passive prefix",
        expectation={"pair": "acceptance/equivalent-ordinary/fifo",
                      "same_prefix": True},
    )
    cases.extend((acceptance_a, acceptance_b))

    # Prefix independence: two worlds share the first four frames and differ
    # afterwards.  A search run at budget four must return the same prefix
    # witness, while a budget-twelve run is allowed to distinguish them.
    prefix_common = _world(identity, 0, (), (), ("k", "k", "k"),
                           external={"port": 0, "gate": "open", "window": 4})
    suffix_changed = {**prefix_common, "external": {"port": 0, "gate": "open", "window": 0}}
    prefix_a = _case("acceptance/prefix-a/fifo", "acceptance", prefix_common,
                     description="common four-frame prefix, suffix A",
                     expectation={"suffix_pair": "acceptance/prefix-b/fifo",
                                  "prefix_length": 4, "same_prefix": True})
    prefix_b = _case("acceptance/prefix-b/fifo", "acceptance", suffix_changed,
                     description="common four-frame prefix, suffix B",
                     expectation={"suffix_pair": "acceptance/prefix-a/fifo",
                                  "prefix_length": 4, "same_prefix": True})
    cases.extend((prefix_a, prefix_b))

    # Boundary controls exercise constant laws, a finite control and
    # a background beyond the exhaustive ordinary search limit.
    cases.extend([
        _case("boundary/constant-zero/fifo", "boundary",
              _world((0, 0), 0, ("k",), (0,), ("k", 0, 0)),
              description="constant-zero law control",
              expectation={"law_class": "constant", "ordinary_candidate": True}),
        _case("boundary/constant-one/fifo", "boundary",
              _world((1, 1), 1, ("k",), (1,), ("k", 0, 0)),
              description="constant-one law control",
              expectation={"law_class": "constant", "ordinary_candidate": True}),
        _case("boundary/finite-control/fifo", "boundary",
              _world(LAWS[1], 0, (0,), (0,), ("k", 0, 0),
                     external={"port": 1, "gate": "open", "window": 2}),
              description="control entity that ends after two frames",
              expectation={"external_active": True, "affected_port": 1}),
        _case("boundary/beyond-enumeration/fifo", "boundary",
              _world(LAWS[1], 0, tuple("k" if i == 0 else i - 1 for i in range(8)),
                     tuple((i // 2) % 2 for i in range(8)), ("k", 7, 3)),
              description="eight-component ordinary world beyond the four-node search",
              expectation={"outside_search_limit": True, "component_count": 8}),
    ])
    cases.extend(_stress_cases())

    return {
        "format": FORMAT,
        "seed": SEED,
        "laws": [list(law) for law in LAWS],
        "clock_phases": [0, 1],
        "component_counts": list(COMPONENT_COUNTS),
        "budgets": list(BUDGETS),
        "interfaces": list(INTERFACES),
        "schedules": list(SCHEDULES),
        "source_domain": {
            "ordinary": ["k", "component state at previous frame"],
            "stress_only": ["merge xor/and/or"],
        },
        "candidate_limits": {"ordinary_components": 4, "external_components": 2},
        "external_syntax": {
            "gate": ["open", "k", "not_k"],
            "window": [0, 2, 4, 8],
            "window_zero": "open for every frame",
            "positive_window": "active for the first window frames",
        },
        "acceptance_pairs": [
            {"id": "equivalent-prefix", "a": acceptance_a["id"], "b": acceptance_b["id"],
             "expectation": "same-prefix"},
            {"id": "prefix-independence", "a": prefix_a["id"], "b": prefix_b["id"],
             "prefix": 4, "expectation": "suffix-independent"},
        ],
        "suffix_pairs": [
            {"id": "different-suffix", "a": prefix_a["id"], "b": prefix_b["id"],
             "common_prefix": 4},
        ],
        "stress_cases": [case["id"] for case in cases if case["group"] == "stress"],
        "pairs": pairs,
        "cases": cases,
    }


def load_frozen(path: Path | None = None) -> dict[str, Any]:
    """Load and verify the frozen JSON against its Python declaration."""
    target = MATRIX_PATH if path is None else Path(path)
    frozen = json.loads(target.read_text(encoding="utf-8"))
    declared = freeze()
    if frozen != declared:
        raise ValueError("Frozen scale experiment matrix differs from its declaration")
    return frozen


def write_frozen(path: Path | None = None) -> Path:
    target = MATRIX_PATH if path is None else Path(path)
    target.write_text(json.dumps(freeze(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


__all__ = [
    "FORMAT", "SEED", "BUDGETS", "INTERFACES", "SCHEDULES",
    "COMPONENT_COUNTS", "LAWS", "freeze", "load_frozen", "write_frozen",
]
