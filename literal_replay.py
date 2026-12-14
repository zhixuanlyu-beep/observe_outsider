"""Independent port-by-port replay of the archived IC reductions."""

from collections import OrderedDict
from random import Random
from types import SimpleNamespace


def replay(row):
    graph = row["initial"]
    terminal = row["terminal"]
    kinds = dict(zip(graph["ids"], graph["kinds"], strict=True))

    def wires(spec):
        def port(encoded):
            cell, suffix = encoded
            return ("F" if cell == "F" else spec["ids"][cell]), suffix

        return [(port(left), port(right)) for left, right in spec["wires"]]

    paths = wires(graph)
    adj = {a: b for x, y in paths for a, b in ((x, y), (y, x))}
    validate_ports(kinds, graph["boundaries"], adj)
    active = OrderedDict.fromkeys(tuple(pair) for pair in graph["active"])
    if len(active) != len(graph["active"]) or set(active) != {
        (a, b) for (a, p), (b, q) in adj.items() if a in kinds and b in kinds and p == q == 0 and a < b
    }:
        raise ValueError("initial active order does not cover the graph")
    bag = list(active)
    positions = {pair: index for index, pair in enumerate(bag)}
    next_id = graph["next"]
    cycles = graph["cycles"]
    counts = dict.fromkeys(("gg", "dd", "ee", "ge", "de", "gd"), 0)
    schedule = row["case"]["schedule"]
    rng = Random(17)
    peak = len(kinds)
    result = row.get("result") or {}
    first = result.get("first_confirmation_frame")
    boundary = ("F", f"F{first}.8")
    first_step = None
    for step, entry in enumerate(row["trace"], 1):
        if not active:
            raise ValueError(f"trace continues past terminal at step {step}")
        if schedule == "fifo":
            pair = next(iter(active))
        elif schedule == "lifo":
            pair = next(reversed(active))
        elif schedule == "seeded17":
            pair = rng.choice(bag)
        else:
            raise ValueError(f"unknown schedule {schedule}")
        if list(pair) != entry:
            raise ValueError(f"trace violates {schedule} at step {step}")
        del active[pair]
        index = positions.pop(pair)
        tail = bag.pop()
        if index < len(bag):
            bag[index] = tail
            positions[tail] = index

        left, right = pair
        lkind, rkind = kinds.pop(left), kinds.pop(right)
        if lkind + rkind not in counts:
            left, right, lkind, rkind = right, left, rkind, lkind
        rule = lkind + rkind
        counts[rule] += 1
        if rule == "ee":
            del adj[left, 0], adj[right, 0]
            continue

        def allocate(kind):
            nonlocal next_id
            name = f"c{next_id}"
            next_id += 1
            kinds[name] = kind
            return name

        layout = replacement(left, right, rule, allocate)
        old = {(cell, p) for cell, kind in ((left, lkind), (right, rkind))
               if kind != "e" for p in (1, 2)}
        fresh = {port for wire in layout for port in wire} - old
        rhs = {a: b for x, y in layout for a, b in ((x, y), (y, x))}

        # Follow each surviving endpoint across alternating context and RHS wires.
        ends = {adj[port]: port for port in old if adj[port] not in old}
        ends.update({port: rhs[port] for port in fresh})
        pending = set(ends)
        old_seen = set()
        joins = []
        while pending:
            start = pending.pop()
            port = ends[start]
            across_rhs = start not in fresh
            while port in old:
                old_seen.add(port)
                port = rhs[port] if across_rhs else adj[port]
                across_rhs = not across_rhs
            pending.remove(port)
            joins.append((start, port) if start < port else (port, start))
        cyclic = old - old_seen
        while cyclic:
            todo = [cyclic.pop()]
            cycles += 1
            while todo:
                port = todo.pop()
                for neighbor in (adj[port], rhs[port]):
                    if neighbor in cyclic:
                        cyclic.remove(neighbor)
                        todo.append(neighbor)
        del adj[left, 0], adj[right, 0]
        for port in old:
            del adj[port]
        for a, b in sorted(joins):
            adj[a] = b
            adj[b] = a
            if a[1] == b[1] == 0 and a[0] in kinds and b[0] in kinds:
                found = (a[0], b[0])
                active[found] = None
                positions[found] = len(bag)
                bag.append(found)
        peak = max(peak, len(kinds))
        if first is not None and first_step is None:
            cell, port = adj[boundary]
            if port == 0 and kinds.get(cell) == "g" and adj[cell, 1] == (cell, 2):
                first_step = step

    expected_wires = {a: b for x, y in wires(terminal) for a, b in ((x, y), (y, x))}
    if (adj != expected_wires or list(kinds) != terminal["ids"] or list(kinds.values()) != terminal["kinds"]
            or list(map(list, active)) != terminal["active"] or cycles != terminal["cycles"]
            or next_id != terminal["next"] or graph["boundaries"] != terminal["boundaries"]):
        raise ValueError("terminal graph differs from independent replay")
    if first is not None and first_step is None:
        raise ValueError("first confirmation never appeared on its native output port")
    ledger = {"initial_cells": len(graph["ids"]), "peak_live_cells": peak, "final_cells": len(kinds),
              "primitive_interactions": len(row["trace"]), "cyclic_wires": cycles,
              "terminal": not active, "rule_census": counts}
    if ledger != row["resources"]:
        raise ValueError("resource ledger differs from independent replay")
    if bool(active) == (row["status"] == "complete"):
        raise ValueError("completion status differs from independent replay")
    view = SimpleNamespace(adj=adj, kinds=tuple(kinds.values()), index={cell: i for i, cell in enumerate(kinds)})
    return view, {"steps": len(row["trace"]), "peak": peak, "first_confirmation_interaction": first_step}


def validate_ports(kinds, boundaries, adj):
    expected = {(cell, p) for cell, kind in kinds.items() for p in ((0,) if kind == "e" else (0, 1, 2))}
    expected.update(("F", label) for label in boundaries)
    if (expected != set(adj) or any(kind not in ("e", "g", "d") for kind in kinds.values())
            or any(a == b or adj.get(b) != a for a, b in adj.items())):
        raise ValueError("invalid initial port matching")


def replacement(a, b, rule, allocate):
    if rule == "gg":
        return (((a, 1), (b, 2)), ((a, 2), (b, 1)))
    if rule == "dd":
        return (((a, 1), (b, 1)), ((a, 2), (b, 2)))
    if rule in ("ge", "de"):
        return (((a, 1), (allocate("e"), 0)), ((a, 2), (allocate("e"), 0)))
    d1, d2, g1, g2 = (allocate(kind) for kind in "ddgg")
    return (((a, 1), (d1, 0)), ((a, 2), (d2, 0)), ((b, 1), (g1, 0)), ((b, 2), (g2, 0)),
            ((g1, 1), (d1, 1)), ((g2, 1), (d1, 2)), ((g1, 2), (d2, 1)), ((g2, 2), (d2, 2)))
