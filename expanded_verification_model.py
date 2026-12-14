"""Closed-form signal and observation checks for the fixed expanded matrix."""

from verify import atom, require, verify_readout


def local_input(world, frame):
    k = (frame - 1) % 2
    if world["mechanism"] in ("external", "rewired"):
        return k

    law = world["law"]
    b = 1 - world["trigger"]
    if world["anomaly"] == "persistent":
        return b if frame == 1 or law[0] != law[1] else law[0]

    if frame <= 8:
        signal = law[b] if (frame - 1) % 2 else b
        applications = frame - 1
    else:
        signal, applications = (frame - 9) % 2, 8
    for _ in range(applications):
        signal = law[signal]
    return signal


def expected_frame(world, frame):
    k = (frame - 1) % 2
    law, trigger, target = world["law"], world["trigger"], world["target"]
    replies = [law[k]] * 3
    replies[target] = law[local_input(world, frame)]
    if world["mechanism"] == "external" and k == trigger:
        occurrence = (frame + 1 - trigger) // 2
        if world["anomaly"] == "persistent" or occurrence <= 4:
            replies[target] ^= 1
    return k, replies, False


def verify_expanded_readout(graph, row):
    case, observer_result = row["case"], row["result"]
    audit = []
    for frame in range(1, case["budget"] + 1):
        actual = atom(graph, f"A{frame}")
        require(actual == local_input(case["world"], frame),
                f"target entity received an unexpected local input at frame {frame}")
        audit.append(actual)
    require(audit == row["audit_x"], "published target input differs from the read-only IC output")
    bound_case = {**case, "world": {**case["world"], "interface": "linked"}}
    verify_readout(graph, observer_result, bound_case, frame_model=expected_frame)
