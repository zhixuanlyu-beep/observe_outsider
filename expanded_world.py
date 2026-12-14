"""Native IC assembly for the paired world expansion experiment."""

from observer import WIDTH
from world import (
    bit, choose, clock_bits, conjunction, copy_bit, erase, invert, pack, ports,
    take_boundary, unpack, xor,
)


def ordinary_reply(net, condition, law):
    return choose(net, condition, *(bit(net, value) for value in law))


def feedback_seed(net, law, b):
    return [bit(net, b), bit(net, law[b])]


def delay_seed(net, law, b):
    return [bit(net, law[b] if remaining % 2 else b) for remaining in reversed(range(8))]


def audit_output(net, frame, signal):
    zero = ports(net, "e")[0]
    one, left, right = ports(net)
    net.link(left, right)
    net.link(choose(net, signal, zero, one), net.boundary(f"A{frame}"))


def build_expanded_inputs(net, spec, budget, route):
    law, trigger, target = spec["law"], spec["trigger"], spec["target"]
    mechanism, anomaly = spec["mechanism"], spec["anomaly"]
    if not 1 <= budget <= WIDTH:
        raise ValueError("frame budget is outside the observer's input window")
    external = mechanism == "external"
    delayed = not external and anomaly == "transient"
    recurrent = not external and anomaly == "persistent"
    b = 1 - trigger
    aperture = net.boundary("EXT") if external else None
    actions = unpack(net, aperture, budget) if external else [None] * budget
    state = feedback_seed(net, law, b) if recurrent else delay_seed(net, law, b) if delayed else []
    seeds = state.copy()
    frames, signals = [], []

    ticks = clock_bits(net, "alternating", budget)
    for frame, (k, action) in enumerate(zip(ticks, actions, strict=True), 1):
        public, *branches = copy_bit(net, k, 5 if delayed else 4)
        local = branches[:3]
        public_target = local[target]
        previous_state = state.copy()
        provided = public_target
        feedback = None
        if recurrent:
            provided, feedback = copy_bit(net, state[0], 2)
            state = [ordinary_reply(net, state[1], law), ordinary_reply(net, feedback, law)]
        elif delayed:
            provided = state[-1]
            state = [ordinary_reply(net, source, law) for source in [branches[3], *state[:-1]]]
        if mechanism == "topology":
            erase(net, public_target)
            local[target] = provided
        elif delayed:
            erase(net, provided)

        received = local[target]
        local[target], tap = copy_bit(net, received, 2)
        audit_output(net, frame, tap)
        inputs = local.copy()
        if external:
            local[target], condition = copy_bit(net, local[target], 2)
            if trigger == 0:
                condition = invert(net, condition)
        replies = [ordinary_reply(net, x, law) for x in local]
        ordinary = replies.copy()
        if external:
            replies[target] = xor(net, replies[target], conjunction(net, condition, action))

        frames.append((False, public, False, replies))
        signals.append({"clock": public, "public_target": public_target, "received": received,
                        "entity_inputs": local, "reply_inputs": inputs, "ordinary_replies": ordinary,
                        "entity_replies": replies, "audit_tap": tap, "state": previous_state,
                        "next_state": state, "feedback_tap": feedback})

    for endpoint in state:
        erase(net, endpoint)
    bindings = route(net, frames)
    external_cut = None
    if external:
        world_port = take_boundary(net, "EXT")
        mark = net.next
        host_port = pack(net, [bit(net, anomaly == "persistent" or frame <= 8)
                               for frame in range(1, budget + 1)])
        net.link(world_port, host_port)
        external_cut = {"world_port": world_port, "host_port": host_port,
                        "host_cells": [f"c{index}" for index in range(mark, net.next)]}
    return bindings, {"external_cut": external_cut, "frames": signals, "seeds": seeds}
