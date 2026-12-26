// SPDX-License-Identifier: Apache-2.0
// Reference for the comparison. `commission_split_preserve_lamports`, its two constants and its unit
// test are copied from Agave, Copyright Anza Technology and the Agave contributors, Apache License 2.0:
//   https://github.com/anza-xyz/agave/blob/f38fae587587ac14bff370ee8dd7155e4ebfa56b/runtime/src/inflation_rewards/mod.rs
//   lines 20-22, 285-308 and 1056-1141
//   sha256 of the upstream file: 62a87cba91240c71e80e99e0aed3a76f3d2f4c3dd3bc7436f74ecb0f5ba20f2f
// Changes: the `#[cfg_attr(..., qualifiers(...))]` line is dropped, `pub(crate)` became `pub` on the
// constants, and the function is `pub`. The body is unchanged.

/// Maximum commission, in basis points.
pub const MAX_BPS: u16 = 10_000;
/// Maximum commission, in basis points, expressed as a u128
pub const MAX_BPS_U128: u128 = MAX_BPS as u128;

/// returns commission split as (voter_portion, staker_portion, was_split) tuple,
/// assigning any fractional-lamport remainder to the voter so no lamports are lost.
pub fn commission_split_preserve_lamports(commission_bps: u16, on: u64) -> (u64, u64, bool) {
    match commission_bps.min(MAX_BPS) {
        0 => (0, on, false),
        MAX_BPS => (on, 0, false),
        split => {
            let staker_bps = MAX_BPS
                .checked_sub(split)
                .expect("commission cannot be greater than MAX_BPS");
            let staker_rewards = u128::from(on)
                .checked_mul(u128::from(staker_bps))
                .expect("multiplication of a u64 and u16 should not overflow")
                / MAX_BPS_U128;
            let staker_rewards = staker_rewards as u64;
            let voter_rewards = on
                .checked_sub(staker_rewards)
                .expect("staker rewards cannot exceed total rewards");

            (voter_rewards, staker_rewards, true)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_commission_split_preserve_lamports_bps() {
        // 0% commission
        assert_eq!(commission_split_preserve_lamports(0, 1), (0, 1, false));
        assert_eq!(commission_split_preserve_lamports(0, 10), (0, 10, false));
        assert_eq!(commission_split_preserve_lamports(0, 100), (0, 100, false));
        assert_eq!(
            commission_split_preserve_lamports(0, u64::MAX),
            (0, u64::MAX, false)
        );

        // 100% commission (10,000 bps)
        assert_eq!(commission_split_preserve_lamports(10_000, 1), (1, 0, false));
        assert_eq!(
            commission_split_preserve_lamports(10_000, 10),
            (10, 0, false)
        );
        assert_eq!(
            commission_split_preserve_lamports(10_000, 100),
            (100, 0, false)
        );
        assert_eq!(
            commission_split_preserve_lamports(10_000, u64::MAX),
            (u64::MAX, 0, false)
        );

        // Values > 10,000 bps are capped at 100%
        assert_eq!(
            commission_split_preserve_lamports(u16::MAX, 1),
            (1, 0, false)
        );
        assert_eq!(
            commission_split_preserve_lamports(u16::MAX, u64::MAX),
            (u64::MAX, 0, false)
        );

        // Remainder lamports go to the voter.
        assert_eq!(commission_split_preserve_lamports(9_900, 1), (1, 0, true));
        assert_eq!(commission_split_preserve_lamports(9_900, 10), (10, 0, true));
        assert_eq!(
            commission_split_preserve_lamports(9_900, 100),
            (99, 1, true)
        );
        assert_eq!(
            commission_split_preserve_lamports(9_900, 1_000),
            (990, 10, true)
        );

        assert_eq!(commission_split_preserve_lamports(100, 1), (1, 0, true));
        assert_eq!(commission_split_preserve_lamports(100, 10), (1, 9, true));
        assert_eq!(commission_split_preserve_lamports(100, 100), (1, 99, true));
        assert_eq!(
            commission_split_preserve_lamports(100, 1_000),
            (10, 990, true)
        );

        assert_eq!(commission_split_preserve_lamports(5_000, 1), (1, 0, true));
        assert_eq!(commission_split_preserve_lamports(5_000, 10), (5, 5, true));
        assert_eq!(
            commission_split_preserve_lamports(5_000, 100),
            (50, 50, true)
        );

        assert_eq!(commission_split_preserve_lamports(1_234, 1), (1, 0, true));
        assert_eq!(commission_split_preserve_lamports(1_234, 10), (2, 8, true));
        assert_eq!(
            commission_split_preserve_lamports(1_234, 1_000),
            (124, 876, true)
        );
        assert_eq!(
            commission_split_preserve_lamports(1_234, 10_000),
            (1_234, 8_766, true)
        );

        assert_eq!(commission_split_preserve_lamports(3_333, 1), (1, 0, true));
        assert_eq!(commission_split_preserve_lamports(3_333, 10), (4, 6, true));
        assert_eq!(
            commission_split_preserve_lamports(3_333, 1_000),
            (334, 666, true)
        );
        assert_eq!(
            commission_split_preserve_lamports(3_333, 10_000),
            (3_333, 6_667, true)
        );
    }
}
