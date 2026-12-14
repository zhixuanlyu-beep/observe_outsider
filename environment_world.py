"""Append auditable environment interference to an already assembled world."""

from expanded_world import ordinary_reply
from world import bit, clock_bits, copy_bit, erase


FORMAT = "observe-outsider-environment-v1"


def _cut_source(net, source, receiver):
    if net.adj.get(source) != receiver or net.adj.get(receiver) != source:
        raise ValueError("environment splice source and receiver are not paired")
    if source[1] == 0 and receiver[1] == 0 and source[0] in net.nodes and receiver[0] in net.nodes:
        raise ValueError("environment splice would cut an active pair")
    net.adj[source] = None
    net.adj[receiver] = None


def append_environment(net, case, base_evidence, mode):
    """Attach an independent two-entity phase oscillator to target receive wires."""
    if mode not in ("detached", "coupled"):
        raise ValueError("environment mode must be detached or coupled")
    world, budget = case["world"], case["budget"]
    frames = base_evidence.get("frames", [])
    if len(frames) != budget:
        raise ValueError("environment evidence does not cover every frame")
    law, trigger, target = world["law"], world["trigger"], world["target"]
    persistent = world["anomaly"] == "persistent"
    first_cell = net.next
    previous_phase = bit(net, 1)
    clock = clock_bits(net, "alternating", budget)
    connections = []

    for number, (tick, evidence) in enumerate(zip(clock, frames, strict=True), 1):
        candidate = ordinary_reply(net, ordinary_reply(net, previous_phase, law), law)
        active = (number - 1) % 2 == trigger and (persistent or number <= 8)
        if active and mode == "coupled":
            function_input, audit_input = copy_bit(net, candidate, 2)
            splices = []
            for source, new_source in (
                (evidence["entity_inputs"][target], function_input),
                (evidence["audit_tap"], audit_input),
            ):
                old_source = tuple(source)
                receiver = net.adj[old_source]
                _cut_source(net, old_source, receiver)
                net.link(new_source, receiver)
                erase(net, old_source)
                splices.append({"old_source": old_source, "receiver": receiver,
                                "new_source": tuple(new_source)})
            connections.append({"frame": number, "candidate": tuple(candidate), "splices": splices})
        else:
            erase(net, candidate)
        previous_phase = tick
    erase(net, previous_phase)
    return {"format": FORMAT, "mode": mode, "first_cell": first_cell,
            "last_cell": net.next, "connections": connections}
