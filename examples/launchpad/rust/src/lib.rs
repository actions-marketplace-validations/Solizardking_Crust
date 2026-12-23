//! Comparison only. `buy`, `sell` and `claim_fees` from `../launchpad.crust`, written in Rust with
//! Pinocchio, the lightest common Rust framework. Same accounts, instruction data, checks and results,
//! so `native/launchpad_replay.py` can run both on the same trades. Unaudited, and nothing here is proved.
#![no_std]

use pinocchio::{
    account_info::AccountInfo, no_allocator, program_entrypoint, program_error::ProgramError,
    pubkey::Pubkey, ProgramResult,
};

program_entrypoint!(process, 4);
no_allocator!();

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}

const VIRTUAL_SOL: u64 = 30_000_000_000;
const VIRTUAL_TOKENS: u64 = 73_000_000_000_000;
const TOTAL_SUPPLY: u64 = 1_000_000_000_000_000;
const MIGRATION_FEE: u64 = 6_000_000_000;
const LEAST_LIQUIDITY: u64 = 100_000_000;

const BUY: [u8; 8] = *include_bytes!("tags/buy.bin");
const SELL: [u8; 8] = *include_bytes!("tags/sell.bin");
const CLAIM: [u8; 8] = *include_bytes!("tags/claim_fees.bin");
const CURVE: [u8; 8] = *include_bytes!("tags/Curve.bin");
const POSITION: [u8; 8] = *include_bytes!("tags/Position.bin");

#[repr(C)]
struct Curve {
    tag: [u8; 8],
    creator: Pubkey,
    fee_wallet: Pubkey,
    protocol: Pubkey,
    mint: Pubkey,
    vault: Pubkey,
    pool: Pubkey,
    agent_key: Pubkey,
    sol: u64,
    coins: u64,
    target: u64,
    creator_fees: u64,
    protocol_fees: u64,
    stage: u64,
    locked: u64,
    epoch: u64,
}

#[repr(C)]
struct Position {
    tag: [u8; 8],
    curve: Pubkey,
    owner: Pubkey,
    coins: u64,
}

const RESERVE: u64 = (128 + core::mem::size_of::<Curve>() as u64) * 6960;
const ACCOUNT: ProgramError = ProgramError::Custom(1);
const MATH: ProgramError = ProgramError::Custom(2);
const FUNDS: ProgramError = ProgramError::Custom(4);

#[inline(always)]
fn ensure(ok: bool, code: u32) -> ProgramResult {
    if ok { Ok(()) } else { Err(ProgramError::Custom(code)) }
}

/// Checks the owner, size and tag, and that the account is writable.
#[inline(always)]
fn load<'a, T>(a: &'a AccountInfo, id: &Pubkey, tag: &[u8; 8]) -> Result<&'a mut T, ProgramError> {
    if !a.is_writable() || a.data_len() != core::mem::size_of::<T>() || !a.is_owned_by(id) {
        return Err(ACCOUNT);
    }
    // SAFETY: the size was checked, account data is 8-byte aligned, both types are plain bytes, and the
    // runtime passes duplicate accounts as the same pointer, which `process` refuses.
    let data = unsafe { a.borrow_mut_data_unchecked() };
    if data[..8] != *tag {
        return Err(ACCOUNT);
    }
    Ok(unsafe { &mut *(data.as_mut_ptr() as *mut T) })
}

#[inline(always)]
fn add(a: u64, b: u64) -> Result<u64, ProgramError> {
    a.checked_add(b).ok_or(MATH)
}

#[inline(always)]
fn sub(a: u64, b: u64) -> Result<u64, ProgramError> {
    a.checked_sub(b).ok_or(MATH)
}

#[cfg(not(feature = "tuned-division"))]
#[inline(always)]
fn muldiv(a: u64, b: u64, c: u64) -> Result<u64, ProgramError> {
    if c == 0 {
        return Err(MATH);
    }
    u64::try_from(a as u128 * b as u128 / c as u128).map_err(|_| MATH)
}

/// Knuth's algorithm D with 32-bit digits: two 64-bit divisions instead of a software u128 one.
#[cfg(feature = "tuned-division")]
#[inline(always)]
fn muldiv(a: u64, b: u64, c: u64) -> Result<u64, ProgramError> {
    let n = a as u128 * b as u128;
    let (hi, lo) = ((n >> 64) as u64, n as u64);
    if hi >= c {
        return Err(MATH);
    }
    if hi == 0 {
        return Ok(lo / c);
    }
    let s = c.leading_zeros();
    let d = c << s;
    let (d1, d0) = (d >> 32, d & 0xffff_ffff);
    let n32 = if s == 0 { hi } else { hi << s | lo >> (64 - s) };
    let n10 = lo << s;
    let (n1, n0) = (n10 >> 32, n10 & 0xffff_ffff);
    #[inline(always)]
    fn digit(top: u64, next: u64, d1: u64, d0: u64) -> u64 {
        let (mut q, mut r) = (top / d1, top % d1);
        while q >> 32 != 0 || q * d0 > (r << 32 | next) {
            q -= 1;
            r += d1;
            if r >> 32 != 0 {
                break;
            }
        }
        q
    }
    let q1 = digit(n32, n1, d1, d0);
    let rest = (n32 << 32 | n1).wrapping_sub(q1.wrapping_mul(d));
    let q0 = digit(rest, n0, d1, d0);
    Ok(q1 << 32 | q0)
}

/// One position trades on one open curve. Returns both accounts and the two values of the instruction.
#[inline(always)]
fn trade<'a>(id: &Pubkey, accounts: &'a [AccountInfo], data: &[u8]) -> Result<(&'a mut Curve, &'a mut Position, u64, u64), ProgramError> {
    let [curve_info, position_info, who] = accounts else {
        return Err(ProgramError::Custom(3));
    };
    if data.len() != 24 {
        return Err(ProgramError::Custom(3));
    }
    if !who.is_signer() || who.data_len() != 0 {
        return Err(ACCOUNT);
    }
    let curve: &mut Curve = load(curve_info, id, &CURVE)?;
    let position: &mut Position = load(position_info, id, &POSITION)?;
    ensure(curve.stage == 0, 6000)?;
    ensure(position.curve == *curve_info.key(), 6001)?;
    ensure(position.owner == *who.key(), 6002)?;
    // SAFETY: the length was checked above.
    let (amount, minimum) = unsafe {
        ((data.as_ptr().add(8) as *const u64).read_unaligned(), (data.as_ptr().add(16) as *const u64).read_unaligned())
    };
    Ok((curve, position, amount, minimum))
}

#[inline(always)]
fn accrue(curve: &mut Curve, gross: u64) -> ProgramResult {
    let (total, creator) = (gross / 100, gross / 200);
    curve.creator_fees = add(curve.creator_fees, creator)?;
    curve.protocol_fees = add(curve.protocol_fees, total - creator)?;
    Ok(())
}

#[inline(always)]
fn buy(id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let (curve, position, paid, minimum) = trade(id, accounts, data)?;
    let net = paid - paid / 100;
    let out = muldiv(net, add(VIRTUAL_TOKENS, curve.coins)?, add(add(VIRTUAL_SOL, curve.sol)?, net)?)?;
    ensure(out > 0 && out >= minimum && out < curve.coins, 6003)?;
    let owed = add(add(add(curve.sol, curve.creator_fees)?, curve.protocol_fees)?, paid)?;
    ensure(accounts[0].lamports().saturating_sub(RESERVE) >= owed, 6004)?;
    curve.sol = add(curve.sol, net)?;
    curve.coins -= out;
    accrue(curve, paid)?;
    position.coins = add(position.coins, out)?;
    if curve.sol >= curve.target {
        ensure(curve.sol >= MIGRATION_FEE + LEAST_LIQUIDITY, 6005)?;
        let pooled = muldiv(curve.sol - MIGRATION_FEE, add(VIRTUAL_TOKENS, curve.coins)?, add(VIRTUAL_SOL, curve.sol)?)?;
        ensure(pooled > 0 && pooled <= curve.coins, 6005)?;
        curve.stage = 1;
    }
    Ok(())
}

#[inline(always)]
fn pay(from: &AccountInfo, to: &AccountInfo, amount: u64) -> ProgramResult {
    // SAFETY: no other borrow of these balances is alive, and the two accounts differ.
    let (a, b) = unsafe { (from.borrow_mut_lamports_unchecked(), to.borrow_mut_lamports_unchecked()) };
    if a.saturating_sub(RESERVE) < amount {
        return Err(FUNDS);
    }
    *a -= amount;
    *b = add(*b, amount)?;
    Ok(())
}

#[inline(always)]
fn sell(id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let (curve, position, amount, minimum) = trade(id, accounts, data)?;
    if !accounts[2].is_writable() || !accounts[2].is_owned_by(&[0; 32]) {
        return Err(ACCOUNT);
    }
    let gross = muldiv(add(VIRTUAL_SOL, curve.sol)?, amount, add(add(VIRTUAL_TOKENS, curve.coins)?, amount)?)?;
    ensure(gross <= curve.sol, 6006)?;
    ensure(amount <= sub(TOTAL_SUPPLY, curve.coins)?, 6007)?;
    let pays = gross - gross / 100;
    ensure(pays > 0 && pays >= minimum, 6008)?;
    position.coins = sub(position.coins, amount)?;
    curve.sol -= gross;
    curve.coins += amount;
    accrue(curve, gross)?;
    pay(&accounts[0], &accounts[2], pays)
}

#[inline(always)]
fn claim_fees(id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let [curve_info, fee_wallet, protocol] = accounts else {
        return Err(ProgramError::Custom(3));
    };
    if data.len() != 8 {
        return Err(ProgramError::Custom(3));
    }
    if !fee_wallet.is_writable() || !protocol.is_writable() || fee_wallet.data_len() != 0 || protocol.data_len() != 0 {
        return Err(ACCOUNT);
    }
    let curve: &mut Curve = load(curve_info, id, &CURVE)?;
    ensure(*fee_wallet.key() == curve.fee_wallet, 6009)?;
    ensure(*protocol.key() == curve.protocol, 6010)?;
    let (creator_due, protocol_due) = (curve.creator_fees, curve.protocol_fees);
    ensure(add(creator_due, protocol_due)? > 0, 6011)?;
    curve.creator_fees = 0;
    curve.protocol_fees = 0;
    pay(curve_info, fee_wallet, creator_due)?;
    pay(curve_info, protocol, protocol_due)
}

fn process(id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    // Like Crust, take each account once: the references above rely on it.
    for (i, a) in accounts.iter().enumerate() {
        for b in &accounts[..i] {
            if core::ptr::eq(a.key(), b.key()) {
                return Err(ProgramError::Custom(3));
            }
        }
    }
    if data.len() < 8 {
        return Err(ProgramError::Custom(3));
    }
    // SAFETY: the length was checked above.
    let tag = unsafe { *(data.as_ptr() as *const [u8; 8]) };
    if tag == BUY {
        buy(id, accounts, data)
    } else if tag == SELL {
        sell(id, accounts, data)
    } else if tag == CLAIM {
        claim_fees(id, accounts, data)
    } else {
        Err(ProgramError::Custom(3))
    }
}
