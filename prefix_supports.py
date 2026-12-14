"""Exact prefix support sets from tagged raw samples, independent of the walk."""

from itertools import combinations
from math import comb


class PrefixSupports:
    """Track feasible supports as bit sets for each remaining noise hypothesis."""

    def __init__(self, size, sparsity, switches, flips, erasures, *, max_supports=100000):
        if not 0 < 2 * sparsity < size or min(switches, flips, erasures) < 0:
            raise ValueError("invalid support or noise budget")
        count = 0
        for weight in range(sparsity + 1):
            count += comb(size, weight)
            if count > max_supports:
                raise ValueError("support enumeration exceeds limit, omit --early-stop")
        self.actions = [a for w in range(sparsity + 1) for a in combinations(range(size), w)]
        self.size = size
        self.sparsity = sparsity
        self.erasures = erasures
        self.switches = switches
        self.flips = flips
        self.full = (1 << count) - 1
        self.possible = self.full
        self.states = {(0, 0, level): self.full for level in (0, 1)}
        self.columns = {}

    def observe(self, phase, bit):
        """Return a unique support (possibly empty), or None while ambiguous."""
        if not 0 <= phase < self.size or bit not in (0, 1, None):
            raise ValueError("invalid phase or receipt")
        if bit is None:
            if not self.erasures:
                raise ValueError("too many erasures")
            self.erasures -= 1
        else:
            if self.sparsity == 1:
                column = 1 << (phase + 1)
            elif phase not in self.columns:
                packed = bytearray((len(self.actions) + 7) // 8)
                for i, action in enumerate(self.actions):
                    if phase in action:
                        packed[i // 8] |= 1 << (i % 8)
                column = self.columns[phase] = int.from_bytes(packed, "little")
            else:
                column = self.columns[phase]
            following = {}
            possible = 0
            for (used, errors, last), mask in self.states.items():
                for level in (0, 1):
                    changes = used + (level != last)
                    if changes > self.switches:
                        continue
                    match = column if bit ^ level else self.full ^ column
                    for extra, subset in enumerate((mask & match, mask & ~match)):
                        if subset and errors + extra <= self.flips:
                            key = (changes, errors + extra, level)
                            following[key] = following.get(key, 0) | subset
                            possible |= subset
            self.states = following
            self.possible = possible
            if not possible:
                raise ValueError("no support fits the observed prefix")
        if self.possible.bit_count() == 1:
            return list(self.actions[self.possible.bit_length() - 1])
        return None
