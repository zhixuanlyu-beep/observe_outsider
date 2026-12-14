"""Independent graph and readout audit for attached environment interference."""

import json

from expanded_graph_audit import Assembly, expected_wiring
from expanded_verification_model import local_input
from verify import atom, ports as graph_ports, require, verify_readout
from world import bit, choose, clock_bits, copy_bit, erase


MODES = ("detached", "coupled")
FORMAT = "observe-outsider-environment-v1"


def selected(case, mode, frame):
    """The environment is active at the target's scheduled anomaly slots."""
    if mode != "coupled":
        return False
    world = case["world"]
    k = (frame - 1) % 2
    return k == world["trigger"] and (world["anomaly"] == "persistent" or frame <= 8)


def environmental_value(world, frame):
    """The independent alternating environment produces f squared of k's complement."""
    k = (frame - 1) % 2
    signal = 1 - k
    for _ in range(2):
        signal = world["law"][signal]
    return signal


def ground_truth(case, mode, frame):
    require(mode in MODES, "unknown environment interference mode")
    world, law, target = case["world"], case["world"]["law"], case["world"]["target"]
    k = (frame - 1) % 2
    base_x = local_input(world, frame)
    x = environmental_value(world, frame) if selected(case, mode, frame) else base_x
    occurrence = (frame + 1 - world["trigger"]) // 2
    ext = int(world["mechanism"] == "external" and k == world["trigger"]
              and (world["anomaly"] == "persistent" or occurrence <= 4))
    reply = law[x] ^ ext
    return {"k": k, "x": x, "external": ext,
            "environmental": int(law[x] != law[k]), "reply": reply,
            "target": target}


def append_expected_environment(graph, case, mode, frames):
    """Build the perturbation from primitive IC cells and return its provenance."""
    require(mode in MODES, "unknown environment interference mode")
    world, law, target = case["world"], case["world"]["law"], case["world"]["target"]
    first = graph.next
    phase = bit(graph, 1)
    clock = clock_bits(graph, "alternating", case["budget"])
    ledger = {"format": FORMAT, "mode": mode, "first_cell": first, "connections": []}
    for frame, tick in enumerate(clock, 1):
        middle = choose(graph, phase, bit(graph, law[0]), bit(graph, law[1]))
        candidate = choose(graph, middle, bit(graph, law[0]), bit(graph, law[1]))
        phase = tick
        if not selected(case, mode, frame):
            erase(graph, candidate)
            continue
        first_branch, second_branch = copy_bit(graph, candidate, 2)
        original = frames[frame - 1]
        sources = [tuple(original["entity_inputs"][target]), tuple(original["audit_tap"])]
        splices = []
        for new_source, source in zip((first_branch, second_branch), sources, strict=True):
            receiver = tuple(graph.adj[source])
            require(source[1] in (1, 2),
                    f"environment splice is not an entity input or audit fan-out at frame {frame}")
            require(receiver[0] in graph.kinds and receiver[1] in (0, 1, 2),
                    f"environment receiver is not a local IC port at frame {frame}")
            graph.adj[source] = None
            graph.adj[receiver] = None
            graph.link(new_source, receiver)
            erase(graph, source)
            splices.append({"old_source": source, "receiver": receiver,
                            "new_source": new_source})
        ledger["connections"].append({"frame": frame, "candidate": candidate,
                                       "splices": splices})
    erase(graph, phase)
    ledger["last_cell"] = graph.next
    return ledger


def verify_environment_assembly(row, observer, observer_wires):
    initial, case = row["initial"], row["case"]
    mode = row["interference"]
    require(mode in MODES, "unknown environment interference mode")
    graph = Assembly(observer, observer_wires)
    bindings, evidence = expected_wiring(graph, case["world"], case["budget"])
    ledger = append_expected_environment(graph, case, mode, evidence["frames"])
    serialized = json.loads(json.dumps(ledger))
    require(json.loads(json.dumps(row["bindings"])) == json.loads(json.dumps(bindings))
            and json.loads(json.dumps(row["boundary_evidence"])) == json.loads(json.dumps(evidence)),
            "published base binding or signal evidence differs from the wiring specification")
    require(row["environment"] == serialized,
            "published environment provenance differs from the required splices")
    require(initial["ids"] == list(graph.kinds) and initial["kinds"] == list(graph.kinds.values())
            and initial["boundaries"] == sorted(label for _, label in graph.free)
            and initial["next"] == graph.next and initial["cycles"] == observer["cycles"],
            "perturbed initial inventory differs from the fixed observer, plant and environment")
    actual_wires = graph_ports(initial)
    require(len(initial["wires"]) * 2 == len(actual_wires) and actual_wires == graph.adj,
            "perturbed initial wires differ from the required environment splices")
    require(initial["active"] == graph.active, "perturbed initial reduction queue differs from the wired assembly")
    return ledger


def verify_environment_readout(graph, row):
    case = row["case"]
    mode = row["interference"]
    actual_x, equations = [], []
    for frame in range(1, case["budget"] + 1):
        truth = ground_truth(case, mode, frame)
        x = atom(graph, f"A{frame}")
        require(x == truth["x"], f"environment changes the target input unexpectedly at frame {frame}")
        actual_x.append(x)
        equations.append({"frame": frame, **truth})
    require(actual_x == row["audit_x"], "published target input differs from the read-only IC output")

    def frame_model(world, frame):
        truth = ground_truth(case, mode, frame)
        replies = [world["law"][truth["k"]]] * 3
        replies[world["target"]] = truth["reply"]
        return truth["k"], replies, False

    bound_case = {**case, "world": {**case["world"], "interface": "linked"}}
    verify_readout(graph, row["result"], bound_case, frame_model=frame_model)
    return equations
