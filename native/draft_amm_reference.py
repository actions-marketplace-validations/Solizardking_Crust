"""Reference semantics for the sbpf-draft-amm target (0tx 1:1 replay spec).

Pure-Python transcription of the swap/init kernel the native sBPF image must
match byte-for-byte. Used by ``draft_amm_replay.py`` as the oracle for the
seven control cases and the 100-swap xorshift sequence, and by the Lean model
as the ground truth. No Solana, no network, no keys: integers only.

ABI (little-endian, matches 0tx's harness):
  account data : 24 bytes [kind: u64, x: u64, y: u64]
  instruction  : 24 bytes [tag: u64, arg1: u64, arg2: u64]

Discriminators are Anchor sha256-prefix u64s, fixed by the harness.
Errors are returned as InstructionError::Custom(code).
"""

MASK64 = (1 << 64) - 1

# Anchor discriminators (sha256 first 8 bytes, little-endian u64).
INIT = 7219264073434610652            # "global:init"
SWAP_X_FOR_Y = 17307000065081790255  # "global:swap_x_for_y"
SWAP_Y_FOR_X = 1376161705249209404   # "global:swap_y_for_x"
POOL_HEADER = 13577703138238765809   # "account:Pool"

# InstructionError::Custom codes.
ERR_ALREADY_INIT = 2013   # init when kind != 0
ERR_SLIPPAGE = 6000       # quote < minimum
ERR_ZERO_INPUT = 6001     # amount == 0 (or init arg == 0)
ERR_NO_LIQUIDITY = 6002   # quote == 0 or quote >= reserve_out (or kind mismatch)


class Reject(Exception):
    """Carries the Custom error code; the account is left untouched."""

    def __init__(self, code):
        super().__init__(f"Custom({code})")
        self.code = code


def _u64(v):
    if not (0 <= v <= MASK64):
        raise Reject(ERR_NO_LIQUIDITY)   # out-of-range guard, never hit by spec inputs
    return v


def process(account, ix):
    """Return the new 24-byte account state (kind, x, y) on success, or raise
    Reject(code). ``account`` and ``ix`` are 3-tuples of u64."""
    kind, x, y = account
    tag, arg1, arg2 = ix

    if tag == INIT:
        if kind != 0:
            raise Reject(ERR_ALREADY_INIT)
        if arg1 == 0 or arg2 == 0:
            raise Reject(ERR_ZERO_INPUT)
        return (POOL_HEADER, _u64(arg1), _u64(arg2))

    if tag == SWAP_X_FOR_Y:
        reserve_in, reserve_out = x, y
    elif tag == SWAP_Y_FOR_X:
        reserve_in, reserve_out = y, x
    else:
        raise Reject(ERR_NO_LIQUIDITY)   # unknown tag: default reject

    if kind != POOL_HEADER:
        raise Reject(ERR_NO_LIQUIDITY)

    amount, minimum = arg1, arg2
    if amount == 0:
        raise Reject(ERR_ZERO_INPUT)

    # 0.3% fee rounded down, exact 128-bit mul-div (floor).
    net = amount - amount * 3 // 1000
    quote = (net * reserve_out) // (reserve_in + net)
    if quote == 0 or quote >= reserve_out:
        raise Reject(ERR_NO_LIQUIDITY)
    if quote < minimum:
        raise Reject(ERR_SLIPPAGE)

    reserve_in = _u64(reserve_in + amount)
    reserve_out = reserve_out - quote

    if tag == SWAP_X_FOR_Y:
        return (POOL_HEADER, reserve_in, reserve_out)
    return (POOL_HEADER, reserve_out, reserve_in)


def quote_only(account, tag, amount):
    """The exact output quote for a swap, without applying it; used to build
    min_out for the no-slippage 100-swap sequence. Raises Reject on a bad
    swap so the caller can mirror the on-chain path."""
    kind, x, y = account
    if tag == SWAP_X_FOR_Y:
        reserve_in, reserve_out = x, y
    elif tag == SWAP_Y_FOR_X:
        reserve_in, reserve_out = y, x
    else:
        raise Reject(ERR_NO_LIQUIDITY)
    if kind != POOL_HEADER:
        raise Reject(ERR_NO_LIQUIDITY)
    if amount == 0:
        raise Reject(ERR_ZERO_INPUT)
    net = amount - amount * 3 // 1000
    quote = (net * reserve_out) // (reserve_in + net)
    if quote == 0 or quote >= reserve_out:
        raise Reject(ERR_NO_LIQUIDITY)
    return quote


def xorshift64(seed):
    """The harness PRNG: classic xorshift64, yielding one u64 per call."""
    s = seed & MASK64
    while True:
        s ^= (s << 13) & MASK64
        s ^= s >> 7
        s ^= (s << 17) & MASK64
        s &= MASK64
        yield s


def control_cases():
    """The seven fixed controls, each (label, start_account, ix, expect).
    ``expect`` is either ('ok', new_account) or ('err', code). Each tuple also
    says whether the harness resets the pool to [500_000, 500_000] first."""
    pool = (POOL_HEADER, 500_000, 500_000)
    zero = (0, 0, 0)
    return [
        ("swap_x(1000, min=995)", pool, (SWAP_X_FOR_Y, 1000, 995),
         ("ok", (POOL_HEADER, 501_000, 499_005)), False),
        ("reset; swap_x(1000, min=996)", pool, (SWAP_X_FOR_Y, 1000, 996),
         ("err", ERR_SLIPPAGE), True),
        ("swap_x(1000, min=994)", pool, (SWAP_X_FOR_Y, 1000, 994),
         ("ok", (POOL_HEADER, 501_000, 499_005)), False),
        ("reset; swap_x(0, 0)", pool, (SWAP_X_FOR_Y, 0, 0),
         ("err", ERR_ZERO_INPUT), True),
        ("swap_y(1, 0)", pool, (SWAP_Y_FOR_X, 1, 0),
         ("err", ERR_NO_LIQUIDITY), False),
        ("init(500_000, 500_000) on live pool", pool, (INIT, 500_000, 500_000),
         ("err", ERR_ALREADY_INIT), False),
        ("reset to zero; init(500_000, 500_000)", zero, (INIT, 500_000, 500_000),
         ("ok", (POOL_HEADER, 500_000, 500_000)), False),
    ]


if __name__ == "__main__":
    # Self-check the controls against the reference, no sBPF involved.
    for label, acct, ix, expect, _reset in control_cases():
        try:
            got = ("ok", process(acct, ix))
        except Reject as r:
            got = ("err", r.code)
        status = "PASS" if got == expect else f"FAIL got={got} want={expect}"
        print(f"{status}  {label}")
