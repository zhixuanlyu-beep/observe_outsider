"""Literal three-symbol Interaction Combinators with an audited scheduler."""

from collections import Counter, OrderedDict
import hashlib
import json
import random


ARITY = {"g": 2, "d": 2, "e": 0}
# A and B refer to the two removed cells. Integers refer to newly allocated cells.
RULES = {
    "gg": ("", (("A1", "B2"), ("A2", "B1"))),
    "dd": ("", (("A1", "B1"), ("A2", "B2"))),
    "ee": ("", ()),
    "ge": ("ee", (("A1", (0, 0)), ("A2", (1, 0)))),
    "de": ("ee", (("A1", (0, 0)), ("A2", (1, 0)))),
    "gd": ("ddgg", (("A1", (0, 0)), ("A2", (1, 0)),
                    ("B1", (2, 0)), ("B2", (3, 0)),
                    ((0, 1), (2, 1)), ((0, 2), (3, 1)),
                    ((1, 1), (2, 2)), ((1, 2), (3, 2)))),
}


class Net:
    def __init__(self):
        self.nodes = {}
        self.free = set()
        self.adj = {}
        self.next = 0
        self.cycles = 0
        self._active = OrderedDict()
        self._bag = []
        self._index = {}

    def cell(self, kind):
        arity = ARITY[kind]
        name = f"c{self.next}"
        self.next += 1
        self.nodes[name] = kind
        self.adj.update({(name, port): None for port in range(arity + 1)})
        return name

    def fork(self):
        graph = Net()
        graph.nodes = self.nodes.copy()
        graph.free = self.free.copy()
        graph.adj = self.adj.copy()
        graph.next = self.next
        graph.cycles = self.cycles
        graph._active = self._active.copy()
        graph._bag = self._bag.copy()
        graph._index = self._index.copy()
        return graph

    def boundary(self, label):
        endpoint = ("F", label)
        if endpoint in self.adj:
            raise ValueError(f"duplicate boundary {label!r}")
        self.free.add(endpoint)
        self.adj[endpoint] = None
        return endpoint

    def link(self, left, right):
        if left == right or self.adj[left] is not None or self.adj[right] is not None:
            raise ValueError(f"cannot wire {left!r} to {right!r}")
        self.adj[left] = right
        self.adj[right] = left
        if left[1] == right[1] == 0 and left[0] in self.nodes and right[0] in self.nodes:
            pair = tuple(sorted((left[0], right[0])))
            self._active[pair] = None
            self._index[pair] = len(self._bag)
            self._bag.append(pair)

    def _remove_active(self, pair):
        del self._active[pair]
        index = self._index.pop(pair)
        last = self._bag.pop()
        if index < len(self._bag):
            self._bag[index] = last
            self._index[last] = index

    def check(self):
        expected = {(cell, port) for cell, kind in self.nodes.items()
                    for port in range(ARITY[kind] + 1)} | self.free
        if expected != self.adj.keys():
            raise ValueError("port inventory differs from IC arities")
        found = set()
        for source, target in self.adj.items():
            if target is None or source == target or self.adj.get(target) != source:
                raise ValueError(f"invalid wire at {source!r}")
            if source[1] == target[1] == 0 and source[0] in self.nodes and target[0] in self.nodes:
                found.add(tuple(sorted((source[0], target[0]))))
        if found != self._active.keys() or self._index != {pair: i for i, pair in enumerate(self._bag)}:
            raise ValueError("active-pair index differs from the graph")

    def active(self):
        return list(self._active)

    def next_active(self):
        return next(iter(self._active), None)

    def reduce(self, left, right):
        pair = (left, right) if left < right else (right, left)
        self._remove_active(pair)
        rule = self.nodes[left] + self.nodes[right]
        if rule not in RULES:
            left, right, rule = right, left, rule[::-1]
        kinds, rhs = RULES[rule]
        if rule == "ee":
            del self.adj[left, 0], self.adj[right, 0], self.nodes[left], self.nodes[right]
            return rule
        interface = {f"{side}{port}": (cell, port) for side, cell in (("A", left), ("B", right))
                     for port in range(1, ARITY[self.nodes[cell]] + 1)}
        context = {label: self.adj[port] for label, port in interface.items()}
        if all(peer[0] != left and peer[0] != right for peer in context.values()):
            for cell, port in interface.values():
                self.adj[self.adj.pop((cell, port))] = None
            del self.adj[left, 0], self.adj[right, 0], self.nodes[left], self.nodes[right]
            fresh = [self.cell(kind) for kind in kinds]
            connections = []
            for a, b in rhs:
                a = context[a] if isinstance(a, str) else (fresh[a[0]], a[1])
                b = context[b] if isinstance(b, str) else (fresh[b[0]], b[1])
                connections.append((a, b) if a < b else (b, a))
            for a, b in sorted(connections):
                self.link(a, b)
            return rule
        labels = {port: label for label, port in interface.items()}
        splice = {label: [labels.get(peer, peer)] for label, peer in context.items()}
        for cell in (left, right):
            for port in range(ARITY[self.nodes[cell]] + 1):
                peer = self.adj.pop((cell, port))
                if peer[0] not in (left, right):
                    self.adj[peer] = None
            del self.nodes[cell]

        fresh = [self.cell(kind) for kind in kinds]
        connections = []
        for a, b in rhs:
            if isinstance(a, tuple):
                a = (fresh[a[0]], a[1])
            if isinstance(b, tuple):
                b = (fresh[b[0]], b[1])
            if isinstance(a, str):
                splice[a].append(b)
            if isinstance(b, str):
                splice[b].append(a)
            if isinstance(a, tuple) and isinstance(b, tuple):
                connections.append(tuple(sorted((a, b))))

        remaining = set(splice)
        for start in splice:
            if start not in remaining:
                continue
            todo = [start]
            endpoints = []
            while todo:
                point = todo.pop()
                if isinstance(point, tuple):
                    endpoints.append(point)
                elif point in remaining:
                    remaining.remove(point)
                    todo.extend(splice[point])
            if endpoints:
                first, second = endpoints
                connections.append(tuple(sorted((first, second))))
            else:
                self.cycles += 1
        for a, b in sorted(connections):
            self.link(a, b)
        return rule


def graph_spec(net):
    net.check()
    names = list(net.nodes)
    index = {name: i for i, name in enumerate(names)}

    def encode(endpoint):
        owner, port = endpoint
        return ["F" if owner == "F" else index[owner], port]

    return {"kinds": list(net.nodes.values()), "ids": names,
            "boundaries": sorted(label for _, label in net.free),
            "wires": [[encode(a), encode(b)] for a, b in net.adj.items() if a < b],
            "cycles": net.cycles, "active": net.active(), "next": net.next}


def graph_digest(net):
    data = json.dumps(graph_spec(net), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def reduce_net(net, schedule="fifo", seed=17, limit=None):
    if schedule not in ("fifo", "lifo", "seeded17"):
        raise ValueError(f"unknown reduction schedule {schedule!r}")
    if schedule == "seeded17" and seed != 17:
        raise ValueError("the seeded schedule is frozen at seed 17")
    rng = random.Random(seed)
    trace = []
    rules = Counter(dict.fromkeys(RULES, 0))
    initial = peak = len(net.nodes)
    while net._active and (limit is None or len(trace) < limit):
        if schedule == "fifo":
            pair = next(iter(net._active))
        elif schedule == "lifo":
            pair = next(reversed(net._active))
        else:
            pair = net._bag[rng.randrange(len(net._bag))]
        trace.append(list(pair))
        rules[net.reduce(*pair)] += 1
        peak = max(peak, len(net.nodes))
    net.check()
    return {"initial_cells": initial, "primitive_interactions": len(trace),
            "peak_live_cells": peak, "final_cells": len(net.nodes),
            "cyclic_wires": net.cycles, "terminal": not net._active,
            "rule_census": dict(rules), "trace": trace}
