"""Physical world construction. These circuits use only gamma and epsilon.

An affine Boolean is a two-argument selector. A gamma lambda has its binder
on aux 1 and its body on aux 2. A gamma application has its result on aux 1
and its argument on aux 2. Crossed gamma annihilation implements application.
"""


def ports(net, kind="g"):
    cell = net.cell(kind)
    return tuple((cell, number) for number in range(1 if kind == "e" else 3))


def erase(net, endpoint):
    net.link(endpoint, ports(net, "e")[0])


def bit(net, value):
    outer, first, nested = ports(net)
    inner, second, body = ports(net)
    net.link(nested, inner)
    keep, discard = (second, first) if value else (first, second)
    net.link(body, keep)
    erase(net, discard)
    return outer


def apply(net, function, argument):
    root, result, operand = ports(net)
    net.link(root, function)
    net.link(operand, argument)
    return result


def choose(net, condition, if_zero, if_one):
    return apply(net, apply(net, condition, if_zero), if_one)


def pair(net, first, second):
    root, left, right = ports(net)
    net.link(left, first)
    net.link(right, second)
    return root


def split(net, source):
    root, right, left = ports(net)
    net.link(root, source)
    return left, right


def pack(net, values):
    result = ports(net, "e")[0]
    for value in reversed(values):
        result = pair(net, value, result)
    return result


def unpack(net, source, width):
    values = []
    for _ in range(width):
        head, source = split(net, source)
        values.append(head)
    erase(net, source)
    return values


def copy_bit(net, source, width):
    copies = [pack(net, [bit(net, value) for _ in range(width)]) for value in (0, 1)]
    return unpack(net, choose(net, source, *copies), width)


def invert(net, source):
    return choose(net, source, bit(net, 1), bit(net, 0))


def xor(net, left, right):
    identity, arg, body = ports(net)
    net.link(arg, body)
    negate, arg, body = ports(net)
    net.link(body, invert(net, arg))
    return apply(net, choose(net, left, identity, negate), right)


def conjunction(net, left, right):
    return choose(net, left, bit(net, 0), right)


def count_replies(net, replies):
    a, b, c = (copy_bit(net, reply, 2) for reply in replies)
    partial = xor(net, a[0], b[0])
    low_term, carry_term = copy_bit(net, partial, 2)
    low = xor(net, low_term, c[0])
    pair_carry = conjunction(net, a[1], b[1])
    extra_carry = conjunction(net, carry_term, c[1])
    high = choose(net, pair_carry, extra_carry, bit(net, 1))
    return low, high


def clock_bits(net, profile, budget):
    """Unroll physical ticks; adjacent alternating ticks share a toggle wire."""
    state = bit(net, 0)
    for frame in range(1, budget + 1):
        emitted, next_tick = copy_bit(net, state, 2)
        yield emitted
        toggle = profile == "alternating" or (profile == "delayed-one" and frame == 8)
        state = invert(net, next_tick) if toggle else next_tick
    erase(net, state)


def external_packet(net, action, budget):
    """Driver-side input, supplied as one ordered packet at the sole aperture."""
    bits = [bit(net, action == "on" or (action == "first-two" and frame <= 2))
            for frame in range(1, budget + 1)]
    return pack(net, bits)


def signal_frames(net, spec, budget, aperture=None):
    """Yield (condition, replies, clear) as graph endpoints, with no value reads."""
    actions = unpack(net, aperture, budget) if aperture is not None else [None] * budget
    for frame, (condition, action) in enumerate(zip(clock_bits(net, spec["clock"], budget), actions), 1):
        observed, *local_conditions = copy_bit(net, condition, 4)
        replies = []
        for port, local in enumerate(local_conditions):
            controlled = port == spec["external"]
            cloned = port == spec["endogenous"]
            if controlled or cloned:
                local, gate = copy_bit(net, local, 2)
                if spec["trigger"] == 0:
                    gate = invert(net, gate)
            normal = choose(net, local, *(bit(net, value) for value in spec["law"]))
            if controlled:
                normal = xor(net, normal, conjunction(net, gate, action))
            elif cloned:
                normal = xor(net, normal, gate)
            replies.append(normal)
        yield observed, replies, frame == spec["clear_before"]


def take_boundary(net, label):
    endpoint = ("F", label)
    neighbor = net.adj.pop(endpoint)
    net.free.remove(endpoint)
    net.adj[neighbor] = None
    return neighbor


def build_inputs(net, spec, budget, route):
    """Build the plant, its observation interface and the one external cut edge.

    ``route`` packages the ordered frames and attaches them to observer inputs.
    """
    aperture = net.boundary("EXT") if spec["external"] is not None else None
    frames = []
    count_mode = spec["interface"] == "count"
    for condition, replies, clear in signal_frames(net, spec, budget, aperture):
        if count_mode:
            low, high = count_replies(net, replies)
            replies = [low, high, bit(net, 0)]
        frames.append((clear, condition, count_mode, replies))
    bindings = route(net, frames)
    external_cut = None
    if aperture is not None:
        world_port = take_boundary(net, "EXT")
        mark = net.next
        host_port = external_packet(net, spec["action"], budget)
        net.link(world_port, host_port)
        external_cut = {"world_port": world_port, "host_port": host_port,
                        "host_cells": [f"c{index}" for index in range(mark, net.next)]}
    return bindings, external_cut
