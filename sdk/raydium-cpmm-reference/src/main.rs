//! Raydium cp-swap's own exact-in curve, one case per input line.
//!
//! `CurveCalculator::swap_base_input` is called from Raydium's crate at the commit pinned in
//! Cargo.toml. The checks after it are private to the `swap_base_input` instruction, so they are
//! repeated here in the instruction's order, for a mint without a transfer fee:
//! a missing result is ZeroTradingTokens, the output must be above zero, then at least the minimum.
//!
//! In:  x y gross trade_rate creator_rate protocol_rate fund_rate creator_on_input minimum
//! Out: ok output trade_fee protocol_fee fund_fee creator_fee new_input_vault new_output_vault
//!      or: err no-result | err zero-output | err slippage | err panic
use raydium_cp_swap::curve::CurveCalculator;
use std::io::{self, BufRead, BufWriter, Write};
use std::panic::catch_unwind;

fn quote(v: &[u64]) -> String {
    let (x, y, gross, minimum) = (v[0], v[1], v[2], v[8]);
    let result = catch_unwind(|| {
        CurveCalculator::swap_base_input(
            gross.into(), x.into(), y.into(), v[3], v[4], v[5], v[6], v[7] == 1,
        )
        .map(|r| {
            let out = u64::try_from(r.output_amount).unwrap();
            (out, r)
        })
    });
    match result {
        Err(_) => "err panic".into(),
        Ok(None) => "err no-result".into(),
        Ok(Some((0, _))) => "err zero-output".into(),
        Ok(Some((out, _))) if out < minimum => "err slippage".into(),
        Ok(Some((out, r))) => format!(
            "ok {out} {} {} {} {} {} {}",
            r.trade_fee, r.protocol_fee, r.fund_fee, r.creator_fee,
            r.new_input_vault_amount, r.new_output_vault_amount
        ),
    }
}

fn main() -> io::Result<()> {
    std::panic::set_hook(Box::new(|_| {}));
    let mut out = BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let words: Vec<u64> = line.split_whitespace().map(|w| w.parse().expect("u64")).collect();
        assert!(words.len() == 9 && words[7] <= 1, "expected nine words: {line}");
        writeln!(out, "{}", quote(&words))?;
    }
    Ok(())
}
