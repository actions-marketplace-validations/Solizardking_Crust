//! Independent reference ledger for Lever `settle_position`.
//!
//! This file is written from the settlement specification, not copied from the
//! Anchor program's `math.rs`. It uses unsigned magnitude arithmetic and
//! literal basis-point denominators:
//!
//! * `M = floor(C * 1000 * abs(exit - entry) / entry)`
//! * favorable (`Up` with `exit >= entry`, `Down` with `exit <= entry`):
//!   * `G = min(M, 5 * C)`
//!   * `F = floor(G * 1000 / 10000)`
//!   * `Q = floor(F * 2000 / 10000)`
//!   * `LP = F - Q`
//!   * `P = C + G - F`
//!   * `L = 0`
//! * unfavorable:
//!   * `G = 0`, `F = 0`, `Q = 0`, `LP = 0`
//!   * `L = min(M, C)`
//!   * `P = C - L`
//!
//! The ledger then applies the settlement's token movements and state
//! counters. It has no oracle, clock, signer, token program or scheduler: it
//! only computes what the settlement must do once those inputs are fixed.

use serde::{Deserialize, Serialize};

pub const BPS: u128 = 10_000;
pub const LEVERAGE: u64 = 1_000;
pub const MAX_GROSS_PROFIT_MULTIPLIER: u64 = 5;
pub const PROFIT_FEE_BPS: u64 = 1_000;
pub const PROTOCOL_FEE_SHARE_BPS: u64 = 2_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Direction {
    Up,
    Down,
}

impl Direction {
    pub fn code(self) -> u8 {
        match self {
            Direction::Up => 0,
            Direction::Down => 1,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Direction::Up => "up",
            Direction::Down => "down",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Won,
    Lost,
    Breakeven,
    Refunded,
}

impl Outcome {
    pub fn code(self) -> u8 {
        match self {
            Outcome::Won => 0,
            Outcome::Lost => 1,
            Outcome::Breakeven => 2,
            Outcome::Refunded => 3,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Settlement {
    pub user_payout: u64,
    pub protocol_fee: u64,
    pub lp_fee: u64,
    pub gross_profit: u64,
    pub loss: u64,
    pub outcome: Outcome,
}

/// The independent fixed-rate settlement calculation.
pub fn calculate_settlement(
    collateral: u64,
    entry_price: i64,
    exit_price: i64,
    direction: Direction,
) -> Settlement {
    assert!(collateral > 0, "collateral must be positive");
    assert!(entry_price > 0, "entry price must be positive");
    assert!(exit_price > 0, "exit price must be positive");

    let favorable = match direction {
        Direction::Up => exit_price >= entry_price,
        Direction::Down => exit_price <= entry_price,
    };
    let distance = entry_price.abs_diff(exit_price) as u128;
    let magnitude = (collateral as u128) * (LEVERAGE as u128) * distance / (entry_price as u128);

    if favorable {
        let cap = (collateral as u128) * (MAX_GROSS_PROFIT_MULTIPLIER as u128);
        let gross_profit = magnitude.min(cap) as u64;
        let fee = (gross_profit as u128) * (PROFIT_FEE_BPS as u128) / BPS;
        let protocol_fee = fee * (PROTOCOL_FEE_SHARE_BPS as u128) / BPS;
        let fee = fee as u64;
        let protocol_fee = protocol_fee as u64;
        let user_payout = collateral + gross_profit - fee;
        Settlement {
            user_payout,
            protocol_fee,
            lp_fee: fee - protocol_fee,
            gross_profit,
            loss: 0,
            outcome: if gross_profit == 0 {
                Outcome::Breakeven
            } else {
                Outcome::Won
            },
        }
    } else {
        let loss = magnitude.min(collateral as u128) as u64;
        Settlement {
            user_payout: collateral - loss,
            protocol_fee: 0,
            lp_fee: 0,
            gross_profit: 0,
            loss,
            outcome: if loss == 0 {
                Outcome::Breakeven
            } else {
                Outcome::Lost
            },
        }
    }
}

/// Token balances and state counters that `settle_position` reads or writes.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct LedgerState {
    pub pool_token_amount: u64,
    pub escrow_token_amount: u64,
    pub user_token_amount: u64,
    pub fee_token_amount: u64,
    pub open_collateral: u64,
    pub active_positions: u32,
    pub open_positions: usize,
    pub next_position_nonce: u32,
    pub total_shares: u128,
    pub risk_epoch_equity: u64,
    pub market_id: u16,
    pub market_mode: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Destination {
    UserWallet,
    Escrow,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct PositionTerms {
    pub market_id: u16,
    pub nonce: u32,
    pub collateral: u64,
    pub entry_price: i64,
    pub exit_price: i64,
    pub direction: Direction,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ExpectedSettlement {
    pub settlement: Settlement,
    pub destination: Destination,
    pub initial: LedgerState,
    pub after: LedgerState,
}

/// Applies one `settle_position` call to the independent ledger.
pub fn apply_settlement(
    initial: &LedgerState,
    terms: &PositionTerms,
    destination: Destination,
) -> Result<ExpectedSettlement, String> {
    if initial.market_id != terms.market_id {
        return Err(format!(
            "ledger market {} does not match position market {}",
            initial.market_id, terms.market_id
        ));
    }
    let settlement = calculate_settlement(
        terms.collateral,
        terms.entry_price,
        terms.exit_price,
        terms.direction,
    );

    let accounting_rhs = terms
        .collateral
        .checked_add(settlement.gross_profit)
        .ok_or("accounting rhs overflow")?;
    let accounting_lhs = settlement
        .user_payout
        .checked_add(settlement.protocol_fee)
        .and_then(|v| v.checked_add(settlement.lp_fee))
        .and_then(|v| v.checked_add(settlement.loss))
        .ok_or("accounting lhs overflow")?;
    if accounting_lhs != accounting_rhs {
        return Err(format!(
            "settlement accounting identity failed: {accounting_lhs} != {accounting_rhs}"
        ));
    }

    let pool_outflow = settlement
        .user_payout
        .checked_add(settlement.protocol_fee)
        .ok_or("pool outflow overflow")?;
    let pool_after = initial
        .pool_token_amount
        .checked_sub(pool_outflow)
        .ok_or("pool cannot fund payout and protocol fee")?;
    let fees_after = initial
        .fee_token_amount
        .checked_add(settlement.protocol_fee)
        .ok_or("fee balance overflow")?;

    let (user_after, escrow_after) = match destination {
        Destination::UserWallet => (
            initial
                .user_token_amount
                .checked_add(settlement.user_payout)
                .ok_or("user balance overflow")?,
            initial.escrow_token_amount,
        ),
        Destination::Escrow => (
            initial.user_token_amount,
            initial
                .escrow_token_amount
                .checked_add(settlement.user_payout)
                .ok_or("escrow balance overflow")?,
        ),
    };

    let after = LedgerState {
        pool_token_amount: pool_after,
        escrow_token_amount: escrow_after,
        user_token_amount: user_after,
        fee_token_amount: fees_after,
        open_collateral: initial
            .open_collateral
            .checked_sub(terms.collateral)
            .ok_or("open collateral underflow")?,
        active_positions: initial
            .active_positions
            .checked_sub(1)
            .ok_or("active positions underflow")?,
        open_positions: initial
            .open_positions
            .checked_sub(1)
            .ok_or("open positions underflow")?,
        next_position_nonce: initial.next_position_nonce,
        total_shares: initial.total_shares,
        risk_epoch_equity: initial.risk_epoch_equity,
        market_id: initial.market_id,
        market_mode: initial.market_mode,
    };

    let tokens_before = [initial.pool_token_amount, initial.escrow_token_amount, initial.user_token_amount, initial.fee_token_amount]
        .into_iter()
        .try_fold(0u128, |acc, value| acc.checked_add(u128::from(value)))
        .ok_or("balance sum overflow")?;
    let tokens_after = [after.pool_token_amount, after.escrow_token_amount, after.user_token_amount, after.fee_token_amount]
        .into_iter()
        .try_fold(0u128, |acc, value| acc.checked_add(u128::from(value)))
        .ok_or("balance sum overflow")?;
    if tokens_before != tokens_after {
        return Err(format!(
            "token conservation failed: {tokens_before} != {tokens_after}"
        ));
    }

    Ok(ExpectedSettlement {
        settlement,
        destination,
        initial: initial.clone(),
        after,
    })
}

/// A repeat settlement on the already-closed position is an accepted no-op.
pub fn apply_repeat(closed: &LedgerState) -> LedgerState {
    closed.clone()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn terms(collateral: u64, entry_price: i64, exit_price: i64, direction: Direction) -> PositionTerms {
        PositionTerms {
            market_id: 1,
            nonce: 7,
            collateral,
            entry_price,
            exit_price,
            direction,
        }
    }

    #[test]
    fn reference_win_values_are_hand_checked() {
        let s = calculate_settlement(1_000_000, 100_000, 100_100, Direction::Up);
        assert_eq!(
            s,
            Settlement {
                user_payout: 1_900_000,
                protocol_fee: 20_000,
                lp_fee: 80_000,
                gross_profit: 1_000_000,
                loss: 0,
                outcome: Outcome::Won,
            }
        );
    }

    #[test]
    fn reference_capped_win_values_are_hand_checked() {
        let s = calculate_settlement(1_000_000, 100_000, 101_000, Direction::Up);
        assert_eq!(
            s,
            Settlement {
                user_payout: 5_500_000,
                protocol_fee: 100_000,
                lp_fee: 400_000,
                gross_profit: 5_000_000,
                loss: 0,
                outcome: Outcome::Won,
            }
        );
    }

    #[test]
    fn reference_loss_values_are_hand_checked() {
        let s = calculate_settlement(1_000_000, 100_000, 99_900, Direction::Up);
        assert_eq!(
            s,
            Settlement {
                user_payout: 0,
                protocol_fee: 0,
                lp_fee: 0,
                gross_profit: 0,
                loss: 1_000_000,
                outcome: Outcome::Lost,
            }
        );
    }

    #[test]
    fn reference_breakeven_values_are_hand_checked() {
        let s = calculate_settlement(1_000_000, 100_000, 100_000, Direction::Up);
        assert_eq!(
            s,
            Settlement {
                user_payout: 1_000_000,
                protocol_fee: 0,
                lp_fee: 0,
                gross_profit: 0,
                loss: 0,
                outcome: Outcome::Breakeven,
            }
        );
    }

    #[test]
    fn reference_escrow_scenario_rounds_fees_down_and_is_hand_checked() {
        let s = calculate_settlement(2_000_000, 100_000_000, 99_999_001, Direction::Down);
        // magnitude = floor(2_000_000 * 1000 * 999 / 100_000_000) = 19_980
        // fee = floor(19_980 / 10) = 1_998; protocol = floor(1_998 / 5) = 399
        assert_eq!(s.gross_profit, 19_980);
        assert_eq!(s.lp_fee, 1_599);
        assert_eq!(s.protocol_fee, 399);
        assert_eq!(s.user_payout, 2_017_982);
        assert_eq!(s.loss, 0);
        assert_eq!(s.outcome, Outcome::Won);
    }

    #[test]
    fn reference_ledger_applies_movements_and_counts_once() {
        let initial = LedgerState {
            pool_token_amount: 100_000_000_000,
            escrow_token_amount: 0,
            user_token_amount: 0,
            fee_token_amount: 0,
            open_collateral: 2_000_000,
            active_positions: 1,
            open_positions: 1,
            next_position_nonce: 8,
            total_shares: 100_000_000_000,
            risk_epoch_equity: 100_000_000_000,
            market_id: 1,
            market_mode: 0,
        };
        let expected = apply_settlement(
            &initial,
            &terms(2_000_000, 100_000_000, 99_999_001, Direction::Down),
            Destination::Escrow,
        )
        .unwrap();
        assert_eq!(expected.after.pool_token_amount, 99_997_981_619);
        assert_eq!(expected.after.escrow_token_amount, 2_017_982);
        assert_eq!(expected.after.fee_token_amount, 399);
        assert_eq!(expected.after.user_token_amount, 0);
        assert_eq!(expected.after.open_collateral, 0);
        assert_eq!(expected.after.active_positions, 0);
        assert_eq!(expected.after.open_positions, 0);
        assert_eq!(apply_repeat(&expected.after), expected.after);
    }
}
