"""Run the bounded-switch observer against a separate JSON-lines instrument."""

import argparse
import json
import sys

from multi_switch import walk_periods, walk_probe
from prefix_supports import PrefixSupports
from switch_probe import adaptive_periods, decode_sweeps, fixed_periods, one_switch_probe


def session(mode, size, sparsity, switches, flips, erasures, source, sink, early_stop=False):
    """Emit each request before reading one tagged response. No truth labels."""
    if mode == "adaptive":
        single = switches == 1 and flips == 0
        deadline = (adaptive_periods(size, sparsity, erasures) if single
                    else walk_periods(size, sparsity, switches, erasures, flips=flips))
    elif mode == "fixed":
        deadline = fixed_periods(size, sparsity, switches, flips, erasures)
    else:
        raise ValueError("unknown protocol")
    period = 0
    lost = 0
    monitor = PrefixSupports(size, sparsity, switches, flips, erasures) if early_stop else None

    class Identified(Exception):
        pass

    def emit(row):
        print(json.dumps(row, separators=(",", ":")), file=sink, flush=True)

    def sample(phase):
        nonlocal period, lost
        if period >= deadline:
            raise ValueError("deadline exceeded")
        emit({"period": period, "phase": phase})
        line = source.readline()
        if not line:
            raise ValueError("instrument disconnected")
        response = json.loads(line)
        if type(response) is not dict or response.keys() != {"period", "phase", "bit"}:
            raise ValueError("expected only period, phase and bit")
        if any(type(response[k]) is not int or response[k] != v
               for k, v in (("period", period), ("phase", phase))):
            raise ValueError("unexpected period or phase")
        bit = response["bit"]
        if bit is None:
            lost += 1
            if lost > erasures:
                raise ValueError("too many erasures")
        elif type(bit) is not int or bit not in (0, 1):
            raise ValueError("expected a bit or null")
        period += 1
        if monitor is not None:
            unique = monitor.observe(phase, bit)
            if unique is not None:
                raise Identified(unique)
        return bit

    try:
        if mode == "adaptive":
            action = (one_switch_probe(size, sparsity, sample, erasures) if single
                      else walk_probe(size, sparsity, switches, sample, erasures, flips=flips))
        else:
            readings = [sample(i % size) for i in range(deadline)]
            action = decode_sweeps(readings, size, sparsity, switches, flips, erasures)
    except Identified as done:
        action = done.args[0]
    else:
        if monitor is not None:
            raise ArithmeticError("decoder stopped on an ambiguous prefix")
    emit({"action": action, "periods": period, "erasures": lost})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("fixed", "adaptive"))
    parser.add_argument("--size", type=int, required=True)
    parser.add_argument("--sparsity", type=int, required=True)
    parser.add_argument("--switches", type=int, default=1)
    parser.add_argument("--flips", type=int, default=0)
    parser.add_argument("--erasures", type=int, default=0)
    parser.add_argument("--early-stop", action="store_true",
                        help="stop at the first unique support (up to 100000 candidate supports)")
    args = parser.parse_args()
    try:
        session(**vars(args), source=sys.stdin, sink=sys.stdout)
    except ValueError as error:
        parser.error(str(error))
