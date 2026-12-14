"""A fixed twelve-frame IC observer built from affine selectors and delta fans."""

from dataclasses import dataclass

from ic_kernel import Net
from world import bit, choose, erase, pack, ports, take_boundary, unpack


WIDTH = 12


class Signal:
    def __init__(self, circuit, port):
        self.circuit = circuit
        self.port = port
        self.uses = []

    def take(self):
        circuit = self.circuit
        placeholder = ("H", circuit.holes)
        circuit.holes += 1
        circuit.net.adj[placeholder] = None
        self.uses.append(placeholder)
        return placeholder

    def connect(self):
        net = self.circuit.net
        source = self.port
        if not self.uses:
            erase(net, source)
            return
        for index, placeholder in enumerate(self.uses, 1):
            if index < len(self.uses):
                root, branch, remainder = ports(net, "d")
                net.link(root, source)
            else:
                branch = source
            use = net.adj.pop(placeholder)
            net.adj[use] = None
            net.link(branch, use)
            if index < len(self.uses):
                source = remainder


class Circuit:
    def __init__(self, net):
        self.net = net
        self.signals = []
        self.holes = 0

    def signal(self, port):
        value = Signal(self, port)
        self.signals.append(value)
        return value

    def constant(self, value):
        return self.signal(bit(self.net, value))

    def select(self, condition, zero, one):
        return self.signal(choose(self.net, condition.take(), zero.take(), one.take()))

    def both(self, left, right):
        return self.select(left, self.constant(0), right)

    def either(self, left, right):
        return self.select(left, right, self.constant(1))

    def negate(self, value):
        return self.select(value, self.constant(1), self.constant(0))

    def xor(self, left, right):
        return self.select(left, right, self.negate(right))

    def all(self, values):
        first, *rest = values
        for value in rest:
            first = self.both(first, value)
        return first

    def any(self, values):
        first, *rest = values
        for value in rest:
            first = self.either(first, value)
        return first

    def majority(self, values):
        first, second, third = values
        return self.select(first, self.both(second, third), self.either(second, third))

    def output(self, name, value):
        zero = ports(self.net, "e")[0]
        one, left, right = ports(self.net)
        self.net.link(left, right)
        atom = choose(self.net, value.take(), zero, one)
        self.net.link(atom, self.net.boundary(name))

    def finish(self):
        for signal in self.signals:
            signal.connect()


@dataclass(frozen=True)
class Evidence:
    phase: tuple
    value: tuple

    def update(self, circuit, incoming, selected, clear):
        equal = circuit.all([circuit.negate(circuit.xor(old, new))
                             for old, new in zip(self.value, incoming, strict=True)])
        carry = circuit.both(equal, circuit.negate(clear))
        conflict = circuit.all((selected, self.phase[0], circuit.negate(clear), circuit.negate(equal)))
        phase = (circuit.constant(1), *(circuit.both(carry, prior) for prior in self.phase[:3]))
        phase = tuple(circuit.select(selected, circuit.both(circuit.negate(clear), old), new)
                      for old, new in zip(self.phase, phase, strict=True))
        value = tuple(circuit.select(selected, old, new)
                      for old, new in zip(self.value, incoming, strict=True))
        return Evidence(phase, value), conflict

    def inspect(self, circuit):
        anonymous, first, second, third = self.value
        replies = (first, second, third)
        referent = circuit.select(anonymous, circuit.majority(replies), second)
        deviations = tuple(circuit.xor(reply, referent) for reply in replies)
        differs = circuit.select(anonymous, circuit.any(deviations), circuit.xor(first, second))
        return anonymous, referent, deviations, differs

    def retain(self, circuit, prefix, referent):
        for index, signal in enumerate((*self.phase, *self.value, referent)):
            circuit.output(f"{prefix}.{index}", signal)


def build_observer():
    net = Net()
    circuit = Circuit(net)
    stream = unpack(net, net.boundary("OBS_IN"), WIDTH)
    rows = [Evidence(tuple(circuit.constant(0) for _ in range(4)),
                     tuple(circuit.constant(0) for _ in range(4))) for _ in range(2)]
    for frame, packet in enumerate(stream, 1):
        values = tuple(circuit.signal(port) for port in unpack(net, packet, 7))
        active, clear, condition, *payload = values
        clear = circuit.both(active, clear)
        selected = [circuit.both(active, circuit.negate(condition)), circuit.both(active, condition)]
        changes = [row.update(circuit, payload, take, clear) for row, take in zip(rows, selected, strict=True)]
        rows = [row for row, _ in changes]
        conflict = circuit.any([conflict for _, conflict in changes])
        confirmation = []
        for index, (row, take) in enumerate(zip(rows, selected, strict=True)):
            _, referent, _, differs = row.inspect(circuit)
            row.retain(circuit, f"F{frame}.R{index}", referent)
            confirmation.append(circuit.all((row.phase[3], take, differs)))
        for index, signal in enumerate((*values, conflict, circuit.any(confirmation))):
            circuit.output(f"F{frame}.{index}", signal)
    finish(circuit, rows)
    circuit.finish()
    net.check()
    return net


def finish(circuit, rows):
    candidates = []
    unknown_sources = []
    pending = []
    for row in rows:
        anonymous, _, deviations, differs = row.inspect(circuit)
        aligned = circuit.both(row.phase[3], circuit.negate(anonymous))
        candidates.append(tuple(circuit.both(aligned, dev) for dev in deviations))
        unknown_sources.append(circuit.all((row.phase[3], anonymous, differs)))
        pending.append(circuit.all((row.phase[0], circuit.negate(row.phase[3]), differs)))
    sites = tuple(circuit.either(a, b) for a, b in zip(*candidates, strict=True))
    ambiguous = circuit.either(circuit.any(unknown_sources), circuit.majority(sites))
    located = circuit.both(circuit.any(sites), circuit.negate(ambiguous))
    witnessed = circuit.any([row.phase[3] for row in rows])
    no_anomaly = circuit.all((witnessed, circuit.negate(circuit.any(pending)),
                              circuit.negate(ambiguous), circuit.negate(located)))
    for name, signal in zip(("located", "ambiguous", "no_anomaly", "p0", "p1", "p2"),
                            (located, ambiguous, no_anomaly, *sites), strict=True):
        circuit.output(f"VERDICT.{name}", signal)


def connect_inputs(net, frames):
    packets = [pack(net, [bit(net, 1), bit(net, clear), condition, bit(net, anonymous), *replies])
               for clear, condition, anonymous, replies in frames]
    packets.extend(pack(net, [bit(net, 0) for _ in range(7)]) for _ in range(WIDTH - len(packets)))
    root = pack(net, packets)
    reader = take_boundary(net, "OBS_IN")
    net.link(reader, root)
    return [{"boundary": "OBS_IN", "observer_port": reader, "world_port": root}]


def atom(net, label):
    cell, port = net.adj["F", label]
    if port == 0 and net.nodes[cell] == "e":
        return 0
    if port == 0 and net.nodes[cell] == "g" and net.adj[cell, 1] == (cell, 2):
        return 1
    raise ValueError(f"missing native result atom at {label}")


def read_observer(net):
    frames = []
    for frame in range(1, WIDTH + 1):
        active, clear, condition, mode, a, b, c, conflict, confirmed = [
            atom(net, f"F{frame}.{index}") for index in range(9)
        ]
        if not active:
            continue
        table = []
        for row in range(2):
            p1, p2, p3, p4, anonymous, x, y, z, ref = [
                atom(net, f"F{frame}.R{row}.{index}") for index in range(9)
            ]
            table.append({"streak": p1 + p2 + p3 + p4,
                          "prediction": (x + 2 * y if anonymous else [x, y, z]) if p2 else None,
                          "reference": ref if p2 else None, "verified": bool(p4)})
        frames.append({"frame": frame, "clear": bool(clear), "condition": condition,
                       "payload": a + 2 * b if mode else [a, b, c], "conflict": bool(conflict),
                       "confirmation": bool(confirmed), "table": table})
    located, ambiguous, no_anomaly, *sites = [
        atom(net, f"VERDICT.{name}") for name in ("located", "ambiguous", "no_anomaly", "p0", "p1", "p2")
    ]
    if located + ambiguous + no_anomaly > 1 or (located and sum(sites) != 1):
        raise ValueError("inconsistent native verdict atoms")
    status = ("located" if located else "ambiguous-source" if ambiguous else
              "no-anomaly-witness" if no_anomaly else "insufficient")
    return {"status": status, "port": sites.index(1) if located else None, "frames": frames,
            "first_confirmation_frame": next((row["frame"] for row in frames if row["confirmation"]), None)}
