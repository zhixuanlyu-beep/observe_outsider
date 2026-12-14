"""Parity probes for sparse post-clamp action with unknown phase calibration."""

from functools import lru_cache


def _remainder(value, divisor):
    while value and value.bit_length() >= divisor.bit_length():
        value ^= divisor << (value.bit_length() - divisor.bit_length())
    return value


def _gcd(a, b):
    while b:
        a, b = b, _remainder(a, b)
    return a


def _multiply(a, b, polynomial):
    result = 0
    while b:
        if b & 1:
            result ^= a
        a <<= 1
        b >>= 1
    return _remainder(result, polynomial)


def _power(a, exponent, polynomial):
    result = 1
    while exponent:
        if exponent & 1:
            result = _multiply(result, a, polynomial)
        a = _multiply(a, a, polynomial)
        exponent >>= 1
    return result


@lru_cache(maxsize=16)
def field_polynomial(m):
    """Select a monic irreducible polynomial using Frobenius factor tests."""
    if m < 2:
        raise ValueError("at least two phase bits are required")
    size = 1 << m
    for polynomial in range(size + 1, 2 * size, 2):
        x = 2
        for _ in range(m // 2):
            x = _multiply(x, x, polynomial)
            if _gcd(x ^ 2, polynomial) != 1:
                break
        else:
            return polynomial
    raise ValueError("failed to construct the binary extension field")


def _mask_indices(m, sparsity):
    if type(m) is not int or type(sparsity) is not int or m < 2 or not 1 <= 2 * sparsity < (1 << m):
        raise ValueError("the sparsity bound must be positive and less than half the period")
    return tuple(range(1, 2 * sparsity, 2))


@lru_cache(maxsize=32)
def phase_masks(m, sparsity):
    """Return packed binary rows for parity and odd field power sums."""
    exponents = _mask_indices(m, sparsity)
    q = 1 << m
    polynomial = field_polynomial(m)
    rows = [(1 << q) - 1]
    for exponent in exponents:
        values = [_power(phase, exponent, polynomial) for phase in range(q)]
        rows.extend(sum(((value >> bit) & 1) << phase for phase, value in enumerate(values)) for bit in range(m))
    return tuple(rows)


def measure(masks, pattern):
    """Evaluate the parity rows on a packed phase pattern."""
    return tuple((mask & pattern).bit_count() % 2 for mask in masks)


def _solve(rows, n, polynomial):
    """Solve a linear system over the binary extension field, or return None."""
    basis = {}
    size = 1 << (polynomial.bit_length() - 1)
    for row in rows:
        for pivot in range(n):
            value = row[pivot]
            if not value:
                continue
            if pivot not in basis:
                inverse = _power(value, size - 2, polynomial)
                basis[pivot] = [_multiply(x, inverse, polynomial) for x in row]
                break
            known = basis[pivot]
            for j in range(pivot, n + 1):
                row[j] ^= _multiply(value, known[j], polynomial)
        else:
            if row[-1]:
                return None
    solution = [0] * n
    for pivot, row in sorted(basis.items(), reverse=True):
        value = row[-1]
        for j in range(pivot + 1, n):
            value ^= _multiply(row[j], solution[j], polynomial)
        solution[pivot] = value
    return solution


def decode_phases(m, sparsity, reading):
    """Recover the sparse action from a noiseless, calibrated-away syndrome."""
    exponents = _mask_indices(m, sparsity)
    if len(reading) != 1 + len(exponents) * m or any(bit not in (0, 1) for bit in reading):
        raise ValueError("invalid phase syndrome length or symbols")
    q = 1 << m
    polynomial = field_polynomial(m)
    sums = [0] * (2 * sparsity + 1)
    for exponent in range(1, len(sums)):
        if exponent % 2:
            offset = 1 + ((exponent - 1) // 2) * m
            sums[exponent] = sum(reading[offset + bit] << bit for bit in range(m))
        else:
            half = sums[exponent // 2]
            sums[exponent] = _multiply(half, half, polynomial)

    for n in range(sparsity + 1):
        system = [sums[t:t + n + 1] for t in range(1, len(sums) - n)]
        coefficients = _solve(system, n, polynomial)
        if coefficients is not None:
            break
    else:
        raise ValueError("no admissible sparse recurrence")

    phases = []
    for phase in range(1, q):
        value = 1
        for coefficient in reversed(coefficients):
            value = _multiply(value, phase, polynomial) ^ coefficient
        if not value:
            phases.append(phase)
    if reading[0] ^ (len(phases) % 2):
        phases.insert(0, 0)
    pattern = sum(1 << phase for phase in phases)
    if len(phases) > sparsity or measure(phase_masks(m, sparsity), pattern) != tuple(reading):
        raise ValueError("the syndrome is inconsistent with the sparse action model")
    return tuple(phases)
