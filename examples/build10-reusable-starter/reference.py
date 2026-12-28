"""Independent pure-Python reference specification for stdlib/bounded_state.crust.

Intentionally imports NOTHING from `compiler/` or `crustcli/`. Uses Python's
arbitrary-precision integers with explicit U64_MAX range checks so differential
testing compares the Crust interpreter and Python compiler backend against an
independent oracle.
"""
from __future__ import annotations

U64_MAX = (1 << 64) - 1
BPS_DENOM = 10_000


class RefTrap(Exception):
    """Expected fail-closed trap in the independent reference model."""


def _u64(val: int) -> int:
    if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= U64_MAX):
        raise RefTrap("u64 range violation")
    return val


def mul_within(a: int, b: int) -> bool:
    _u64(a)
    _u64(b)
    return a * b <= U64_MAX


def clamp_u64(x: int, lo: int, hi: int) -> int:
    _u64(x)
    _u64(lo)
    _u64(hi)
    if lo > hi:
        raise RefTrap("inverted clamp bounds")
    return min(max(x, lo), hi)


def abs_diff(a: int, b: int) -> int:
    _u64(a)
    _u64(b)
    return abs(a - b)


def midpoint_u64(a: int, b: int) -> int:
    _u64(a)
    _u64(b)
    return (a + b) // 2


def checked_div(a: int, b: int) -> int:
    _u64(a)
    _u64(b)
    if b == 0:
        raise RefTrap("division by zero")
    return a // b


def div_ceil(a: int, b: int) -> int:
    _u64(a)
    _u64(b)
    if b == 0:
        raise RefTrap("division by zero")
    q, r = divmod(a, b)
    return _u64(q + (1 if r else 0))


def bps_valid(bps: int) -> bool:
    _u64(bps)
    return bps <= BPS_DENOM


def bps_floor(amount: int, bps: int) -> int:
    _u64(amount)
    _u64(bps)
    if bps > BPS_DENOM:
        raise RefTrap("bps out of bounds")
    return _u64((amount * bps) // BPS_DENOM)


def bps_ceil(amount: int, bps: int) -> int:
    _u64(amount)
    _u64(bps)
    if bps > BPS_DENOM:
        raise RefTrap("bps out of bounds")
    q, r = divmod(amount * bps, BPS_DENOM)
    return _u64(q + (1 if r else 0))


def net_after_bps_ceil(gross: int, fee_bps: int) -> int:
    _u64(gross)
    fee = bps_ceil(gross, fee_bps)
    return _u64(gross - fee)


def state_valid(used: int, cap: int, epoch: int, max_epoch: int) -> bool:
    _u64(used)
    _u64(cap)
    _u64(epoch)
    _u64(max_epoch)
    return used <= cap and epoch <= max_epoch


def can_allocate(used: int, cap: int, delta: int) -> bool:
    _u64(used)
    _u64(cap)
    _u64(delta)
    return delta > 0 and used <= cap and (used + delta) <= cap


def allocate(used: int, cap: int, delta: int) -> int:
    if not can_allocate(used, cap, delta):
        raise RefTrap("allocate rejected")
    return _u64(used + delta)


def can_release(used: int, cap: int, delta: int) -> bool:
    _u64(used)
    _u64(cap)
    _u64(delta)
    return delta > 0 and used <= cap and delta <= used


def release(used: int, cap: int, delta: int) -> int:
    if not can_release(used, cap, delta):
        raise RefTrap("release rejected")
    return _u64(used - delta)


def advance_epoch(current_epoch: int, next_epoch: int, max_epoch: int) -> int:
    _u64(current_epoch)
    _u64(next_epoch)
    _u64(max_epoch)
    if not (current_epoch <= max_epoch and current_epoch < next_epoch <= max_epoch):
        raise RefTrap("advance_epoch rejected")
    return next_epoch


def transition_verdict(
    action: str,
    used: int,
    cap: int,
    delta: int,
    current_epoch: int,
    next_epoch: int,
    max_epoch: int,
) -> str:
    if not state_valid(used, cap, current_epoch, max_epoch):
        return "invalid_state"
    if action == "allocate":
        if delta == 0:
            return "zero_delta"
        return "ok" if (used + delta) <= cap else "exceeds_capacity"
    if action == "release":
        if delta == 0:
            return "zero_delta"
        return "ok" if delta <= used else "exceeds_used"
    if action == "advance_epoch":
        if next_epoch <= current_epoch:
            return "non_monotonic_epoch"
        return "ok" if next_epoch <= max_epoch else "epoch_out_of_bounds"
    return "unknown_action"


def permits_live_execution(mode: str) -> bool:
    return False


# --- Deliberately defective mutation controls ---
# Each mutant introduces one classic safety bug; the verifier must catch 100%.

def mutant_wrapping_allocate(used: int, cap: int, delta: int) -> int:
    """Bug: wraps u64 on overflow instead of checking capacity."""
    if delta == 0:
        raise RefTrap("zero")
    return (used + delta) & U64_MAX


def mutant_silent_swap_clamp(x: int, lo: int, hi: int) -> int:
    """Bug: silently swaps inverted bounds instead of failing closed."""
    if lo > hi:
        lo, hi = hi, lo
    return min(max(x, lo), hi)


def mutant_unguarded_bps_floor(amount: int, bps: int) -> int:
    """Bug: allows bps > 10000 without trapping."""
    return _u64((amount * bps) // BPS_DENOM)


def mutant_naive_div_ceil(a: int, b: int) -> int:
    """Bug: computes (a + b - 1) // b in u64, which overflows near U64_MAX."""
    if b == 0:
        raise RefTrap("division by zero")
    num = a + b - 1
    if num > U64_MAX:
        raise RefTrap("spurious overflow near U64_MAX")
    return num // b


def mutant_non_monotonic_epoch(current_epoch: int, next_epoch: int, max_epoch: int) -> int:
    """Bug: permits next_epoch == current_epoch (replay risk)."""
    if not (current_epoch <= max_epoch and current_epoch <= next_epoch <= max_epoch):
        raise RefTrap("epoch rejected")
    return next_epoch


def mutant_allows_live_mode(mode: str) -> bool:
    """Bug: permits live execution mode."""
    return mode == "live"
