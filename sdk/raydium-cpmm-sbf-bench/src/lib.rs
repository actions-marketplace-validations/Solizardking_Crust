#![no_std]

//! Minimal no_std sBPF harness for same-VM CU benchmarking against Crust's
//! `native/examples/raydium_exact_in.crust` ELF.
//!
//! Uses the exact same raw-entrypoint ABI as Crust's `sbpf-wide-expr`:
//! - 1 writable, program-owned 48-byte output account (data at input + 96)
//! - 80-byte instruction data at input + 10392 (length) and input + 10400 (10 x u64 LE)
//! - Writes the computed u64 output into the first 8 bytes of the account on success
//!   and returns 0; writes nothing and returns 1 on refusal.
//!
//! No Anchor, no solana-program, no allocator, no token-account deserialization.
//!
//! Two feature-gated kernels:
//! - `verbatim` (default): verbatim `Fees`, `ConstantProductCurve::swap_base_input_without_fees`,
//!   and `CurveCalculator::swap_base_input` from `raydium-io/raydium-cp-swap` at commit
//!   `3d69122790e97cd6aff24e8ba95940793773f58c`.
//! - `quote-only`: stripped Rust `u128` quote computing only `output_amount` (omitting
//!   `protocol_fee`, `fund_fee`, `split_creator_fee`, and post-swap vault accounting) to
//!   match Crust's quote-only scope.

use core::panic::PanicInfo;

#[panic_handler]
fn panic(_info: &PanicInfo) -> ! {
    loop {}
}

pub const FEE_RATE_DENOMINATOR_VALUE: u64 = 1_000_000;

fn ceil_div(token_amount: u128, fee_numerator: u128, fee_denominator: u128) -> Option<u128> {
    if fee_denominator == 0 {
        return None;
    }
    token_amount
        .checked_mul(u128::from(fee_numerator))?
        .checked_add(fee_denominator)?
        .checked_sub(1)?
        .checked_div(fee_denominator)
}

#[cfg(not(feature = "quote-only"))]
mod raydium_verbatim {
    //! Verbatim curve math from raydium-io/raydium-cp-swap @ 3d69122790e97cd6aff24e8ba95940793773f58c
    //! (programs/cp-swap/src/curve/{fees.rs, constant_product.rs, calculator.rs}).

    use super::{ceil_div, FEE_RATE_DENOMINATOR_VALUE};

    pub struct Fees;

    pub fn floor_div(
        token_amount: u128,
        fee_numerator: u128,
        fee_denominator: u128,
    ) -> Option<u128> {
        if fee_denominator == 0 {
            return None;
        }
        token_amount
            .checked_mul(fee_numerator)?
            .checked_div(fee_denominator)
    }

    impl Fees {
        pub fn trading_fee(amount: u128, trade_fee_rate: u64) -> Option<u128> {
            ceil_div(
                amount,
                u128::from(trade_fee_rate),
                u128::from(FEE_RATE_DENOMINATOR_VALUE),
            )
        }

        pub fn protocol_fee(amount: u128, protocol_fee_rate: u64) -> Option<u128> {
            floor_div(
                amount,
                u128::from(protocol_fee_rate),
                u128::from(FEE_RATE_DENOMINATOR_VALUE),
            )
        }

        pub fn fund_fee(amount: u128, fund_fee_rate: u64) -> Option<u128> {
            floor_div(
                amount,
                u128::from(fund_fee_rate),
                u128::from(FEE_RATE_DENOMINATOR_VALUE),
            )
        }

        pub fn creator_fee(amount: u128, creator_fee_rate: u64) -> Option<u128> {
            ceil_div(
                amount,
                u128::from(creator_fee_rate),
                u128::from(FEE_RATE_DENOMINATOR_VALUE),
            )
        }

        pub fn split_creator_fee(
            total_fee: u128,
            trade_fee_rate: u64,
            creator_fee_rate: u64,
        ) -> Option<u128> {
            floor_div(
                total_fee,
                u128::from(creator_fee_rate),
                u128::from(trade_fee_rate + creator_fee_rate),
            )
        }
    }

    pub struct ConstantProductCurve;

    impl ConstantProductCurve {
        pub fn swap_base_input_without_fees(
            input_amount: u128,
            input_vault_amount: u128,
            output_vault_amount: u128,
        ) -> u128 {
            let numerator = input_amount.checked_mul(output_vault_amount).unwrap();
            let denominator = input_vault_amount.checked_add(input_amount).unwrap();
            let output_amount = numerator.checked_div(denominator).unwrap();
            output_amount
        }
    }

    #[allow(dead_code)]
    pub struct SwapResult {
        pub new_input_vault_amount: u128,
        pub new_output_vault_amount: u128,
        pub input_amount: u128,
        pub output_amount: u128,
        pub trade_fee: u128,
        pub protocol_fee: u128,
        pub fund_fee: u128,
        pub creator_fee: u128,
    }

    pub struct CurveCalculator;

    impl CurveCalculator {
        pub fn swap_base_input(
            input_amount: u128,
            input_vault_amount: u128,
            output_vault_amount: u128,
            trade_fee_rate: u64,
            creator_fee_rate: u64,
            protocol_fee_rate: u64,
            fund_fee_rate: u64,
            is_creator_fee_on_input: bool,
        ) -> Option<SwapResult> {
            let mut creator_fee = 0;
            let trade_fee: u128;

            let input_amount_less_fees = if is_creator_fee_on_input {
                let total_fee =
                    Fees::trading_fee(input_amount, trade_fee_rate + creator_fee_rate)?;
                creator_fee =
                    Fees::split_creator_fee(total_fee, trade_fee_rate, creator_fee_rate)?;
                trade_fee = total_fee - creator_fee;
                input_amount.checked_sub(total_fee)?
            } else {
                trade_fee = Fees::trading_fee(input_amount, trade_fee_rate)?;
                input_amount.checked_sub(trade_fee)?
            };
            let protocol_fee = Fees::protocol_fee(trade_fee, protocol_fee_rate)?;
            let fund_fee = Fees::fund_fee(trade_fee, fund_fee_rate)?;

            let output_amount_swapped = ConstantProductCurve::swap_base_input_without_fees(
                input_amount_less_fees,
                input_vault_amount,
                output_vault_amount,
            );

            let output_amount = if is_creator_fee_on_input {
                output_amount_swapped
            } else {
                creator_fee = Fees::creator_fee(output_amount_swapped, creator_fee_rate)?;
                output_amount_swapped.checked_sub(creator_fee)?
            };

            Some(SwapResult {
                new_input_vault_amount: input_vault_amount.checked_add(input_amount_less_fees)?,
                new_output_vault_amount: output_vault_amount.checked_sub(output_amount_swapped)?,
                input_amount,
                output_amount,
                trade_fee,
                protocol_fee,
                fund_fee,
                creator_fee,
            })
        }
    }
}

#[cfg(feature = "quote-only")]
#[inline(always)]
fn quote_only(
    x: u64,
    y: u64,
    gross: u64,
    trade_rate: u64,
    creator_rate: u64,
    creator_on_input: bool,
) -> Option<u64> {
    let input_rate = if creator_on_input {
        let r = trade_rate + creator_rate;
        if r == 0 {
            return None;
        }
        r
    } else {
        trade_rate
    };
    let fee = ceil_div(
        u128::from(gross),
        u128::from(input_rate),
        u128::from(FEE_RATE_DENOMINATOR_VALUE),
    )?;
    let net = u128::from(gross).checked_sub(fee)?;
    let swapped = net.checked_mul(u128::from(y))? / (u128::from(x) + net);
    let out = if creator_on_input {
        swapped
    } else {
        let cfee = ceil_div(
            swapped,
            u128::from(creator_rate),
            u128::from(FEE_RATE_DENOMINATOR_VALUE),
        )?;
        swapped.checked_sub(cfee)?
    };
    u64::try_from(out).ok()
}

const IX: usize = 10392;
const OUT: usize = 96;

#[no_mangle]
pub unsafe extern "C" fn entrypoint(input: *mut u8) -> u64 {
    if *(input as *const u64) != 1 {
        return 1;
    }
    if *input.add(10) != 1 {
        return 1;
    }
    if *(input.add(88) as *const u64) != 48 {
        return 1;
    }
    if *(input.add(IX) as *const u64) != 80 {
        return 1;
    }
    let owner = input.add(48) as *const u64;
    let prog_id = input.add(IX + 88) as *const u64;
    if *owner != *prog_id
        || *owner.add(1) != *prog_id.add(1)
        || *owner.add(2) != *prog_id.add(2)
        || *owner.add(3) != *prog_id.add(3)
    {
        return 1;
    }

    let words = input.add(IX + 8) as *const u64;
    let x = *words;
    let y = *words.add(1);
    let gross = *words.add(2);
    let trade_rate = *words.add(3);
    let creator_rate = *words.add(4);
    let creator_on_input = *words.add(5);
    let minimum = *words.add(6);

    if creator_on_input > 1 || x == 0 || y == 0 || x.checked_add(gross).is_none() {
        return 1;
    }
    match trade_rate.checked_add(creator_rate) {
        Some(sum) if sum < FEE_RATE_DENOMINATOR_VALUE => {}
        _ => return 1,
    }

    let out: u64 = {
        #[cfg(feature = "quote-only")]
        {
            match quote_only(x, y, gross, trade_rate, creator_rate, creator_on_input == 1) {
                Some(v) => v,
                None => return 1,
            }
        }
        #[cfg(not(feature = "quote-only"))]
        {
            let protocol_rate = *words.add(7);
            let fund_rate = *words.add(8);
            match raydium_verbatim::CurveCalculator::swap_base_input(
                u128::from(gross),
                u128::from(x),
                u128::from(y),
                trade_rate,
                creator_rate,
                protocol_rate,
                fund_rate,
                creator_on_input == 1,
            ) {
                Some(res) => match u64::try_from(res.output_amount) {
                    Ok(v) => v,
                    Err(_) => return 1,
                },
                None => return 1,
            }
        }
    };

    if out == 0 || out < minimum {
        return 1;
    }

    *(input.add(OUT) as *mut u64) = out;
    0
}
