//! Replays the Crust-built x402 release program with real SPL Token transfers.
//!
//! ```text
//! x402-release --elf release.so                       LiteSVM
//! x402-release --elf release.so --validator PATH      local Agave validator
//! x402-release --request                              accounts for the TypeScript client
//! x402-release --compare ts.json                      Rust and TypeScript parity
//! ```
//!
//! No wallet, no public RPC. Prints one JSON report and exits nonzero on failure.

mod chain;
mod fixture;

use std::path::PathBuf;

use chain::{custom_error, Agave, Chain, Lite, Outcome};
use fixture::{build, cases, token_amount, Change, Fixture};
use serde_json::{json, Value};
use solana_address::Address;

fn snapshot(chain: &mut dyn Chain, fixture: &Fixture) -> Result<Vec<Vec<u8>>, String> {
    fixture.accounts.iter().map(|(address, _)| chain.data(address)).collect()
}

fn balances(chain: &mut dyn Chain, at: &[Address; 3]) -> Result<[u64; 3], String> {
    let mut out = [0; 3];
    for (slot, address) in out.iter_mut().zip(at) {
        *slot = token_amount(&chain.data(address)?);
    }
    Ok(out)
}

/// Accepted: exact payouts, and only the documented state bytes change.
fn check_accepted(chain: &mut dyn Chain, f: &Fixture, before: &[Vec<u8>], held: u64) -> Result<(), String> {
    let (recipient, fee) = f.payouts;
    if balances(chain, &f.balances)? != [held - recipient - fee, recipient, fee] {
        return Err("payouts are not exact".into());
    }
    let after = snapshot(chain, f)?;
    let mut escrow = before[0].clone();
    escrow[186] = 1; // status: released
    escrow[203..211].copy_from_slice(&after[0][203..211]); // released_at, checked below
    let mut nonce = before[2].clone();
    nonce[48] = 1; // used
    if after[0] != escrow || after[1] != before[1] || after[2] != nonce || after[3..5] != before[3..5] {
        return Err("unexpected state bytes".into());
    }
    if u64::from_le_bytes(after[0][203..211].try_into().unwrap()) < 1_700_000_000 {
        return Err("released_at was not set from the clock".into());
    }
    Ok(())
}

fn replay(chain: &mut dyn Chain) -> Result<(bool, Vec<Value>), String> {
    let mut rows = Vec::new();
    let mut all = true;
    let mut record = |name: &str, outcome: &Outcome, want: Option<u32>, problem: Option<String>| {
        let code = outcome.as_ref().err().and_then(|text| custom_error(text));
        let agreed = match want {
            None => outcome.is_ok(),
            Some(expected) => code == Some(expected),
        };
        let passed = agreed && problem.is_none();
        all &= passed;
        rows.push(json!({
            "case": name, "passed": passed, "accepted": outcome.is_ok(), "error_code": code,
            "expected_error": want, "compute_units": outcome.as_ref().ok(),
            "runtime_error": outcome.as_ref().err(), "problem": problem,
        }));
    };
    for (index, case) in cases().iter().enumerate() {
        let f = build(index as u8, case.change);
        let signer = f.caller_signs.then_some(&f.caller);
        let before = snapshot(chain, &f)?;
        let held = balances(chain, &f.balances)?[0];
        let outcome = chain.send(&f.instruction, signer)?;
        let problem = if outcome.is_ok() {
            check_accepted(chain, &f, &before, held).err()
        } else {
            (snapshot(chain, &f)? != before).then(|| "a rejection changed account data".to_string())
        };
        record(case.name, &outcome, case.error, problem);
        if case.change == Change::None {
            let settled = snapshot(chain, &f)?;
            let again = chain.send(&f.instruction, signer)?;
            let problem = (snapshot(chain, &f)? != settled).then(|| "the repeat changed account data".to_string());
            record("the same release repeated", &again, Some(6000), problem);
        }
    }
    Ok((all, rows))
}

fn request() -> Value {
    let f = build(0, Change::None);
    let at = |i: usize| f.instruction.accounts[i].pubkey.to_string();
    json!({
        "programId": f.instruction.program_id.to_string(),
        "accounts": {
            "escrow": at(0), "escrowToken": at(1), "recipientToken": at(2), "treasuryToken": at(3),
            "caller": at(4), "settlementState": at(5), "settledNonce": at(6), "tokenProgram": at(7),
        },
        "signatureHash": f.instruction.data[8..].to_vec(),
    })
}

fn compare(path: &str) -> Result<Value, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let typescript: Value = serde_json::from_str(&text).map_err(|e| format!("{path}: {e}"))?;
    let f = build(0, Change::None);
    let rust = json!({
        "programId": f.instruction.program_id.to_string(),
        "accounts": f.instruction.accounts.iter().map(|m| json!({
            "address": m.pubkey.to_string(), "isSigner": m.is_signer, "isWritable": m.is_writable,
        })).collect::<Vec<_>>(),
        "data": f.instruction.data,
    });
    let hex: String = f.instruction.data.iter().map(|b| format!("{b:02x}")).collect();
    Ok(json!({
        "passed": rust == typescript, "instruction_bytes": f.instruction.data.len(),
        "accounts": f.instruction.accounts.len(), "data_hex": hex,
    }))
}

fn run() -> Result<Value, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let value = |flag: &str| args.iter().position(|a| a == flag).and_then(|i| args.get(i + 1)).cloned();
    if args.iter().any(|a| a == "--request") {
        return Ok(request());
    }
    if let Some(path) = value("--compare") {
        return compare(&path);
    }
    let elf_path = PathBuf::from(value("--elf").ok_or("--elf is required")?);
    let elf = std::fs::read(&elf_path).map_err(|e| format!("{}: {e}", elf_path.display()))?;
    let mut accounts = Vec::new();
    for (index, case) in cases().iter().enumerate() {
        for (address, account) in build(index as u8, case.change).accounts {
            if !accounts.iter().any(|(known, _)| *known == address) {
                accounts.push((address, account));
            }
        }
    }
    let mut chain: Box<dyn Chain> = match value("--validator") {
        None => Box::new(Lite::start(&elf, &accounts)?),
        Some(path) => {
            let work = std::env::temp_dir().join(format!("crust-x402-agave-{}", std::process::id()));
            Box::new(Agave::start(&PathBuf::from(path), &elf_path, &accounts, work)?)
        }
    };
    let (passed, rows) = replay(chain.as_mut())?;
    Ok(json!({ "runtime": chain.name(), "passed": passed, "cases": rows }))
}

fn main() {
    match run() {
        Ok(report) => {
            println!("{}", serde_json::to_string_pretty(&report).expect("report is JSON"));
            if report.get("passed") == Some(&Value::Bool(false)) {
                std::process::exit(1);
            }
        }
        Err(message) => {
            eprintln!("x402-release: {message}");
            std::process::exit(2);
        }
    }
}
