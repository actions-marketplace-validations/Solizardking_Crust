//! Local LiteSVM harness for the compiled Lever `settle_position` program.
//!
//! Everything here is synthetic: fixed test-only addresses, made-up token
//! balances, a made-up oracle payload and a made-up clock. No wallet, RPC,
//! deployment or live market is involved. Signature verification is disabled
//! in LiteSVM so the canonical MagicBlock crank signer PDA can be marked as a
//! signer without holding its key; this does not test the real scheduler.

use base64::{engine::general_purpose::STANDARD, Engine};
use litesvm::types::TransactionMetadata;
use litesvm::LiteSVM;
use serde::Serialize;
use sha2::{Digest, Sha256};
use solana_account::Account;
use solana_address::Address;
use solana_clock::Clock;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;

use crate::reference::{
    self, Destination, Direction, ExpectedSettlement, LedgerState, PositionTerms, Settlement,
};

pub const PROGRAM_ID: Address = Address::from_str_const("LnZGGLELewDTyeGU2QiyrB7sZ3VJ4P9QpMQW85NAqhz");
pub const TOKEN_PROGRAM_ID: Address = Address::from_str_const("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA");
pub const ASSOCIATED_TOKEN_PROGRAM_ID: Address =
    Address::from_str_const("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL");
pub const ORACLE_PROGRAM_ID: Address = Address::from_str_const("PriCems5tHihc6UDXDjzjeawomAwBduWMGAi8ZUjppd");
pub const CRANK_PROGRAM_ID: Address = Address::from_str_const("Crank11111111111111111111111111111111111111");
pub const SYSTEM_PROGRAM_ID: Address = Address::from_str_const("11111111111111111111111111111111");

pub const MARKET_ID: u16 = 1;
pub const FEED_ID: [u8; 32] = [0x42; 32];
pub const ORACLE_EXPONENT: i32 = 8;
pub const INITIAL_POOL: u64 = 100_000_000_000;
pub const INITIAL_SUPPLY: u64 = 1_000_000_000_000;
pub const POSITION_NONCE: u32 = 7;
pub const EXPIRES_AT: u32 = 1_000_000;
pub const TASK_SALT: [u8; 32] = [0x5a; 32];

const PROTOCOL_CONFIG_LEN: usize = 105;
const MARKET_LEN: usize = 116;
const USER_POSITIONS_LEN: usize = 452;
const TOKEN_ACCOUNT_LEN: usize = 165;
const MINT_LEN: usize = 82;
const PRICE_UPDATE_V2_LEN: usize = 134;
const COMPACT_POSITION_LEN: usize = 55;

#[derive(Clone, Debug)]
pub struct Scenario {
    pub name: &'static str,
    pub description: &'static str,
    pub collateral: u64,
    pub entry_price: i64,
    pub exit_price: i64,
    pub direction: Direction,
    pub destination: Destination,
}

pub fn scenarios() -> Vec<Scenario> {
    vec![
        Scenario {
            name: "win",
            description: "Uncapped favorable Up move: gross 1,000,000; fee 100,000 (protocol 20,000, LP 80,000); payout 1,900,000",
            collateral: 1_000_000,
            entry_price: 100_000,
            exit_price: 100_100,
            direction: Direction::Up,
            destination: Destination::UserWallet,
        },
        Scenario {
            name: "capped_win",
            description: "Capped favorable Up move: raw 10,000,000 capped at 5x collateral = 5,000,000; fee 500,000 (protocol 100,000, LP 400,000); payout 5,500,000",
            collateral: 1_000_000,
            entry_price: 100_000,
            exit_price: 101_000,
            direction: Direction::Up,
            destination: Destination::UserWallet,
        },
        Scenario {
            name: "loss_no_payout",
            description: "Unfavorable Up move: loss equals collateral; zero payout and zero fees",
            collateral: 1_000_000,
            entry_price: 100_000,
            exit_price: 99_900,
            direction: Direction::Up,
            destination: Destination::UserWallet,
        },
        Scenario {
            name: "breakeven",
            description: "Zero price move: collateral returned, zero fees, outcome Breakeven",
            collateral: 1_000_000,
            entry_price: 100_000,
            exit_price: 100_000,
            direction: Direction::Up,
            destination: Destination::UserWallet,
        },
        Scenario {
            name: "escrow_path",
            description: "Favorable Down move with an unusable user token account: payout 2,017,982 to escrow; fee 1,998 (protocol 399, LP 1,599); floors checked",
            collateral: 2_000_000,
            entry_price: 100_000_000,
            exit_price: 99_999_001,
            direction: Direction::Down,
            destination: Destination::Escrow,
        },
    ]
}

#[derive(Clone, Debug, Serialize)]
pub struct CaseReport {
    pub scenario: String,
    pub description: String,
    pub direction: Direction,
    pub destination: Destination,
    pub collateral: u64,
    pub entry_price: i64,
    pub exit_price: i64,
    pub settlement: Settlement,
    pub initial: LedgerState,
    pub expected: LedgerState,
    pub actual: LedgerState,
    pub repeat_noop: bool,
    pub event_checked: bool,
    pub compute_units_first: u64,
    pub compute_units_repeat: u64,
    pub elf_sha256: String,
    pub passed: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct SuiteReport {
    pub program: &'static str,
    pub program_id: &'static str,
    pub runtime: &'static str,
    pub elf_sha256: String,
    pub passed: bool,
    pub synthetic_only: bool,
    pub sigverify_disabled: bool,
    pub cases: Vec<CaseReport>,
}

pub fn run_suite(elf: &[u8]) -> Result<SuiteReport, String> {
    if elf.len() < 4 || &elf[..4] != b"\x7fELF" {
        return Err("input is not an ELF file".to_string());
    }
    let mut cases = Vec::new();
    for scenario in scenarios() {
        let report = run_scenario(elf, &scenario)
            .map_err(|error| format!("scenario {} failed: {error}", scenario.name))?;
        cases.push(report);
    }
    Ok(SuiteReport {
        program: "leveraged_prediction",
        program_id: "LnZGGLELewDTyeGU2QiyrB7sZ3VJ4P9QpMQW85NAqhz",
        runtime: "litesvm 0.18.4 (SPL Token built-in)",
        elf_sha256: sha256_hex(elf),
        passed: true,
        synthetic_only: true,
        sigverify_disabled: true,
        cases,
    })
}

pub fn run_scenario(elf: &[u8], scenario: &Scenario) -> Result<CaseReport, String> {
    if elf.len() < 4 || &elf[..4] != b"\x7fELF" {
        return Err("input is not an ELF file".to_string());
    }
    let elf_sha256 = sha256_hex(elf);
    let mut world = World::new(elf, scenario)?;
    let keys = world.all_account_keys();
    let initial_snapshot = snapshot(&world.svm, &keys)?;

    let terms = PositionTerms {
        market_id: MARKET_ID,
        nonce: POSITION_NONCE,
        collateral: scenario.collateral,
        entry_price: scenario.entry_price,
        exit_price: scenario.exit_price,
        direction: scenario.direction,
    };
    let initial_ledger = reference::LedgerState {
        pool_token_amount: INITIAL_POOL,
        escrow_token_amount: 0,
        user_token_amount: 0,
        fee_token_amount: 0,
        open_collateral: scenario.collateral,
        active_positions: 1,
        open_positions: 1,
        next_position_nonce: POSITION_NONCE + 1,
        total_shares: u128::from(INITIAL_POOL),
        risk_epoch_equity: INITIAL_POOL,
        market_id: MARKET_ID,
        market_mode: 0,
    };
    let observed_initial = world.read_ledger(scenario)?;
    check_eq("initial ledger", &observed_initial, &initial_ledger)?;

    let expected = reference::apply_settlement(&initial_ledger, &terms, scenario.destination)?;

    // First settlement through the compiled program.
    let first = world.send_settle(scenario)?;
    check_closed_event(&first, scenario, &expected)?;
    let observed_after = world.read_ledger(scenario)?;
    check_eq("settled ledger", &observed_after, &expected.after)?;
    world.check_account_data(
        scenario,
        &initial_snapshot,
        &expected,
        &world.all_account_keys(),
    )?;

    // Repeat after the settlement: the position is gone, so this must be an
    // accepted no-op that changes no account bytes or balances.
    let after_first_snapshot = snapshot(&world.svm, &keys)?;
    let repeat = world.send_settle(scenario)?;
    let repeat_events = position_closed_events(&repeat)?;
    if !repeat_events.is_empty() {
        return Err(format!(
            "repeat emitted {} PositionClosed event(s)",
            repeat_events.len()
        ));
    }
    if !repeat
        .logs
        .iter()
        .any(|line| line.contains("position already processed or unknown; no-op"))
    {
        return Err(format!(
            "repeat did not log the expected no-op message; logs: {:?}",
            repeat.logs
        ));
    }
    let after_repeat_snapshot = snapshot(&world.svm, &keys)?;
    compare_snapshots("repeat settlement", &after_first_snapshot, &after_repeat_snapshot)?;
    let observed_repeat = world.read_ledger(scenario)?;
    check_eq(
        "repeat ledger",
        &observed_repeat,
        &reference::apply_repeat(&expected.after),
    )?;

    Ok(CaseReport {
        scenario: scenario.name.to_string(),
        description: scenario.description.to_string(),
        direction: scenario.direction,
        destination: scenario.destination,
        collateral: scenario.collateral,
        entry_price: scenario.entry_price,
        exit_price: scenario.exit_price,
        settlement: expected.settlement,
        initial: expected.initial,
        expected: expected.after,
        actual: observed_after,
        repeat_noop: true,
        event_checked: true,
        compute_units_first: first.compute_units_consumed,
        compute_units_repeat: repeat.compute_units_consumed,
        elf_sha256,
        passed: true,
    })
}

struct World {
    svm: LiteSVM,
    payer: Keypair,
    user: Address,
    mint: Address,
    oracle: Address,
    config: Address,
    market: Address,
    market_bump: u8,
    user_positions: Address,
    fee_authority: Address,
    pool: Address,
    fee_token: Address,
    payout_escrow: Address,
    user_wallet: Address,
    unusable_user_token: Address,
    crank_signer: Address,
}

impl World {
    fn new(elf: &[u8], scenario: &Scenario) -> Result<Self, String> {
        let mut svm = LiteSVM::new().with_sigverify(false);
        svm.add_program(PROGRAM_ID, elf)
            .map_err(|error| format!("add_program: {error}"))?;
        let payer = Keypair::new_from_array([0xfe; 32]);
        svm.airdrop(&payer.pubkey(), 10_000_000_000)
            .map_err(|error| format!("airdrop payer: {error:?}"))?;

        let user = synthetic_address("user");
        let admin = synthetic_address("admin");
        let mint = synthetic_address("collateral_mint");
        let other_mint = synthetic_address("other_mint");
        let oracle = synthetic_address("oracle");
        let write_authority = synthetic_address("oracle_write_authority");

        let (config, config_bump) =
            Address::find_program_address(&[b"protocol_config"], &PROGRAM_ID);
        let market_id_bytes = MARKET_ID.to_le_bytes();
        let (market, market_bump) =
            Address::find_program_address(&[b"market", &market_id_bytes], &PROGRAM_ID);
        let (user_positions, _) =
            Address::find_program_address(&[b"user_positions", user.as_ref()], &PROGRAM_ID);
        let (fee_authority, _) =
            Address::find_program_address(&[b"fee_authority", market.as_ref()], &PROGRAM_ID);
        let (crank_signer, _) = Address::find_program_address(
            &[b"crank-executor", market.as_ref()],
            &CRANK_PROGRAM_ID,
        );
        let pool = associated_token_address(&market, &mint);
        let fee_token = associated_token_address(&fee_authority, &mint);
        let payout_escrow = associated_token_address(&user_positions, &mint);
        let user_wallet = associated_token_address(&user, &mint);
        let unusable_user_token = synthetic_address("unusable_user_token");

        // Program-owned accounts. Layouts are encoded by hand from the state
        // structs declared in the pinned Lever source revision.
        set_account(
            &mut svm,
            config,
            PROGRAM_ID,
            protocol_config_data(config_bump, &admin, &fee_authority, &mint),
        )?;
        set_account(
            &mut svm,
            market,
            PROGRAM_ID,
            market_data(
                market_bump,
                &oracle,
                &FEED_ID,
                u128::from(INITIAL_POOL),
                scenario.collateral,
                INITIAL_POOL,
                1,
                POSITION_NONCE + 1,
                0,
            ),
        )?;
        let position = CompactPositionInput {
            market_id: MARKET_ID,
            nonce: POSITION_NONCE,
            task_salt: TASK_SALT,
            collateral: scenario.collateral as u32,
            entry_price: scenario.entry_price,
            expires_at: EXPIRES_AT,
            direction: scenario.direction,
        };
        set_account(
            &mut svm,
            user_positions,
            PROGRAM_ID,
            user_positions_data(&[position]),
        )?;

        // SPL mint and token accounts.
        set_account(&mut svm, mint, TOKEN_PROGRAM_ID, mint_data(INITIAL_SUPPLY))?;
        set_account(
            &mut svm,
            pool,
            TOKEN_PROGRAM_ID,
            token_account_data(&mint, &market, INITIAL_POOL),
        )?;
        set_account(
            &mut svm,
            fee_token,
            TOKEN_PROGRAM_ID,
            token_account_data(&mint, &fee_authority, 0),
        )?;
        set_account(
            &mut svm,
            payout_escrow,
            TOKEN_PROGRAM_ID,
            token_account_data(&mint, &user_positions, 0),
        )?;
        set_account(
            &mut svm,
            user_wallet,
            TOKEN_PROGRAM_ID,
            token_account_data(&mint, &user, 0),
        )?;
        set_account(
            &mut svm,
            unusable_user_token,
            TOKEN_PROGRAM_ID,
            token_account_data(&other_mint, &user, 0),
        )?;

        // Pyth receiver account, owned by the pinned oracle program id.
        set_account(
            &mut svm,
            oracle,
            ORACLE_PROGRAM_ID,
            price_update_data(
                &write_authority,
                &FEED_ID,
                scenario.exit_price,
                1,
                ORACLE_EXPONENT,
                i64::from(EXPIRES_AT),
                1,
            ),
        )?;

        // Accounts that Anchor only checks by key/seed, plus the crank signer.
        set_account(&mut svm, user, SYSTEM_PROGRAM_ID, Vec::new())?;
        set_account(&mut svm, fee_authority, SYSTEM_PROGRAM_ID, Vec::new())?;
        set_account(&mut svm, crank_signer, SYSTEM_PROGRAM_ID, Vec::new())?;

        let mut clock = svm.get_sysvar::<Clock>();
        clock.unix_timestamp = i64::from(EXPIRES_AT);
        svm.set_sysvar(&clock);

        Ok(Self {
            svm,
            payer,
            user,
            mint,
            oracle,
            config,
            market,
            market_bump,
            user_positions,
            fee_authority,
            pool,
            fee_token,
            payout_escrow,
            user_wallet,
            unusable_user_token,
            crank_signer,
        })
    }

    fn passed_user_token(&self, scenario: &Scenario) -> Address {
        match scenario.destination {
            Destination::UserWallet => self.user_wallet,
            Destination::Escrow => self.unusable_user_token,
        }
    }

    fn all_account_keys(&self) -> Vec<Address> {
        vec![
            self.user,
            self.config,
            self.market,
            self.user_positions,
            self.pool,
            self.fee_token,
            self.payout_escrow,
            self.fee_authority,
            self.mint,
            self.oracle,
            self.user_wallet,
            self.unusable_user_token,
            self.crank_signer,
        ]
    }

    fn send_settle(&mut self, scenario: &Scenario) -> Result<TransactionMetadata, String> {
        let user_token = self.passed_user_token(scenario);
        let accounts = vec![
            AccountMeta::new_readonly(self.user, false),
            AccountMeta::new_readonly(self.config, false),
            AccountMeta::new(self.market, false),
            AccountMeta::new(self.user_positions, false),
            AccountMeta::new(self.pool, false),
            AccountMeta::new(user_token, false),
            AccountMeta::new(self.payout_escrow, false),
            AccountMeta::new_readonly(self.fee_authority, false),
            AccountMeta::new(self.fee_token, false),
            AccountMeta::new_readonly(self.mint, false),
            AccountMeta::new_readonly(self.oracle, false),
            AccountMeta::new_readonly(TOKEN_PROGRAM_ID, false),
            AccountMeta::new_readonly(self.crank_signer, true),
        ];
        let mut data = anchor_discriminator("global", "settle_position").to_vec();
        data.extend_from_slice(&POSITION_NONCE.to_le_bytes());
        data.extend_from_slice(&TASK_SALT);
        let instruction = Instruction {
            program_id: PROGRAM_ID,
            accounts,
            data,
        };
        self.svm.expire_blockhash();
        let blockhash = self.svm.latest_blockhash();
        let message = Message::new(&[instruction], Some(&self.payer.pubkey()));
        let mut transaction = Transaction::new_unsigned(message);
        let signers = [&self.payer];
        transaction.partial_sign(&signers[..], blockhash);
        self.svm.send_transaction(transaction).map_err(|failed| {
            format!(
                "settle_position transaction failed: {:?}; logs:\n{}",
                failed.err,
                failed.meta.logs.join("\n")
            )
        })
    }

    fn read_ledger(&self, scenario: &Scenario) -> Result<LedgerState, String> {
        let pool_token_amount = token_amount(&self.svm, &self.pool)?;
        let escrow_token_amount = token_amount(&self.svm, &self.payout_escrow)?;
        let fee_token_amount = token_amount(&self.svm, &self.fee_token)?;
        let user_token_amount = token_amount(&self.svm, &self.passed_user_token(scenario))?;

        let market = account_data(&self.svm, &self.market)?;
        if market.len() != MARKET_LEN {
            return Err(format!(
                "market data length {} != {MARKET_LEN}",
                market.len()
            ));
        }
        let market_id = read_u16(&market, 8)?;
        let open_collateral = read_u64(&market, 90)?;
        let risk_epoch_equity = read_u64(&market, 98)?;
        let active_positions = read_u32(&market, 106)?;
        let next_position_nonce = read_u32(&market, 110)?;
        let market_mode = read_u8(&market, 114)?;
        let total_shares = read_u128(&market, 74)?;

        let positions = account_data(&self.svm, &self.user_positions)?;
        if positions.len() != USER_POSITIONS_LEN {
            return Err(format!(
                "user positions data length {} != {USER_POSITIONS_LEN}",
                positions.len()
            ));
        }
        let position_count = read_u32(&positions, 8)? as usize;
        if position_count > 8 {
            return Err(format!("position count {position_count} exceeds capacity 8"));
        }

        Ok(LedgerState {
            pool_token_amount,
            escrow_token_amount,
            user_token_amount,
            fee_token_amount,
            open_collateral,
            active_positions,
            open_positions: position_count,
            next_position_nonce,
            total_shares,
            risk_epoch_equity,
            market_id,
            market_mode,
        })
    }

    fn check_account_data(
        &self,
        scenario: &Scenario,
        initial: &[(Address, Account)],
        expected: &ExpectedSettlement,
        keys: &[Address],
    ) -> Result<(), String> {
        let expected_user_wallet_amount = match scenario.destination {
            Destination::UserWallet => expected.after.user_token_amount,
            Destination::Escrow => 0,
        };
        let expected_unusable_amount = 0;

        let expected_market = market_data(
            self.market_bump,
            &self.oracle,
            &FEED_ID,
            expected.after.total_shares,
            expected.after.open_collateral,
            expected.after.risk_epoch_equity,
            expected.after.active_positions,
            expected.after.next_position_nonce,
            expected.after.market_mode,
        );

        for key in keys {
            let before = initial
                .iter()
                .find(|(address, _)| address == key)
                .map(|(_, account)| account)
                .ok_or_else(|| format!("missing initial snapshot for {key}"))?;
            let after = self
                .svm
                .get_account(key)
                .ok_or_else(|| format!("account {key} disappeared"))?;
            if after.lamports != before.lamports {
                return Err(format!(
                    "lamports changed for {key}: {} -> {}",
                    before.lamports, after.lamports
                ));
            }
            if after.owner != before.owner || after.executable != before.executable {
                return Err(format!("owner/executable changed for {key}"));
            }
            let expected_data = if *key == self.market {
                expected_market.clone()
            } else if *key == self.user_positions {
                // Anchor writes the discriminator and the new vector length (0);
                // bytes after the serialized prefix stay as they were.
                let mut data = before.data.clone();
                data[8..12].copy_from_slice(&0u32.to_le_bytes());
                data
            } else if *key == self.pool {
                expected_token_data(&before.data, expected.after.pool_token_amount)?
            } else if *key == self.fee_token {
                expected_token_data(&before.data, expected.after.fee_token_amount)?
            } else if *key == self.payout_escrow {
                expected_token_data(&before.data, expected.after.escrow_token_amount)?
            } else if *key == self.user_wallet {
                expected_token_data(&before.data, expected_user_wallet_amount)?
            } else if *key == self.unusable_user_token {
                expected_token_data(&before.data, expected_unusable_amount)?
            } else {
                before.data.clone()
            };
            if after.data != expected_data {
                return Err(format!(
                    "account data mismatch for {key}: expected {} bytes, got {} bytes",
                    expected_data.len(),
                    after.data.len()
                ));
            }
        }

        // Positions must be logically empty: no remaining (market_id, nonce).
        let positions_data = account_data(&self.svm, &self.user_positions)?;
        let count = read_u32(&positions_data, 8)? as usize;
        if count != 0 {
            return Err(format!("positions remain after settlement: {count}"));
        }
        if read_u32(&positions_data, 8)? != 0 {
            return Err("positions length prefix is not zero".to_string());
        }
        Ok(())
    }
}

fn check_eq<T: PartialEq + std::fmt::Debug>(label: &str, actual: &T, expected: &T) -> Result<(), String> {
    if actual == expected {
        Ok(())
    } else {
        Err(format!("{label} mismatch:\n  actual:   {actual:?}\n  expected: {expected:?}"))
    }
}

fn check_closed_event(
    meta: &TransactionMetadata,
    scenario: &Scenario,
    expected: &ExpectedSettlement,
) -> Result<(), String> {
    let events = position_closed_events(meta)?;
    if events.len() != 1 {
        return Err(format!(
            "expected one PositionClosed event, got {}; logs: {:?}",
            events.len(),
            meta.logs
        ));
    }
    let event = &events[0];
    if event.market_id != MARKET_ID
        || event.position_id != POSITION_NONCE
        || event.outcome != expected.settlement.outcome.code()
        || event.payout_amount != expected.settlement.user_payout
        || event.lp_fee_amount != expected.settlement.lp_fee
        || event.platform_fee_amount != expected.settlement.protocol_fee
    {
        return Err(format!(
            "PositionClosed event mismatch for {}: got {:?}, expected outcome={:?} payout={} lp_fee={} platform_fee={}",
            scenario.name,
            event,
            expected.settlement.outcome,
            expected.settlement.user_payout,
            expected.settlement.lp_fee,
            expected.settlement.protocol_fee
        ));
    }
    Ok(())
}

#[derive(Debug, PartialEq, Eq)]
struct ClosedEvent {
    market_id: u16,
    position_id: u32,
    outcome: u8,
    payout_amount: u64,
    lp_fee_amount: u64,
    platform_fee_amount: u64,
}

fn position_closed_events(meta: &TransactionMetadata) -> Result<Vec<ClosedEvent>, String> {
    let disc = anchor_discriminator("event", "PositionClosed");
    let mut events = Vec::new();
    for line in &meta.logs {
        let Some(encoded) = line.strip_prefix("Program data: ") else {
            continue;
        };
        let bytes = STANDARD
            .decode(encoded.trim())
            .map_err(|error| format!("invalid Program data base64: {error}"))?;
        if bytes.len() < 8 || bytes[..8] != disc {
            continue;
        }
        if bytes.len() != 39 {
            return Err(format!(
                "PositionClosed event has length {}, expected 39",
                bytes.len()
            ));
        }
        events.push(ClosedEvent {
            market_id: read_u16(&bytes, 8)?,
            position_id: read_u32(&bytes, 10)?,
            outcome: read_u8(&bytes, 14)?,
            payout_amount: read_u64(&bytes, 15)?,
            lp_fee_amount: read_u64(&bytes, 23)?,
            platform_fee_amount: read_u64(&bytes, 31)?,
        });
    }
    Ok(events)
}

fn snapshot(svm: &LiteSVM, keys: &[Address]) -> Result<Vec<(Address, Account)>, String> {
    keys.iter()
        .map(|key| {
            svm.get_account(key)
                .map(|account| (*key, account))
                .ok_or_else(|| format!("missing account {key}"))
        })
        .collect()
}

fn compare_snapshots(
    label: &str,
    before: &[(Address, Account)],
    after: &[(Address, Account)],
) -> Result<(), String> {
    if before.len() != after.len() {
        return Err(format!("{label}: snapshot length changed"));
    }
    for ((before_key, before_account), (after_key, after_account)) in before.iter().zip(after) {
        if before_key != after_key
            || before_account.lamports != after_account.lamports
            || before_account.owner != after_account.owner
            || before_account.executable != after_account.executable
            || before_account.data != after_account.data
        {
            return Err(format!(
                "{label}: account {before_key} changed (lamports {} -> {}, data {} -> {} bytes)",
                before_account.lamports,
                after_account.lamports,
                before_account.data.len(),
                after_account.data.len()
            ));
        }
    }
    Ok(())
}

fn set_account(
    svm: &mut LiteSVM,
    address: Address,
    owner: Address,
    data: Vec<u8>,
) -> Result<(), String> {
    let lamports = svm.minimum_balance_for_rent_exemption(data.len());
    let account = Account {
        lamports,
        data,
        owner,
        executable: false,
        rent_epoch: 0,
    };
    svm.set_account(address, account)
        .map_err(|error| format!("set_account {address}: {error}"))
}

fn account_data(svm: &LiteSVM, address: &Address) -> Result<Vec<u8>, String> {
    svm.get_account(address)
        .map(|account| account.data)
        .ok_or_else(|| format!("missing account {address}"))
}

fn token_amount(svm: &LiteSVM, address: &Address) -> Result<u64, String> {
    let account = svm
        .get_account(address)
        .ok_or_else(|| format!("missing token account {address}"))?;
    if account.owner != TOKEN_PROGRAM_ID {
        return Err(format!("token account {address} has wrong owner"));
    }
    if account.data.len() != TOKEN_ACCOUNT_LEN {
        return Err(format!(
            "token account {address} has length {}",
            account.data.len()
        ));
    }
    read_u64(&account.data, 64)
}

fn expected_token_data(before: &[u8], amount: u64) -> Result<Vec<u8>, String> {
    if before.len() != TOKEN_ACCOUNT_LEN {
        return Err(format!("unexpected token account length {}", before.len()));
    }
    let mut data = before.to_vec();
    data[64..72].copy_from_slice(&amount.to_le_bytes());
    Ok(data)
}

fn associated_token_address(authority: &Address, mint: &Address) -> Address {
    Address::find_program_address(
        &[authority.as_ref(), TOKEN_PROGRAM_ID.as_ref(), mint.as_ref()],
        &ASSOCIATED_TOKEN_PROGRAM_ID,
    )
    .0
}

fn synthetic_address(label: &str) -> Address {
    let digest = Sha256::digest(format!("mb-02-synthetic-account:{label}").as_bytes());
    let mut bytes = [0u8; 32];
    bytes.copy_from_slice(&digest);
    Address::new_from_array(bytes)
}

fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn anchor_discriminator(namespace: &str, name: &str) -> [u8; 8] {
    let digest = Sha256::digest(format!("{namespace}:{name}").as_bytes());
    let mut out = [0u8; 8];
    out.copy_from_slice(&digest[..8]);
    out
}

#[derive(Clone, Copy, Debug)]
struct CompactPositionInput {
    market_id: u16,
    nonce: u32,
    task_salt: [u8; 32],
    collateral: u32,
    entry_price: i64,
    expires_at: u32,
    direction: Direction,
}

fn protocol_config_data(
    bump: u8,
    admin: &Address,
    fee_authority: &Address,
    collateral_mint: &Address,
) -> Vec<u8> {
    let mut data = Vec::with_capacity(PROTOCOL_CONFIG_LEN);
    data.extend_from_slice(&anchor_discriminator("account", "ProtocolConfig"));
    data.extend_from_slice(admin.as_ref());
    data.extend_from_slice(fee_authority.as_ref());
    data.extend_from_slice(collateral_mint.as_ref());
    data.push(bump);
    debug_assert_eq!(data.len(), PROTOCOL_CONFIG_LEN);
    data
}

#[allow(clippy::too_many_arguments)]
fn market_data(
    bump: u8,
    oracle: &Address,
    feed_id: &[u8; 32],
    total_shares: u128,
    open_collateral: u64,
    risk_epoch_equity: u64,
    active_positions: u32,
    next_position_nonce: u32,
    mode: u8,
) -> Vec<u8> {
    let mut data = Vec::with_capacity(MARKET_LEN);
    data.extend_from_slice(&anchor_discriminator("account", "Market"));
    data.extend_from_slice(&MARKET_ID.to_le_bytes());
    data.extend_from_slice(oracle.as_ref());
    data.extend_from_slice(feed_id);
    data.extend_from_slice(&total_shares.to_le_bytes());
    data.extend_from_slice(&open_collateral.to_le_bytes());
    data.extend_from_slice(&risk_epoch_equity.to_le_bytes());
    data.extend_from_slice(&active_positions.to_le_bytes());
    data.extend_from_slice(&next_position_nonce.to_le_bytes());
    data.push(mode);
    data.push(bump);
    debug_assert_eq!(data.len(), MARKET_LEN);
    data
}

fn user_positions_data(positions: &[CompactPositionInput]) -> Vec<u8> {
    let mut data = vec![0u8; USER_POSITIONS_LEN];
    data[..8].copy_from_slice(&anchor_discriminator("account", "UserPositions"));
    data[8..12].copy_from_slice(&(positions.len() as u32).to_le_bytes());
    let mut offset = 12;
    for position in positions {
        data[offset..offset + 2].copy_from_slice(&position.market_id.to_le_bytes());
        data[offset + 2..offset + 6].copy_from_slice(&position.nonce.to_le_bytes());
        data[offset + 6..offset + 38].copy_from_slice(&position.task_salt);
        data[offset + 38..offset + 42].copy_from_slice(&position.collateral.to_le_bytes());
        data[offset + 42..offset + 50].copy_from_slice(&position.entry_price.to_le_bytes());
        data[offset + 50..offset + 54].copy_from_slice(&position.expires_at.to_le_bytes());
        data[offset + 54] = position.direction.code();
        offset += COMPACT_POSITION_LEN;
    }
    data
}

fn token_account_data(mint: &Address, owner: &Address, amount: u64) -> Vec<u8> {
    let mut data = vec![0u8; TOKEN_ACCOUNT_LEN];
    data[..32].copy_from_slice(mint.as_ref());
    data[32..64].copy_from_slice(owner.as_ref());
    data[64..72].copy_from_slice(&amount.to_le_bytes());
    data[108] = 1; // AccountState::Initialized
    data
}

fn mint_data(supply: u64) -> Vec<u8> {
    let mut data = vec![0u8; MINT_LEN];
    data[36..44].copy_from_slice(&supply.to_le_bytes());
    data[44] = 6;
    data[45] = 1;
    data
}

#[allow(clippy::too_many_arguments)]
fn price_update_data(
    write_authority: &Address,
    feed_id: &[u8; 32],
    price: i64,
    conf: u64,
    exponent: i32,
    publish_time: i64,
    posted_slot: u64,
) -> Vec<u8> {
    let mut data = Vec::with_capacity(PRICE_UPDATE_V2_LEN);
    data.extend_from_slice(&anchor_discriminator("account", "PriceUpdateV2"));
    data.extend_from_slice(write_authority.as_ref());
    data.push(1); // VerificationLevel::Full
    data.extend_from_slice(feed_id);
    data.extend_from_slice(&price.to_le_bytes());
    data.extend_from_slice(&conf.to_le_bytes());
    data.extend_from_slice(&exponent.to_le_bytes());
    data.extend_from_slice(&publish_time.to_le_bytes());
    data.extend_from_slice(&(publish_time - 1).to_le_bytes());
    data.extend_from_slice(&price.to_le_bytes());
    data.extend_from_slice(&conf.to_le_bytes());
    data.extend_from_slice(&posted_slot.to_le_bytes());
    data.resize(PRICE_UPDATE_V2_LEN, 0);
    data
}

fn read_u8(data: &[u8], offset: usize) -> Result<u8, String> {
    data.get(offset)
        .copied()
        .ok_or_else(|| format!("read_u8 out of bounds at {offset}"))
}

fn read_u16(data: &[u8], offset: usize) -> Result<u16, String> {
    let bytes = data
        .get(offset..offset + 2)
        .ok_or_else(|| format!("read_u16 out of bounds at {offset}"))?;
    Ok(u16::from_le_bytes(bytes.try_into().unwrap()))
}

fn read_u32(data: &[u8], offset: usize) -> Result<u32, String> {
    let bytes = data
        .get(offset..offset + 4)
        .ok_or_else(|| format!("read_u32 out of bounds at {offset}"))?;
    Ok(u32::from_le_bytes(bytes.try_into().unwrap()))
}

fn read_u64(data: &[u8], offset: usize) -> Result<u64, String> {
    let bytes = data
        .get(offset..offset + 8)
        .ok_or_else(|| format!("read_u64 out of bounds at {offset}"))?;
    Ok(u64::from_le_bytes(bytes.try_into().unwrap()))
}

fn read_u128(data: &[u8], offset: usize) -> Result<u128, String> {
    let bytes = data
        .get(offset..offset + 16)
        .ok_or_else(|| format!("read_u128 out of bounds at {offset}"))?;
    Ok(u128::from_le_bytes(bytes.try_into().unwrap()))
}
