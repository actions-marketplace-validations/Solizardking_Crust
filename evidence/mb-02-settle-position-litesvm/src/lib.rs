//! Compiled-program LiteSVM test for the pinned Lever `settle_position`.
//!
//! The crate loads an externally built `leveraged_prediction.so` into LiteSVM,
//! creates only synthetic accounts, runs `settle_position` for each required
//! path, and compares every token balance and state counter with the
//! independent reference ledger in [`reference`].

pub mod harness;
pub mod reference;

pub use harness::{run_scenario, run_suite, scenarios, CaseReport, Scenario, SuiteReport};

#[cfg(test)]
mod tests {
    use super::*;
    use crate::reference::Outcome;
    use std::fs;

    fn elf() -> Vec<u8> {
        let path = std::env::var("LEVER_ELF")
            .expect("set LEVER_ELF to the compiled leveraged_prediction.so path");
        let bytes = fs::read(&path).unwrap_or_else(|error| panic!("read {path}: {error}"));
        assert!(
            bytes.len() > 4 && &bytes[..4] == b"\x7fELF",
            "LEVER_ELF is not an ELF file"
        );
        bytes
    }

    fn scenario(name: &str) -> Scenario {
        scenarios()
            .into_iter()
            .find(|scenario| scenario.name == name)
            .unwrap_or_else(|| panic!("missing scenario {name}"))
    }

    fn run(name: &str) -> CaseReport {
        let report = run_scenario(&elf(), &scenario(name)).unwrap_or_else(|error| panic!("{name}: {error}"));
        assert!(report.passed);
        assert_eq!(report.repeat_noop, true);
        assert_eq!(report.event_checked, true);
        report
    }

    #[test]
    fn scenario_list_has_all_five_required_paths() {
        let names: Vec<&str> = scenarios().iter().map(|scenario| scenario.name).collect();
        assert_eq!(
            names,
            vec!["win", "capped_win", "loss_no_payout", "breakeven", "escrow_path"]
        );
    }

    #[test]
    fn compiled_win_matches_reference_and_repeat_is_noop() {
        let report = run("win");
        assert_eq!(report.settlement.outcome, Outcome::Won);
        assert_eq!(report.settlement.gross_profit, 1_000_000);
        assert_eq!(report.settlement.user_payout, 1_900_000);
        assert_eq!(report.settlement.protocol_fee, 20_000);
        assert_eq!(report.settlement.lp_fee, 80_000);
        assert_eq!(report.settlement.loss, 0);
        assert_eq!(report.actual.pool_token_amount, 99_998_080_000);
        assert_eq!(report.actual.user_token_amount, 1_900_000);
        assert_eq!(report.actual.escrow_token_amount, 0);
        assert_eq!(report.actual.fee_token_amount, 20_000);
        assert_eq!(report.actual.open_collateral, 0);
        assert_eq!(report.actual.active_positions, 0);
        assert_eq!(report.actual.open_positions, 0);
        assert_eq!(report.actual.next_position_nonce, 8);
    }

    #[test]
    fn compiled_capped_win_matches_reference_and_repeat_is_noop() {
        let report = run("capped_win");
        assert_eq!(report.settlement.outcome, Outcome::Won);
        assert_eq!(report.settlement.gross_profit, 5_000_000);
        assert_eq!(report.settlement.user_payout, 5_500_000);
        assert_eq!(report.settlement.protocol_fee, 100_000);
        assert_eq!(report.settlement.lp_fee, 400_000);
        assert_eq!(report.settlement.loss, 0);
        assert_eq!(report.actual.pool_token_amount, 99_994_400_000);
        assert_eq!(report.actual.user_token_amount, 5_500_000);
        assert_eq!(report.actual.escrow_token_amount, 0);
        assert_eq!(report.actual.fee_token_amount, 100_000);
        assert_eq!(report.actual.open_collateral, 0);
        assert_eq!(report.actual.active_positions, 0);
        assert_eq!(report.actual.open_positions, 0);
        assert_eq!(report.actual.next_position_nonce, 8);
    }

    #[test]
    fn compiled_loss_no_payout_matches_reference_and_repeat_is_noop() {
        let report = run("loss_no_payout");
        assert_eq!(report.settlement.outcome, Outcome::Lost);
        assert_eq!(report.settlement.gross_profit, 0);
        assert_eq!(report.settlement.loss, 1_000_000);
        assert_eq!(report.settlement.user_payout, 0);
        assert_eq!(report.settlement.protocol_fee, 0);
        assert_eq!(report.settlement.lp_fee, 0);
        assert_eq!(report.actual.pool_token_amount, 100_000_000_000);
        assert_eq!(report.actual.user_token_amount, 0);
        assert_eq!(report.actual.escrow_token_amount, 0);
        assert_eq!(report.actual.fee_token_amount, 0);
        assert_eq!(report.actual.open_collateral, 0);
        assert_eq!(report.actual.active_positions, 0);
        assert_eq!(report.actual.open_positions, 0);
        assert_eq!(report.actual.next_position_nonce, 8);
    }

    #[test]
    fn compiled_breakeven_matches_reference_and_repeat_is_noop() {
        let report = run("breakeven");
        assert_eq!(report.settlement.outcome, Outcome::Breakeven);
        assert_eq!(report.settlement.gross_profit, 0);
        assert_eq!(report.settlement.loss, 0);
        assert_eq!(report.settlement.user_payout, 1_000_000);
        assert_eq!(report.settlement.protocol_fee, 0);
        assert_eq!(report.settlement.lp_fee, 0);
        assert_eq!(report.actual.pool_token_amount, 99_999_000_000);
        assert_eq!(report.actual.user_token_amount, 1_000_000);
        assert_eq!(report.actual.escrow_token_amount, 0);
        assert_eq!(report.actual.fee_token_amount, 0);
        assert_eq!(report.actual.open_collateral, 0);
        assert_eq!(report.actual.active_positions, 0);
        assert_eq!(report.actual.open_positions, 0);
        assert_eq!(report.actual.next_position_nonce, 8);
    }

    #[test]
    fn compiled_escrow_path_matches_reference_and_repeat_is_noop() {
        let report = run("escrow_path");
        assert_eq!(report.settlement.outcome, Outcome::Won);
        assert_eq!(report.settlement.gross_profit, 19_980);
        assert_eq!(report.settlement.user_payout, 2_017_982);
        assert_eq!(report.settlement.protocol_fee, 399);
        assert_eq!(report.settlement.lp_fee, 1_599);
        assert_eq!(report.settlement.loss, 0);
        assert_eq!(report.actual.pool_token_amount, 99_997_981_619);
        assert_eq!(report.actual.escrow_token_amount, 2_017_982);
        // The unusable user token account passed to the instruction is not credited.
        assert_eq!(report.actual.user_token_amount, 0);
        assert_eq!(report.actual.fee_token_amount, 399);
        assert_eq!(report.actual.open_collateral, 0);
        assert_eq!(report.actual.active_positions, 0);
        assert_eq!(report.actual.open_positions, 0);
        assert_eq!(report.actual.next_position_nonce, 8);
    }

    #[test]
    fn suite_report_contains_all_cases_with_elf_hash() {
        let bytes = elf();
        let report = run_suite(&bytes).unwrap();
        assert_eq!(report.cases.len(), 5);
        assert!(report.synthetic_only);
        assert!(report.sigverify_disabled);
        assert_eq!(report.elf_sha256.len(), 64);
        assert!(report.cases.iter().all(|case| case.passed));
    }
}
