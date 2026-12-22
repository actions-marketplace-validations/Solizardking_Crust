//! Replays the checked payout with real Token-2022 transfers.
//!
//! ```text
//! token-2022-payout --elf check.so                    LiteSVM
//! token-2022-payout --elf check.so --validator PATH   local Agave validator
//! token-2022-payout --math                            generated math, one call per input line
//! ```
//!
//! No wallet, no public RPC. Prints one JSON report and exits nonzero on failure.

mod chain;
mod math;
mod payout;

use std::io::{stdin, BufRead};
use std::path::PathBuf;

use chain::{failed_at, fee_payer, Agave, Chain, Lite};
use payout::{audit, instructions, plan, read_mint, Accounts, MintTerms, Plan, TOKEN_2022};
use serde_json::{json, Value};
use solana_address::Address;
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_system_interface::instruction::create_account;
use spl_token_2022_interface::extension::transfer_fee::instruction::{
    initialize_transfer_fee_config, withdraw_withheld_tokens_from_accounts,
};
use spl_token_2022_interface::extension::transfer_fee::{TransferFeeAmount, TransferFeeConfig};
use spl_token_2022_interface::extension::{BaseStateWithExtensions, ExtensionType, StateWithExtensions};
use spl_token_2022_interface::instruction::{
    freeze_account, initialize_account3, initialize_mint2, initialize_non_transferable_mint, mint_to,
};
use spl_token_2022_interface::state::{Account as TokenAccount, Mint};

const DECIMALS: u8 = 6;
const FEE_RATE: u16 = 100;
const FEE_CAP: u64 = 5_000_000;

/// Fixed test-only keys. They exist only inside the local runtime.
fn key(case: u8, role: u8) -> Keypair {
    let mut seed = [0x22; 32];
    (seed[0], seed[1]) = (case, role);
    Keypair::new_from_array(seed)
}

fn program() -> Address {
    key(255, 0).pubkey()
}

fn rent(space: usize) -> u64 {
    (128 + space as u64) * 6960
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Change {
    None,
    /// Added to the planned shares, in the check and in the transfers.
    Shares([i64; 3]),
    Rates([u64; 3]),
    ZeroTotal,
    SourceShort,
    Frozen(usize),
    OtherMint(usize),
    Fee(usize),
    WrongOwner,
    Decimals,
    ForeignState,
}

struct Case {
    name: &'static str,
    total: u64,
    rates: [u64; 3],
    change: Change,
    /// The instruction that refuses, and its error. Instruction 0 is the check; 1 to 3 are transfers.
    error: Option<(u32, u32)>,
}

fn cases() -> Vec<Case> {
    let half = [5000, 3000, 2000];
    let third = [3333, 3333, 3334];
    let ok = |name, total, rates| Case { name, total, rates, change: Change::None, error: None };
    let no = |name, change, at, code| Case { name, total: 1_000_001, rates: third, change, error: Some((at, code)) };
    vec![
        ok("even split", 1_000_000, half),
        ok("odd units go to the last recipient", 1_000_001, third),
        ok("fee reaches the mint's cap", 2_000_000_000, half),
        ok("one unit", 1, third),
        ok("one recipient takes everything", 777, [10_000, 0, 0]),
        ok("the whole u64 range", u64::MAX, third),
        no("check: first share one unit high", Change::Shares([1, 0, 0]), 0, 1),
        no("check: one unit moved between recipients", Change::Shares([1, 0, -1]), 0, 1),
        no("check: last share one unit low", Change::Shares([0, 0, -1]), 0, 1),
        no("check: rates add up to 99.99%", Change::Rates([3333, 3333, 3333]), 0, 1),
        no("check: rates add up to 100.01%", Change::Rates([3333, 3333, 3335]), 0, 1),
        no("check: total is zero", Change::ZeroTotal, 0, 1),
        no("check: state account belongs to another program", Change::ForeignState, 0, 1),
        no("payer is one unit short: third transfer fails", Change::SourceShort, 3, 1),
        no("third recipient is frozen", Change::Frozen(2), 3, 17),
        no("second recipient is frozen", Change::Frozen(1), 2, 17),
        no("third recipient holds another mint", Change::OtherMint(2), 3, 3),
        no("expected fee is wrong on the third transfer", Change::Fee(2), 3, 32),
        no("signer does not own the source", Change::WrongOwner, 1, 4),
        no("wrong decimals", Change::Decimals, 1, 18),
    ]
}

fn must(outcome: chain::Outcome, what: &str) -> Result<u64, String> {
    outcome.map_err(|e| format!("{what}: {e}"))
}

/// Creates the fee mint with Token-2022's own instructions.
fn create_mint(chain: &mut dyn Chain, mint: &Keypair) -> Result<(), String> {
    let (at, admin) = (mint.pubkey(), fee_payer().pubkey());
    let space = ExtensionType::try_calculate_account_len::<Mint>(&[ExtensionType::TransferFeeConfig]).map_err(|e| e.to_string())?;
    let steps = [
        create_account(&admin, &at, rent(space), space as u64, &TOKEN_2022),
        initialize_transfer_fee_config(&TOKEN_2022, &at, Some(&admin), Some(&admin), FEE_RATE, FEE_CAP).map_err(|e| e.to_string())?,
        initialize_mint2(&TOKEN_2022, &at, &admin, Some(&admin), DECIMALS).map_err(|e| e.to_string())?,
    ];
    must(chain.send(&steps, &[mint])?, "create mint").map(|_| ())
}

fn create_token_account(chain: &mut dyn Chain, at: &Keypair, mint: &Address, owner: &Address) -> Result<(), String> {
    let space = ExtensionType::try_calculate_account_len::<TokenAccount>(&[ExtensionType::TransferFeeAmount]).map_err(|e| e.to_string())?;
    let steps = [
        create_account(&fee_payer().pubkey(), &at.pubkey(), rent(space), space as u64, &TOKEN_2022),
        initialize_account3(&TOKEN_2022, &at.pubkey(), mint, owner).map_err(|e| e.to_string())?,
    ];
    must(chain.send(&steps, &[at])?, "create token account").map(|_| ())
}

struct Balance {
    amount: u64,
    withheld: u64,
}

fn balance(chain: &mut dyn Chain, at: &Address) -> Result<Balance, String> {
    let (_, _, data) = chain.account(at)?.ok_or("missing token account")?;
    let state = StateWithExtensions::<TokenAccount>::unpack(&data).map_err(|e| e.to_string())?;
    let fee = state.get_extension::<TransferFeeAmount>().map_err(|e| e.to_string())?;
    Ok(Balance { amount: state.base.amount, withheld: fee.withheld_amount.into() })
}

type Snapshot = Vec<Option<(u64, Address, Vec<u8>)>>;

fn snapshot(chain: &mut dyn Chain, at: &[Address]) -> Result<Snapshot, String> {
    at.iter().map(|a| chain.account(a)).collect()
}

fn read_terms(chain: &mut dyn Chain, mint: &Address) -> Result<MintTerms, String> {
    let epoch = chain.epoch()?;
    let (_, owner, data) = chain.account(mint)?.ok_or("missing mint")?;
    read_mint(&owner, &data, epoch)
}

/// Every unit: what left the payer is what arrived plus what the mint withheld, amount by amount.
fn check_paid(chain: &mut dyn Chain, at: &Accounts, p: &Plan, held: u64) -> Result<Value, String> {
    let source = balance(chain, &at.source)?;
    if held - source.amount != p.total || source.withheld != 0 {
        return Err("the payer did not pay exactly the total".into());
    }
    let mut arrived = 0u128;
    let mut withheld = 0u128;
    for i in 0..3 {
        let got = balance(chain, &at.recipients[i])?;
        if Some(got.amount) != math::received(p.pay[i], p.fees[i]) || got.withheld != p.fees[i] {
            return Err(format!("recipient {} is not exact", i + 1));
        }
        arrived += u128::from(got.amount);
        withheld += u128::from(got.withheld);
    }
    if arrived + withheld != u128::from(p.total) {
        return Err("units are missing".into());
    }
    let (_, _, state) = chain.account(&at.check_state)?.ok_or("missing check account")?;
    if state[..8] != p.total.to_le_bytes() || state[8..] != [0; 40] {
        return Err("the check account does not hold the total".into());
    }
    Ok(json!({"paid": p.total, "received": arrived as u64, "withheld": withheld as u64}))
}

/// The mint's fee authority collects what was withheld: recipients keep their amounts.
fn collect(chain: &mut dyn Chain, index: u8, at: &Accounts, p: &Plan) -> Result<Value, String> {
    let (treasury, admin) = (key(index, 9), fee_payer().pubkey());
    create_token_account(chain, &treasury, &at.mint, &admin)?;
    let sources: Vec<&Address> = at.recipients.iter().collect();
    let step = withdraw_withheld_tokens_from_accounts(&TOKEN_2022, &at.mint, &treasury.pubkey(), &admin, &[], &sources)
        .map_err(|e| e.to_string())?;
    must(chain.send(&[step], &[])?, "collect fees")?;
    let collected = balance(chain, &treasury.pubkey())?.amount;
    for i in 0..3 {
        let left = balance(chain, &at.recipients[i])?;
        if left.withheld != 0 || Some(left.amount) != math::received(p.pay[i], p.fees[i]) {
            return Err("collecting fees changed a recipient's balance".into());
        }
    }
    if collected != p.fees.iter().sum::<u64>() {
        return Err("collected fees are not exact".into());
    }
    Ok(json!(collected))
}

fn run_case(chain: &mut dyn Chain, index: u8, case: &Case, mints: &[Address; 2]) -> Result<Value, String> {
    let payer = key(index, 0);
    let admin = fee_payer().pubkey();
    let source = key(index, 1);
    let recipients = [key(index, 2), key(index, 3), key(index, 4)];
    let state = key(index, 5);
    // The u64 case needs the whole supply, so it gets a mint of its own.
    let own = key(index, 6);
    let mint = if case.total == u64::MAX {
        create_mint(chain, &own)?;
        own.pubkey()
    } else {
        mints[0]
    };
    create_token_account(chain, &source, &mint, &payer.pubkey())?;
    for (i, at) in recipients.iter().enumerate() {
        let of = if case.change == Change::OtherMint(i) { mints[1] } else { mint };
        create_token_account(chain, at, &of, &key(index, 12 + i as u8).pubkey())?;
    }
    let owner = if case.change == Change::ForeignState { TOKEN_2022 } else { program() };
    must(chain.send(&[create_account(&admin, &state.pubkey(), rent(48), 48, &owner)], &[&state])?, "create check account")?;
    let held = if case.change == Change::SourceShort { case.total - 1 } else { case.total };
    must(chain.send(&[mint_to(&TOKEN_2022, &mint, &source.pubkey(), &admin, &[], held).map_err(|e| e.to_string())?], &[])?, "mint")?;
    if let Change::Frozen(i) = case.change {
        let step = freeze_account(&TOKEN_2022, &recipients[i].pubkey(), &mint, &admin, &[]).map_err(|e| e.to_string())?;
        must(chain.send(&[step], &[])?, "freeze")?;
    }

    let terms = read_terms(chain, &mint)?;
    let good = plan(case.total, case.rates, &terms).ok_or("no plan")?;
    let stranger = key(index, 7);
    let signer = if case.change == Change::WrongOwner { &stranger } else { &payer };
    let at = Accounts {
        check_program: program(), check_state: state.pubkey(), mint, payer: signer.pubkey(), source: source.pubkey(),
        recipients: [recipients[0].pubkey(), recipients[1].pubkey(), recipients[2].pubkey()],
    };
    // The app itself would never build these: `plan` and `audit` refuse them. They go to the chain
    // anyway, to show that it refuses them too.
    let mut sent = good;
    let mut decimals = terms.decimals;
    match case.change {
        Change::Shares(by) => {
            for (i, d) in by.iter().enumerate() {
                sent.pay[i] = sent.pay[i].checked_add_signed(*d).ok_or("bad change")?;
                sent.fees[i] = math::transfer_fee(sent.pay[i], terms.fee_rate.into(), terms.fee_cap).ok_or("bad fee")?;
            }
        }
        Change::Rates(rates) => {
            if plan(case.total, rates, &terms).is_some() {
                return Err("the app accepted wrong rates".into());
            }
            sent.rates = rates;
        }
        Change::ZeroTotal => sent = Plan { total: 0, rates: case.rates, pay: [0; 3], fees: [0; 3] },
        Change::Fee(i) => sent.fees[i] += 1,
        Change::Decimals => decimals += 1,
        _ => {}
    }
    let steps = instructions(&at, &sent, decimals)?;
    let tampered = sent != good || decimals != terms.decimals;
    if audit(&steps, &at, &good, terms.decimals).is_ok() == tampered {
        return Err("the app's audit gave the wrong answer".into());
    }

    let mut watched = vec![mint, at.source, at.check_state];
    watched.extend(at.recipients);
    let before = snapshot(chain, &watched)?;
    let outcome = chain.send(&steps, &[signer])?;
    let mut row = json!({"case": case.name, "accepted": outcome.is_ok()});
    let problem = match (&outcome, case.error) {
        (Ok(units), None) => {
            row["compute_units"] = json!(units);
            let paid = check_paid(chain, &at, &good, held);
            let same_mint = snapshot(chain, &watched[..1])? == before[..1];
            match paid {
                Err(e) => Some(e),
                Ok(_) if !same_mint => Some("the mint changed".into()),
                Ok(units) => {
                    row["units"] = units;
                    match collect(chain, index, &at, &good) {
                        Ok(v) => { row["units"]["fees_collected"] = v; None }
                        Err(e) => Some(e),
                    }
                }
            }
        }
        (Err(text), want) => {
            let got = failed_at(text);
            row["refused_by"] = json!(match got { Some((0, _)) => "Crust check", Some(_) => "Token-2022", None => "runtime" });
            row["instruction"] = json!(got.map(|g| g.0));
            row["error_code"] = json!(got.map(|g| g.1));
            if got != want {
                Some(format!("expected {want:?}, got {text}"))
            } else if snapshot(chain, &watched)? != before {
                Some("a refused payout changed an account".into())
            } else {
                row["accounts_unchanged"] = json!(watched.len());
                None
            }
        }
        (Ok(_), Some(want)) => Some(format!("accepted, expected {want:?}")),
    };
    row["passed"] = json!(problem.is_none());
    if let Some(text) = problem {
        row["problem"] = json!(text);
    }
    Ok(row)
}

/// Mints and transactions that the app refuses before anything is sent.
fn app_refusals(chain: &mut dyn Chain, mint: &Address) -> Result<Vec<Value>, String> {
    let mut rows = Vec::new();
    let mut record = |case: &str, refused: Result<(), String>| {
        rows.push(json!({"case": case, "passed": refused.is_err(), "refused_by": "app", "reason": refused.err()}));
    };
    let (_, owner, data) = chain.account(mint)?.ok_or("missing mint")?;
    let classic: Address = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA".parse().map_err(|_| "bad address")?;
    record("a mint from the older token program", read_mint(&classic, &data, 0).map(|_| ()));

    let (other, admin) = (key(250, 0), fee_payer().pubkey());
    let kinds = [ExtensionType::TransferFeeConfig, ExtensionType::NonTransferable];
    let space = ExtensionType::try_calculate_account_len::<Mint>(&kinds).map_err(|e| e.to_string())?;
    let steps = [
        create_account(&admin, &other.pubkey(), rent(space), space as u64, &TOKEN_2022),
        initialize_transfer_fee_config(&TOKEN_2022, &other.pubkey(), None, None, FEE_RATE, FEE_CAP).map_err(|e| e.to_string())?,
        initialize_non_transferable_mint(&TOKEN_2022, &other.pubkey()).map_err(|e| e.to_string())?,
        initialize_mint2(&TOKEN_2022, &other.pubkey(), &admin, None, DECIMALS).map_err(|e| e.to_string())?,
    ];
    must(chain.send(&steps, &[&other])?, "create second mint setup")?;
    record("a mint with another extension", read_terms(chain, &other.pubkey()).map(|_| ()));

    let terms = read_mint(&owner, &data, 0)?;
    let good = plan(1_000_001, [3333, 3333, 3334], &terms).ok_or("no plan")?;
    let at = |i| key(251, i).pubkey();
    let accounts = Accounts {
        check_program: program(), check_state: at(0), mint: *mint, payer: at(1), source: at(2), recipients: [at(3), at(4), at(5)],
    };
    let mut steps = instructions(&accounts, &good, terms.decimals)?;
    audit(&steps, &accounts, &good, terms.decimals)?;
    steps.swap(1, 2);
    record("transfers out of order", audit(&steps, &accounts, &good, terms.decimals));
    steps.swap(1, 2);
    steps[3].accounts[2].pubkey = at(6);
    record("a recipient replaced after the check was built", audit(&steps, &accounts, &good, terms.decimals));
    record("rates that do not add up to 100%", plan(1000, [1, 2, 3], &terms).map(|_| ()).ok_or_else(|| "no plan".into()));
    Ok(rows)
}

/// Token-2022's own fee code must agree with the Crust rule.
fn compare_fees(chain: &mut dyn Chain, mint: &Address) -> Result<usize, String> {
    let (_, _, data) = chain.account(mint)?.ok_or("missing mint")?;
    let state = StateWithExtensions::<Mint>::unpack(&data).map_err(|e| e.to_string())?;
    let config = state.get_extension::<TransferFeeConfig>().map_err(|e| e.to_string())?;
    let mut count = 0;
    for shift in 0..64 {
        for amount in [(1u64 << shift) - 1, 1 << shift, (1 << shift) + 1, u64::MAX >> shift] {
            if config.calculate_epoch_fee(0, amount) != math::transfer_fee(amount, FEE_RATE.into(), FEE_CAP) {
                return Err(format!("the fee differs for {amount}"));
            }
            count += 1;
        }
    }
    Ok(count)
}

/// One generated function per line, for comparison with the Crust interpreter.
fn math_lines() -> Result<(), String> {
    for line in stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let mut words = line.split(' ');
        let name = words.next().unwrap_or("");
        let v: Vec<u64> = words.map(|w| w.parse().map_err(|_| format!("bad line {line}"))).collect::<Result<_, _>>()?;
        let out = match (name, v.as_slice()) {
            ("rates_ok", [a, b, c]) => math::rates_ok(*a, *b, *c).map(u64::from),
            ("share", [a, b]) => math::share(*a, *b),
            ("last_share", [a, b, c]) => math::last_share(*a, *b, *c),
            ("transfer_fee", [a, b, c]) => math::transfer_fee(*a, *b, *c),
            ("received", [a, b]) => math::received(*a, *b),
            _ => return Err(format!("bad line {line}")),
        };
        println!("{}", out.map_or("trap".to_string(), |v| v.to_string()));
    }
    Ok(())
}

fn run() -> Result<Option<Value>, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let value = |flag: &str| args.iter().position(|a| a == flag).and_then(|i| args.get(i + 1)).cloned();
    if args.iter().any(|a| a == "--math") {
        return math_lines().map(|_| None);
    }
    let elf = PathBuf::from(value("--elf").ok_or("--elf is required")?);
    let mut chain: Box<dyn Chain> = match value("--validator") {
        Some(path) => {
            let work = std::env::temp_dir().join(format!("token-2022-payout-{}", std::process::id()));
            Box::new(Agave::start(&PathBuf::from(path), program(), &elf, work)?)
        }
        None => Box::new(Lite::start(program(), &std::fs::read(&elf).map_err(|e| format!("{}: {e}", elf.display()))?)?),
    };
    let chain = chain.as_mut();
    let mints = [key(254, 0), key(254, 1)];
    for mint in &mints {
        create_mint(chain, mint)?;
    }
    let at = [mints[0].pubkey(), mints[1].pubkey()];
    let mut rows = Vec::new();
    for (index, case) in cases().iter().enumerate() {
        rows.push(run_case(chain, index as u8, case, &at).map_err(|e| format!("{}: {e}", case.name))?);
    }
    let refusals = app_refusals(chain, &at[0])?;
    let fees = compare_fees(chain, &at[0])?;
    let passed = rows.iter().chain(&refusals).all(|r| r["passed"] == true);
    Ok(Some(json!({
        "runtime": chain.name(), "passed": passed, "cases": rows, "app_refusals": refusals,
        "fees_equal_to_token_2022": fees,
    })))
}

fn main() {
    match run() {
        Ok(Some(report)) => {
            println!("{}", serde_json::to_string_pretty(&report).expect("json"));
            std::process::exit(i32::from(report["passed"] != true));
        }
        Ok(None) => {}
        Err(error) => {
            eprintln!("error: {error}");
            std::process::exit(2);
        }
    }
}
