//! Phoenix Rise's own margin math, one case per input line, at the commit pinned in Cargo.toml.
//!
//! margin   size mark tick_size leverage                -> initial margin
//! health   collateral size mark tick_size leverage bps -> maintenance margin, risk tier
//! bid      size limit mark tick_size leverage bps      -> margin for one bid and no position
//! leverage size_1 max_1 size_2 max_2 size              -> leverage between two tiers
//!
//! Every position is priced long and short, and the two must agree. `panic` is an overflow.
use phoenix_rise_math::limit_order_state::{LimitOrderMarginState, LimitOrderSummary};
use phoenix_rise_math::quantities::*;
use phoenix_rise_math::risk::RiskAction;
use phoenix_rise_math::trader_position::TraderPosition;
use phoenix_rise_math::{
    initial_margin_for_asset, position_backstop_margin, position_cancel_margin, position_high_risk_margin,
    position_maintenance_margin, LeverageTier, LeverageTiers, Margin, PerpAssetMetadata, Side,
};
use std::io::{self, BufRead, BufWriter, Write};
use std::panic::catch_unwind;

fn tiers(rows: [(u64, u64); 4], discount: u64) -> LeverageTiers {
    LeverageTiers::new(rows.map(|(size, max)| LeverageTier {
        upper_bound_size: BaseLots::new(size),
        max_leverage: Constant::new(max),
        limit_order_risk_factor: BasisPoints::new(discount),
    }))
    .expect("valid tiers")
}

/// One market whose leverage and order discount are the same at every size.
fn market(mark: u64, tick_size: u64, leverage: u64, bps: u64, discount: u64) -> PerpAssetMetadata {
    let top = u32::MAX as u64;
    let b = bps as u16;
    PerpAssetMetadata::new(
        "TEST".into(), 0, 0, Ticks::new(mark), QuoteLotsPerBaseLotPerTick::new(tick_size),
        tiers([(top, leverage), (top + 1, leverage), (top + 2, leverage), (top + 3, leverage)], discount),
        // Liquidation, backstop and high-risk lines in falling order, and the cancel line above them.
        [b, (bps * 4 / 5) as u16, (bps * 3 / 5) as u16], b + (10_000 - b) / 10, 10_000, 10_000,
    )
}

fn initial(m: &PerpAssetMetadata, size: u64, orders: &LimitOrderMarginState) -> QuoteLots {
    let [long, short] = [size as i64, -(size as i64)].map(|lots| {
        let mut p = TraderPosition::new();
        p.base_lot_position = SignedBaseLots::new(lots);
        initial_margin_for_asset(m, &p, orders, RiskAction::View).expect("margin")
    });
    assert_eq!(long, short, "long and short differ");
    long
}

fn answer(kind: &str, v: &[u64]) -> String {
    let none = LimitOrderMarginState::default();
    match kind {
        "margin" => initial(&market(v[1], v[2], v[3], 5_000, 10_000), v[0], &none).to_string(),
        "health" => {
            let m = market(v[2], v[3], v[4], v[5], 10_000);
            let start = initial(&m, v[1], &none);
            let margin = Margin {
                initial_margin: start,
                at_risk_margin: start,
                cancel_margin: position_cancel_margin(&m, start).unwrap(),
                maintenance_margin: position_maintenance_margin(&m, start).unwrap(),
                backstop_requirement: position_backstop_margin(&m, start).unwrap(),
                high_risk_margin: position_high_risk_margin(&m, start).unwrap(),
                ..Margin::default()
            };
            let held = SignedQuoteLots::new(i64::try_from(v[0]).expect("collateral fits i64"));
            format!("{} {:?}", margin.maintenance_margin, margin.risk_tier(held).unwrap())
        }
        "bid" => {
            let order = LimitOrderSummary {
                side: Side::Bid, price_in_ticks: Ticks::new(v[1]), base_lots_remaining: BaseLots::new(v[0]),
                reduce_only: false,
            };
            let orders = LimitOrderMarginState::from_orders([order], SignedBaseLots::ZERO);
            initial(&market(v[2], v[3], v[4], 5_000, v[5]), 0, &orders).to_string()
        }
        "leverage" => tiers([(v[0], v[1]), (v[2], v[3]), (v[2] + 1, v[3]), (v[2] + 2, v[3])], 10_000)
            .get_leverage_constant(BaseLots::new(v[4]))
            .to_string(),
        _ => panic!("unknown question"),
    }
}

fn main() -> io::Result<()> {
    std::panic::set_hook(Box::new(|_| {}));
    let mut out = BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let (kind, rest) = line.split_once(' ').expect("a question");
        let words: Vec<u64> = rest.split(' ').map(|w| w.parse().expect("u64")).collect();
        writeln!(out, "{}", catch_unwind(|| answer(kind, &words)).unwrap_or("panic".into()))?;
    }
    Ok(())
}
