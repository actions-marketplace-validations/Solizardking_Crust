//! Beat-this-curve entry for examples/launchpad/CHALLENGE.md.
//!
//! Zero-dependency, pure `#[no_std]` Rust (no inline assembly) implementing
//! `buy`, `sell`, and `claim_fees` from `examples/launchpad/launchpad.crust`
//! with every safety check preserved: account count, duplicate-account
//! rejection, owner, size, type tag, signer, writable, balance/reserve, and
//! checked u64 arithmetic / exact 128-by-64 muldiv.
#![no_std]

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}

// --- Protocol constants (from launchpad.crust) ---
const VIRTUAL_SOL: u64 = 30_000_000_000;
const VIRTUAL_TOKENS: u64 = 73_000_000_000_000;
const TOTAL_SUPPLY: u64 = 1_000_000_000_000_000;
const MIGRATION_FEE: u64 = 6_000_000_000;
const LEAST_LIQUIDITY: u64 = 100_000_000;

const CURVE_SIZE: u64 = 296;
const POSITION_SIZE: u64 = 80;
const RESERVE: u64 = (128 + CURVE_SIZE) * 6960;

// 8-byte little-endian Anchor discriminators (exact match with launchpad.crust)
const TAG_CURVE: u64 = 0xb633_47b4_42f9_b4bf;
const TAG_POSITION: u64 = 0xd0f7_407a_e48f_bcaa;
const TAG_BUY: u64 = 0xeaeb_da01_123d_0666;
const TAG_SELL: u64 = 0xad83_7f01_a485_e633;
const TAG_CLAIM: u64 = 0xcab8_340c_9ce9_fb52;

// Error codes (Solana ProgramError::Custom(code) == code as u64)
const ERR_ACCOUNT: u64 = 1;
const ERR_ARITHMETIC: u64 = 2;
const ERR_NO_MATCH: u64 = 3;
const ERR_FUNDS: u64 = 4;

// --- Serialized Solana BPF input layout (all offsets fit signed imm16) ---
const ACC0: usize = 8;
const ACC0_KEY: usize = ACC0 + 8;
const ACC0_OWNER: usize = ACC0 + 40;
const ACC0_LAMPORTS: usize = ACC0 + 72;
const ACC0_DATA_LEN: usize = ACC0 + 80;
const CURVE_DATA: usize = ACC0 + 88;
const CURVE_TAG: usize = CURVE_DATA;
const CURVE_FEE_WALLET: usize = CURVE_DATA + 40;
const CURVE_PROTOCOL: usize = CURVE_DATA + 72;
const CURVE_SOL: usize = CURVE_DATA + 232;
const CURVE_COINS: usize = CURVE_DATA + 240;
const CURVE_TARGET: usize = CURVE_DATA + 248;
const CURVE_CREATOR_FEES: usize = CURVE_DATA + 256;
const CURVE_PROTOCOL_FEES: usize = CURVE_DATA + 264;
const CURVE_STAGE: usize = CURVE_DATA + 272;

const ACC1: usize = ACC0 + 10632;
const ACC1_KEY: usize = ACC1 + 8;
const ACC1_OWNER: usize = ACC1 + 40;
const ACC1_LAMPORTS: usize = ACC1 + 72;
const ACC1_DATA_LEN: usize = ACC1 + 80;
const POS_DATA: usize = ACC1 + 88;
const POS_TAG: usize = POS_DATA;
const POS_CURVE: usize = POS_DATA + 8;
const POS_OWNER: usize = POS_DATA + 40;
const POS_COINS: usize = POS_DATA + 72;

const TRADE_ACC2: usize = ACC1 + 10416;
const TRADE_ACC2_WRITABLE: usize = TRADE_ACC2 + 2;
const TRADE_ACC2_KEY: usize = TRADE_ACC2 + 8;
const TRADE_ACC2_OWNER: usize = TRADE_ACC2 + 40;
const TRADE_ACC2_LAMPORTS: usize = TRADE_ACC2 + 72;
const TRADE_ACC2_DATA_LEN: usize = TRADE_ACC2 + 80;
const TRADE_IX_LEN: usize = TRADE_ACC2 + 10336;
const TRADE_IX_TAG: usize = TRADE_IX_LEN + 8;
const TRADE_ARG0: usize = TRADE_IX_LEN + 16;
const TRADE_ARG1: usize = TRADE_IX_LEN + 24;
const TRADE_PROG_ID: usize = TRADE_IX_LEN + 32;

const CLAIM_ACC2: usize = ACC1 + 10336;
const CLAIM_ACC2_KEY: usize = CLAIM_ACC2 + 8;
const CLAIM_ACC2_LAMPORTS: usize = CLAIM_ACC2 + 72;
const CLAIM_ACC2_DATA_LEN: usize = CLAIM_ACC2 + 80;
const CLAIM_IX_LEN: usize = CLAIM_ACC2 + 10336;
const CLAIM_IX_TAG: usize = CLAIM_IX_LEN + 8;
const CLAIM_PROG_ID: usize = CLAIM_IX_LEN + 16;

#[inline(always)]
unsafe fn r8(base: *const u8, off: usize) -> u8 {
    *base.add(off)
}

#[inline(always)]
unsafe fn r16(base: *const u8, off: usize) -> u16 {
    *(base.add(off) as *const u16)
}

#[inline(always)]
unsafe fn r32(base: *const u8, off: usize) -> u32 {
    *(base.add(off) as *const u32)
}

#[inline(always)]
unsafe fn r64(base: *const u8, off: usize) -> u64 {
    *(base.add(off) as *const u64)
}

#[inline(always)]
unsafe fn w64(base: *mut u8, off: usize, val: u64) {
    *(base.add(off) as *mut u64) = val;
}

/// Cold error sink: `black_box` prevents LLVM from hoisting `mov r0, ERR`
/// onto the hot path across multi-branch checks like `eq32`.
#[cold]
#[inline(never)]
fn fail(code: u64) -> u64 {
    core::hint::black_box(code)
}

#[cold]
#[inline(never)]
unsafe fn fail_header(input: *const u8, off: usize) -> u64 {
    if r8(input, off) != 0xff {
        ERR_NO_MATCH
    } else {
        ERR_ACCOUNT
    }
}

#[inline(always)]
unsafe fn eq32(base: *const u8, a: usize, b: usize) -> bool {
    r64(base, a) == r64(base, b)
        && r64(base, a + 8) == r64(base, b + 8)
        && r64(base, a + 16) == r64(base, b + 16)
        && r64(base, a + 24) == r64(base, b + 24)
}

#[inline(always)]
unsafe fn is_zero32(base: *const u8, off: usize) -> bool {
    (r64(base, off) | r64(base, off + 8) | r64(base, off + 16) | r64(base, off + 24)) == 0
}

/// Checked u64 addition against a compile-time constant (`lddw + jgt`).
macro_rules! cadd_const {
    ($v:expr, $k:expr) => {{
        let _v: u64 = $v;
        if _v > u64::MAX - $k {
            return fail(ERR_ARITHMETIC);
        }
        _v.wrapping_add($k)
    }};
}

/// Checked u64 addition of two runtime values without LLVM's uadd.with.overflow flag dance.
macro_rules! cadd {
    ($a:expr, $b:expr) => {{
        let _a: u64 = $a;
        let _b: u64 = $b;
        if _a > u64::MAX.wrapping_sub(_b) {
            return fail(ERR_ARITHMETIC);
        }
        _a.wrapping_add(_b)
    }};
}

/// Checked u64 subtraction lowered directly to `jlt + sub`.
macro_rules! csub {
    ($a:expr, $b:expr) => {{
        let _a: u64 = $a;
        let _b: u64 = $b;
        if _a < _b {
            return fail(ERR_ARITHMETIC);
        }
        _a.wrapping_sub(_b)
    }};
}

/// Cold cap when a Knuth trial quotient hits 2^32 (prevents LLVM from flattening
/// the ultra-rare branch into 15 instructions of branchless select + spills).
#[cold]
#[inline(never)]
fn cap_trial_q(q: u64, r: u64, d1: u64) -> (u64, u64) {
    (q.wrapping_sub(1), r.wrapping_add(d1))
}

/// Exact high 64 bits of `a * b` in pure u64 ops (black_box prevents LLVM from
/// lowering back into a software `__multi3` call).
#[inline(always)]
fn mul_hi(a: u64, b: u64) -> u64 {
    let a0 = a & 0xffff_ffff;
    let a1 = a >> 32;
    let b0 = b & 0xffff_ffff;
    let b1 = b >> 32;
    let p0 = core::hint::black_box(a0.wrapping_mul(b0) >> 32);
    let p1 = a1.wrapping_mul(b0).wrapping_add(p0);
    let p2 = a0.wrapping_mul(b1).wrapping_add(p1 & 0xffff_ffff);
    a1.wrapping_mul(b1)
        .wrapping_add(p1 >> 32)
        .wrapping_add(p2 >> 32)
}

/// Leading-zero count for every byte value 0..=255 (shared 256-byte table in .rodata).
static CLZ8: [u8; 256] = {
    let mut t = [0u8; 256];
    t[0] = 8;
    let mut i = 1usize;
    while i < 256 {
        t[i] = (i as u8).leading_zeros() as u8;
        i += 1;
    }
    t
};

/// Exact leading-zero count for any `c >= 2^32` (returns `s` in `0..=31`).
#[inline(always)]
fn clz_hi32(c: u64) -> u64 {
    let x = c >> 32;
    if x >= 0x1_0000 {
        if x >= 0x100_0000 {
            CLZ8[(x >> 24) as u8 as usize] as u64
        } else {
            8 + CLZ8[(x >> 16) as u8 as usize] as u64
        }
    } else if x >= 0x100 {
        16 + CLZ8[(x >> 8) as u8 as usize] as u64
    } else {
        24 + CLZ8[x as u8 as usize] as u64
    }
}

/// Exact floor((a * b) / c) on the exact 128-bit product.
/// Rejects c == 0 or quotient >= 2^64 with ERR_ARITHMETIC.
#[inline(always)]
fn muldiv(a: u64, b: u64, c: u64) -> Result<u64, u64> {
    if c == 0 {
        return Err(ERR_ARITHMETIC);
    }
    let lo = a.wrapping_mul(b);
    let hi = if (a >> 32) == 0 {
        if (b >> 32) == 0 {
            return Ok(lo / c);
        }
        let p0 = a.wrapping_mul(b & 0xffff_ffff);
        let p1 = a.wrapping_mul(b >> 32).wrapping_add(p0 >> 32);
        p1 >> 32
    } else if (b >> 32) == 0 {
        let p0 = b.wrapping_mul(a & 0xffff_ffff);
        let p1 = b.wrapping_mul(a >> 32).wrapping_add(p0 >> 32);
        p1 >> 32
    } else {
        mul_hi(a, b)
    };

    if hi >= c {
        return Err(ERR_ARITHMETIC);
    }
    if hi == 0 {
        return Ok(lo / c);
    }
    if (c >> 32) == 0 {
        let top = (hi << 32) | (lo >> 32);
        let q1 = top / c;
        let rem = ((top % c) << 32) | (lo & 0xffff_ffff);
        return Ok((q1 << 32) | (rem / c));
    }

    // Normalize d so bit 63 is set (c >= 2^32, so s in 0..=31).
    let s = clz_hi32(c);
    let (d, n32, n10) = if s == 0 {
        (c, hi, lo)
    } else {
        (c << s, (hi << s) | (lo >> (64 - s)), lo << s)
    };

    let d1 = d >> 32;
    // SAFETY: c >= 2^32 and d is normalized with bit 63 set, so d1 >= 2^31 > 0.
    if d1 == 0 {
        unsafe { core::hint::unreachable_unchecked() };
    }
    let d0 = d & 0xffff_ffff;
    let n1 = n10 >> 32;
    let n0 = n10 & 0xffff_ffff;

    // Knuth Algorithm D (base 2^32, normalized d1 >= 2^31).
    // Theorem B guarantees at most 2 decrements after capping q_hat at 2^32 - 1.
    let (q1, r2) = if n32 < d1 {
        (0u64, (n32 << 32) | n1)
    } else {
        let mut q = n32 / d1;
        let mut r = n32 % d1;
        if (q >> 32) != 0 {
            let capped = cap_trial_q(q, r, d1);
            q = capped.0;
            r = capped.1;
        }
        if (r >> 32) == 0 {
            let rhs = (r << 32) | n1;
            if q.wrapping_mul(d0) > rhs {
                q -= 1;
                r += d1;
                if (r >> 32) == 0 && q.wrapping_mul(d0) > ((r << 32) | n1) {
                    q -= 1;
                    r += d1;
                }
            }
        }
        let rem = ((r << 32) | n1).wrapping_sub(q.wrapping_mul(d0));
        (q, rem)
    };

    let mut q0 = r2 / d1;
    let mut r = r2 % d1;
    if (q0 >> 32) != 0 {
        let capped = cap_trial_q(q0, r, d1);
        q0 = capped.0;
        r = capped.1;
    }
    if (r >> 32) == 0 {
        let rhs = (r << 32) | n0;
        if q0.wrapping_mul(d0) > rhs {
            q0 -= 1;
            r += d1;
            if (r >> 32) == 0 && q0.wrapping_mul(d0) > ((r << 32) | n0) {
                q0 -= 1;
            }
        }
    }

    Ok((q1 << 32) | q0)
}

/// Out-of-line graduation check: only taken on the ~6% of buys that fill the curve,
/// keeping all 9 sBPF registers available for zero-spill muldiv and slashing worst-case CU.
#[cold]
#[inline(never)]
fn check_graduate(new_sol: u64, new_coins: u64) -> u64 {
    if new_sol < MIGRATION_FEE + LEAST_LIQUIDITY {
        return 6005;
    }
    let g_vcoins = if new_coins > u64::MAX - VIRTUAL_TOKENS {
        return ERR_ARITHMETIC;
    } else {
        new_coins.wrapping_add(VIRTUAL_TOKENS)
    };
    let g_vsol = if new_sol > u64::MAX - VIRTUAL_SOL {
        return ERR_ARITHMETIC;
    } else {
        new_sol.wrapping_add(VIRTUAL_SOL)
    };
    let pooled = match muldiv(new_sol.wrapping_sub(MIGRATION_FEE), g_vcoins, g_vsol) {
        Ok(v) => v,
        Err(e) => return e,
    };
    if pooled == 0 || pooled > new_coins {
        return 6005;
    }
    0
}

#[inline(always)]
unsafe fn check_trade_common(input: *mut u8) -> u64 {
    if r16(input, TRADE_ACC2) != 0x01ff {
        return fail_header(input, TRADE_ACC2);
    }
    if r64(input, TRADE_ACC2_DATA_LEN) != 0 || r64(input, TRADE_IX_LEN) != 24 {
        return fail(ERR_NO_MATCH);
    }
    if r64(input, CURVE_TAG) != TAG_CURVE
        || r64(input, POS_TAG) != TAG_POSITION
        || !eq32(input, ACC0_OWNER, TRADE_PROG_ID)
        || !eq32(input, ACC1_OWNER, TRADE_PROG_ID)
    {
        return fail(ERR_ACCOUNT);
    }
    if r64(input, CURVE_STAGE) != 0 {
        return fail(6000);
    }
    if !eq32(input, POS_CURVE, ACC0_KEY) {
        return fail(6001);
    }
    if !eq32(input, POS_OWNER, TRADE_ACC2_KEY) {
        return fail(6002);
    }
    0
}

#[inline(always)]
unsafe fn handle_buy(input: *mut u8) -> u64 {
    let paid0 = r64(input, TRADE_ARG0);
    let net0 = paid0.wrapping_sub(paid0 / 100);
    let v_coins = cadd_const!(r64(input, CURVE_COINS), VIRTUAL_TOKENS);
    let v_sol = cadd_const!(r64(input, CURVE_SOL), VIRTUAL_SOL);
    let denom = cadd!(v_sol, net0);
    let out = match muldiv(net0, v_coins, denom) {
        Ok(v) => v,
        Err(e) => return fail(e),
    };

    // Re-read fields post-muldiv and update in place (Solana reverts writes on error).
    let coins = r64(input, CURVE_COINS);
    if out == 0 || out < r64(input, TRADE_ARG1) || out >= coins {
        return fail(6003);
    }
    let new_coins = coins.wrapping_sub(out);
    w64(input, CURVE_COINS, new_coins);

    let paid = r64(input, TRADE_ARG0);
    let sol = r64(input, CURVE_SOL);
    let creator_fees = r64(input, CURVE_CREATOR_FEES);
    let protocol_fees = r64(input, CURVE_PROTOCOL_FEES);
    let owed0 = cadd!(sol, creator_fees);
    let owed1 = cadd!(owed0, protocol_fees);
    let owed = cadd!(owed1, paid);
    let curve_lamports = r64(input, ACC0_LAMPORTS);
    if curve_lamports < RESERVE || curve_lamports.wrapping_sub(RESERVE) < owed {
        return fail(6004);
    }

    // Because owed = sol + creator_fees + protocol_fees + paid <= u64::MAX
    // and paid = net + creator_part + protocol_part, none of these three adds can overflow.
    let total_fee = paid / 100;
    let creator_part = total_fee >> 1;
    let protocol_part = total_fee.wrapping_sub(creator_part);
    w64(input, CURVE_CREATOR_FEES, creator_fees.wrapping_add(creator_part));
    w64(input, CURVE_PROTOCOL_FEES, protocol_fees.wrapping_add(protocol_part));

    let new_pos_coins = cadd!(r64(input, POS_COINS), out);
    w64(input, POS_COINS, new_pos_coins);

    let new_sol = sol.wrapping_add(paid.wrapping_sub(total_fee));
    w64(input, CURVE_SOL, new_sol);

    if new_sol >= r64(input, CURVE_TARGET) {
        let rc = check_graduate(new_sol, new_coins);
        if rc != 0 {
            return rc;
        }
        w64(input, CURVE_STAGE, 1);
    }
    0
}

#[inline(always)]
unsafe fn handle_sell(input: *mut u8) -> u64 {
    if r8(input, TRADE_ACC2_WRITABLE) != 1 || !is_zero32(input, TRADE_ACC2_OWNER) {
        return fail(ERR_ACCOUNT);
    }
    let amount0 = r64(input, TRADE_ARG0);
    let v_sol = cadd_const!(r64(input, CURVE_SOL), VIRTUAL_SOL);
    let v_coins = cadd_const!(r64(input, CURVE_COINS), VIRTUAL_TOKENS);
    let denom = cadd!(v_coins, amount0);
    let gross = match muldiv(v_sol, amount0, denom) {
        Ok(v) => v,
        Err(e) => return fail(e),
    };

    // Re-read fields post-muldiv and write in place (Solana reverts writes on error).
    let sol = r64(input, CURVE_SOL);
    if gross > sol {
        return fail(6006);
    }
    w64(input, CURVE_SOL, sol.wrapping_sub(gross));

    let amount = r64(input, TRADE_ARG0);
    let coins = r64(input, CURVE_COINS);
    let sold_supply = csub!(TOTAL_SUPPLY, coins);
    if amount > sold_supply {
        return fail(6007);
    }
    w64(input, CURVE_COINS, coins.wrapping_add(amount));

    let total_fee = gross / 100;
    let pays = gross.wrapping_sub(total_fee);
    if pays == 0 || pays < r64(input, TRADE_ARG1) {
        return fail(6008);
    }

    let new_pos_coins = csub!(r64(input, POS_COINS), amount);
    w64(input, POS_COINS, new_pos_coins);

    let creator_part = total_fee >> 1;
    let new_creator_fees = cadd!(r64(input, CURVE_CREATOR_FEES), creator_part);
    w64(input, CURVE_CREATOR_FEES, new_creator_fees);

    let protocol_part = total_fee.wrapping_sub(creator_part);
    let new_protocol_fees = cadd!(r64(input, CURVE_PROTOCOL_FEES), protocol_part);
    w64(input, CURVE_PROTOCOL_FEES, new_protocol_fees);

    let curve_lamports = r64(input, ACC0_LAMPORTS);
    if curve_lamports < RESERVE || curve_lamports.wrapping_sub(RESERVE) < pays {
        return fail(ERR_FUNDS);
    }
    w64(input, ACC0_LAMPORTS, curve_lamports.wrapping_sub(pays));

    let new_seller_lamports = cadd!(r64(input, TRADE_ACC2_LAMPORTS), pays);
    w64(input, TRADE_ACC2_LAMPORTS, new_seller_lamports);
    0
}

#[inline(always)]
unsafe fn handle_claim_fees(input: *mut u8) -> u64 {
    if (r32(input, CLAIM_ACC2) & 0x00ff_00ff) != 0x0001_00ff {
        return fail_header(input, CLAIM_ACC2);
    }
    if r64(input, CLAIM_ACC2_DATA_LEN) != 0
        || r64(input, CLAIM_IX_LEN) != 8
        || r64(input, CLAIM_IX_TAG) != TAG_CLAIM
    {
        return fail(ERR_NO_MATCH);
    }
    if r64(input, CURVE_TAG) != TAG_CURVE || !eq32(input, ACC0_OWNER, CLAIM_PROG_ID) {
        return fail(ERR_ACCOUNT);
    }
    if !eq32(input, ACC1_KEY, CURVE_FEE_WALLET) {
        return fail(6009);
    }
    if !eq32(input, CLAIM_ACC2_KEY, CURVE_PROTOCOL) {
        return fail(6010);
    }

    let creator_due = r64(input, CURVE_CREATOR_FEES);
    let protocol_due = r64(input, CURVE_PROTOCOL_FEES);
    let total_due = cadd!(creator_due, protocol_due);
    if total_due == 0 {
        return fail(6011);
    }

    let curve_lamports = r64(input, ACC0_LAMPORTS);
    if curve_lamports < RESERVE || curve_lamports.wrapping_sub(RESERVE) < total_due {
        return fail(ERR_FUNDS);
    }
    w64(input, CURVE_CREATOR_FEES, 0);
    w64(input, ACC0_LAMPORTS, curve_lamports.wrapping_sub(total_due));
    w64(input, CURVE_PROTOCOL_FEES, 0);

    let new_fee_lamports = cadd!(r64(input, ACC1_LAMPORTS), creator_due);
    w64(input, ACC1_LAMPORTS, new_fee_lamports);

    let new_proto_lamports = cadd!(r64(input, CLAIM_ACC2_LAMPORTS), protocol_due);
    w64(input, CLAIM_ACC2_LAMPORTS, new_proto_lamports);
    0
}

#[no_mangle]
pub unsafe extern "C" fn entrypoint(input: *mut u8) -> u64 {
    if r64(input, 0) != 3 || r64(input, ACC0_DATA_LEN) != CURVE_SIZE {
        return fail(ERR_NO_MATCH);
    }
    if (r32(input, ACC0) & 0x00ff_00ff) != 0x0001_00ff {
        return fail_header(input, ACC0);
    }
    if (r32(input, ACC1) & 0x00ff_00ff) != 0x0001_00ff {
        return fail_header(input, ACC1);
    }

    let acc1_len = r64(input, ACC1_DATA_LEN);
    if acc1_len == POSITION_SIZE {
        let rc = check_trade_common(input);
        if rc != 0 {
            return rc;
        }
        let ix_tag = r64(input, TRADE_IX_TAG);
        if ix_tag == TAG_BUY {
            handle_buy(input)
        } else if ix_tag == TAG_SELL {
            handle_sell(input)
        } else {
            fail(ERR_NO_MATCH)
        }
    } else if acc1_len == 0 {
        handle_claim_fees(input)
    } else {
        fail(ERR_NO_MATCH)
    }
}
