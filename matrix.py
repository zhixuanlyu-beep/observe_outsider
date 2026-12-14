"""Freeze the native experiment and its predictions independently of the runner."""

from itertools import product


LAWS = ((0, 0), (0, 1), (1, 0), (1, 1))
BUDGETS = (4, 8, 12)
SCHEDULES = ("fifo", "lifo", "seeded17")


def freeze():
    cases = []

    def register(name, *, law, trigger, external, endogenous=None, action="on",
                 clock="alternating", interface="linked", clear_before=None, expectations):
        world = {
            "law": list(law), "trigger": trigger, "external": external,
            "endogenous": endogenous, "action": action, "clock": clock,
            "interface": interface, "clear_before": clear_before,
        }
        for budget, (status, port, first) in zip(BUDGETS, expectations, strict=True):
            for schedule in SCHEDULES:
                cases.append({
                    "id": f"{name}/{budget}/{schedule}", "group": name,
                    "world": world, "budget": budget, "schedule": schedule,
                    "expected": {"status": status, "port": port, "first_confirmation_frame": first},
                })

    insufficient = ("insufficient", None, None)
    no_witness = ("no-anomaly-witness", None, None)
    for law, trigger, port, interface in product(LAWS, range(2), range(3), ("linked", "count")):
        confirmation = ("located", port, 7 + trigger) if interface == "linked" else (
            "ambiguous-source", None, 7 + trigger
        )
        register(f"matrix-{law[0]}{law[1]}-k{trigger}-p{port}-{interface}", law=law,
                 trigger=trigger, external=port, interface=interface,
                 expectations=(insufficient, confirmation, confirmation))

    register("no-external", law=(0, 1), trigger=0, external=None, action="off",
             expectations=(insufficient, no_witness, no_witness))
    register("silent-external", law=(0, 1), trigger=0, external=0, action="off",
             expectations=(insufficient, no_witness, no_witness))
    register("late-context", law=(0, 1), trigger=1, external=0, clock="delayed-one",
             expectations=(no_witness, no_witness, ("located", 0, 12)))
    register("dense-direct", law=(0, 1), trigger=0, external=0, clock="zero",
             expectations=(("located", 0, 4),) * 3)
    register("dense-endogenous-copy", law=(0, 1), trigger=0, external=1, endogenous=0,
             action="off", clock="zero", expectations=(("located", 0, 4),) * 3)
    register("dense-anonymous", law=(0, 1), trigger=0, external=0, clock="zero", interface="count",
             expectations=(("ambiguous-source", None, 4),) * 3)
    register("memory-clear", law=(0, 1), trigger=0, external=0, clock="zero", clear_before=4,
             expectations=(insufficient, ("located", 0, 7), ("located", 0, 7)))
    register("prediction-conflict", law=(0, 1), trigger=0, external=0, clock="zero", action="first-two",
             expectations=(insufficient, no_witness, no_witness))

    return {"format": "observe-outsider-matrix-v1", "budgets": list(BUDGETS),
            "schedules": list(SCHEDULES), "seed": 17, "cases": cases}
