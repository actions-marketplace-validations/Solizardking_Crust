//! A three-way payout as one transaction: the Crust check, then three Token-2022 transfers.
//!
//! The amounts come from `math.rs`, which is generated from Crust. The check program recomputes the
//! shares on chain, and Token-2022 recomputes each fee. If anything is refused, Solana undoes the
//! whole transaction, so no recipient is ever paid alone.
//!
//! The check program sees the amounts in its own instruction, not the transfers. `audit` confirms
//! that both carry the same numbers; call it on the final instructions, before signing.

use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use spl_token_2022_interface::extension::transfer_fee::instruction::transfer_checked_with_fee;
use spl_token_2022_interface::extension::transfer_fee::TransferFeeConfig;
use spl_token_2022_interface::extension::{BaseStateWithExtensions, ExtensionType, StateWithExtensions};
use spl_token_2022_interface::state::Mint;

use crate::math;

pub const TOKEN_2022: Address = spl_token_2022_interface::ID;

/// The one mint setup supported: a Token-2022 mint whose only extension is a transfer fee.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MintTerms {
    pub decimals: u8,
    pub fee_rate: u16,
    pub fee_cap: u64,
}

/// Reads the terms in force in `epoch`. Any other extension is refused, because some of them can
/// change or block a transfer (a hook, a permanent delegate, a pause).
pub fn read_mint(owner: &Address, data: &[u8], epoch: u64) -> Result<MintTerms, String> {
    if *owner != TOKEN_2022 {
        return Err("the mint does not belong to Token-2022".into());
    }
    let mint = StateWithExtensions::<Mint>::unpack(data).map_err(|e| format!("not a Token-2022 mint: {e}"))?;
    let extensions = mint.get_extension_types().map_err(|e| e.to_string())?;
    if extensions != [ExtensionType::TransferFeeConfig] {
        return Err(format!("unsupported mint extensions: {extensions:?}"));
    }
    let config = mint.get_extension::<TransferFeeConfig>().map_err(|e| e.to_string())?;
    let fee = config.get_epoch_fee(epoch);
    Ok(MintTerms {
        decimals: mint.base.decimals,
        fee_rate: fee.transfer_fee_basis_points.into(),
        fee_cap: fee.maximum_fee.into(),
    })
}

/// Exact amounts for one payout. `pay` leaves the payer; `fees` stays withheld by the mint.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Plan {
    pub total: u64,
    pub rates: [u64; 3],
    pub pay: [u64; 3],
    pub fees: [u64; 3],
}

pub fn plan(total: u64, rates: [u64; 3], mint: &MintTerms) -> Option<Plan> {
    if total == 0 || !math::rates_ok(rates[0], rates[1], rates[2])? {
        return None;
    }
    let (a, b) = (math::share(total, rates[0])?, math::share(total, rates[1])?);
    let pay = [a, b, math::last_share(total, a, b)?];
    let mut fees = [0; 3];
    for (fee, amount) in fees.iter_mut().zip(pay) {
        *fee = math::transfer_fee(amount, mint.fee_rate.into(), mint.fee_cap)?;
    }
    Some(Plan { total, rates, pay, fees })
}

#[derive(Clone, Copy, Debug)]
pub struct Accounts {
    pub check_program: Address,
    /// 48 bytes, owned by the check program. It holds the last checked total.
    pub check_state: Address,
    pub mint: Address,
    pub payer: Address,
    pub source: Address,
    pub recipients: [Address; 3],
}

fn check_words(plan: &Plan) -> Vec<u8> {
    let [ra, rb, rc] = plan.rates;
    let [a, b, c] = plan.pay;
    [plan.total, ra, rb, rc, a, b, c, 0, 0, 0].iter().flat_map(|w| w.to_le_bytes()).collect()
}

pub fn instructions(at: &Accounts, plan: &Plan, decimals: u8) -> Result<Vec<Instruction>, String> {
    let mut out = vec![Instruction {
        program_id: at.check_program,
        accounts: vec![AccountMeta::new(at.check_state, false)],
        data: check_words(plan),
    }];
    for i in 0..3 {
        out.push(
            transfer_checked_with_fee(
                &TOKEN_2022, &at.source, &at.mint, &at.recipients[i], &at.payer, &[], plan.pay[i], decimals, plan.fees[i],
            )
            .map_err(|e| e.to_string())?,
        );
    }
    Ok(out)
}

/// Confirms that a transaction is exactly this payout: the check, then the three planned transfers.
pub fn audit(instructions: &[Instruction], at: &Accounts, plan: &Plan, decimals: u8) -> Result<(), String> {
    if instructions == self::instructions(at, plan, decimals)?.as_slice() {
        Ok(())
    } else {
        Err("the instructions are not the planned payout".into())
    }
}
