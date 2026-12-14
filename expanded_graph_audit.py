"""Check the complete initial graph against the frozen wiring specification."""

import json

from verify import ports as graph_ports, require
from world import (
    bit, choose, clock_bits, conjunction, copy_bit, erase, invert, pack, ports,
    take_boundary, unpack, xor,
)


class Assembly:
    """Expected graph inventory. It has no reduction or scheduling methods."""

    def __init__(self, observer, observer_wires):
        self.kinds = dict(zip(observer["ids"], observer["kinds"], strict=True))
        self.adj = observer_wires.copy()
        self.free = {("F", label) for label in observer["boundaries"]}
        self.active = [list(pair) for pair in observer["active"]]
        self.next = observer["next"]

    def cell(self, kind):
        name = f"c{self.next}"
        self.next += 1
        self.kinds[name] = kind
        self.adj.update({(name, pin): None for pin in range(1 if kind == "e" else 3)})
        return name

    def boundary(self, label):
        endpoint = "F", label
        require(endpoint not in self.adj, "duplicate boundary in the wiring specification")
        self.adj[endpoint] = None
        self.free.add(endpoint)
        return endpoint

    def link(self, first, second):
        require(first != second and self.adj[first] is None and self.adj[second] is None,
                "wiring specification reuses a physical port")
        self.adj[first] = second
        self.adj[second] = first
        if first[1] == second[1] == 0 and first[0] in self.kinds and second[0] in self.kinds:
            self.active.append(sorted((first[0], second[0])))


def expected_wiring(graph, world, budget):
    law, target, trigger = world["law"], world["target"], world["trigger"]
    mode, anomaly = world["mechanism"], world["anomaly"]
    external = mode == "external"
    stages = 0 if external else 2 if anomaly == "persistent" else 8
    b = 1 - trigger

    def reply(source):
        return choose(graph, source, bit(graph, law[0]), bit(graph, law[1]))

    if external:
        action = unpack(graph, graph.boundary("EXT"), budget)
    seed_values = {0: [], 2: [b, law[b]], 8: [law[b], b] * 4}[stages]
    seeds = [bit(graph, value) for value in seed_values]
    state = seeds
    routed, frame_wiring = [], []

    for index, tick in enumerate(clock_bits(graph, "alternating", budget)):
        clock, x0, x1, x2, *delay_input = copy_bit(graph, tick, 5 if stages == 8 else 4)
        local = [x0, x1, x2]
        public_target = local[target]
        feedback = None
        if stages == 2:
            supplied, feedback = copy_bit(graph, state[0], 2)
            inputs = (state[1], feedback)
        elif stages == 8:
            supplied = state[-1]
            inputs = (*delay_input, *state[:-1])
        else:
            supplied, inputs = public_target, ()
        successor = [reply(source) for source in inputs]

        if mode == "topology":
            erase(graph, public_target)
            local[target] = supplied
        if mode == "rewired":
            erase(graph, supplied)
        received = local[target]
        local[target], tap = copy_bit(graph, received, 2)
        zero = ports(graph, "e")[0]
        one, left, right = ports(graph)
        graph.link(left, right)
        graph.link(choose(graph, tap, zero, one), graph.boundary(f"A{index + 1}"))

        wire_to_entities = list(local)
        if external:
            local[target], enable = copy_bit(graph, wire_to_entities[target], 2)
            if trigger == 0:
                enable = invert(graph, enable)
        normal = [reply(source) for source in local]
        replies = normal.copy()
        if external:
            replies[target] = xor(graph, normal[target], conjunction(graph, enable, action[index]))

        frame_wiring.append({"clock": clock, "public_target": public_target, "received": received,
                             "entity_inputs": local, "reply_inputs": wire_to_entities, "ordinary_replies": normal,
                             "entity_replies": replies, "audit_tap": tap, "state": state,
                             "next_state": successor, "feedback_tap": feedback})
        routed.append((clock, replies))
        state = successor

    for source in state:
        erase(graph, source)

    packets = []
    for clock, (r0, r1, r2) in routed:
        packets.append(pack(graph, [bit(graph, 1), bit(graph, 0), clock, bit(graph, 0), r0, r1, r2]))
    for _ in range(12 - budget):
        packets.append(pack(graph, [bit(graph, 0) for _ in range(7)]))
    observation = pack(graph, packets)
    reader = take_boundary(graph, "OBS_IN")
    graph.link(reader, observation)
    bindings = [{"boundary": "OBS_IN", "observer_port": reader, "world_port": observation}]

    cut = None
    if external:
        aperture = take_boundary(graph, "EXT")
        start = graph.next
        enabled = [True] * (budget if anomaly == "persistent" else min(8, budget))
        enabled.extend([False] * (budget - len(enabled)))
        driver = pack(graph, [bit(graph, value) for value in enabled])
        graph.link(aperture, driver)
        cut = {"world_port": aperture, "host_port": driver,
               "host_cells": [f"c{index}" for index in range(start, graph.next)]}
    return bindings, {"external_cut": cut, "frames": frame_wiring, "seeds": seeds}


def verify_expanded_assembly(row, observer, observer_wires):
    initial, case = row["initial"], row["case"]
    graph = Assembly(observer, observer_wires)
    bindings, signals = expected_wiring(graph, case["world"], case["budget"])
    require(row["bindings"] == json.loads(json.dumps(bindings)) and
            row["boundary_evidence"] == json.loads(json.dumps(signals)),
            "published binding or signal evidence differs from the wiring specification")
    require(initial["ids"] == list(graph.kinds) and initial["kinds"] == list(graph.kinds.values())
            and initial["boundaries"] == sorted(label for _, label in graph.free)
            and initial["next"] == graph.next and initial["cycles"] == observer["cycles"],
            "initial inventory differs from the fixed observer and plant")
    actual_wires = graph_ports(initial)
    require(len(initial["wires"]) * 2 == len(actual_wires) and actual_wires == graph.adj,
            "initial wires differ from the required entity inputs, replies or read-only audit taps")
    require(initial["active"] == graph.active, "initial reduction queue differs from the wired assembly")
