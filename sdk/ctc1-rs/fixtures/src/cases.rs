use ctc1_client::{encode_cell, encode_transfer, Cell, RejectReason, Transfer};
use sha2::{Digest, Sha256};
use solana_address::Address;
use solana_keypair::Keypair;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CaseKind {
    Success,
    Rejection,
}

#[derive(Clone, Debug)]
pub struct FixtureCase {
    pub name: &'static str,
    pub kind: CaseKind,
    pub source_balance: u64,
    pub destination_balance: u64,
    pub source_nonce: u64,
    pub amount: u64,
    pub nonce: u64,
    pub epoch: u64,
    pub expected_reason: Option<RejectReason>,
    pub source_signs: bool,
    pub destination_writable: bool,
    pub alias_accounts: bool,
    pub wrong_owner: bool,
    pub wrong_authority: bool,
    pub wrong_mint: bool,
    pub instruction_len: usize,
    pub extra_account: bool,
}

impl FixtureCase {
    pub fn success_transfer() -> Self {
        Self {
            name: "transfer_ok",
            kind: CaseKind::Success,
            source_balance: 100,
            destination_balance: 50,
            source_nonce: 0,
            amount: 30,
            nonce: 0,
            epoch: 1,
            expected_reason: None,
            source_signs: true,
            destination_writable: true,
            alias_accounts: false,
            wrong_owner: false,
            wrong_authority: false,
            wrong_mint: false,
            instruction_len: 24,
            extra_account: false,
        }
    }
}

pub fn all_cases() -> Vec<FixtureCase> {
    let mut second = FixtureCase::success_transfer();
    second.name = "transfer_ok_second_nonce";
    second.source_nonce = 1;
    second.nonce = 1;
    second.amount = 10;
    second.source_balance = 70;
    second.destination_balance = 80;

    vec![
        FixtureCase::success_transfer(),
        second,
        reject("stale_nonce", RejectReason::StaleNonce, |c| {
            c.nonce = 1;
        }),
        reject("replayed_nonce", RejectReason::StaleNonce, |c| {
            c.source_nonce = 1;
            c.nonce = 0;
        }),
        reject("insufficient_balance", RejectReason::InsufficientBalance, |c| {
            c.amount = 101;
        }),
        reject("unauthorized_authority", RejectReason::Unauthorized, |c| {
            c.wrong_authority = true;
        }),
        reject("missing_signer", RejectReason::MissingSigner, |c| {
            c.source_signs = false;
        }),
        reject("account_alias", RejectReason::AccountAlias, |c| {
            c.alias_accounts = true;
        }),
        reject("wrong_mint", RejectReason::MintMismatch, |c| {
            c.wrong_mint = true;
        }),
        reject("wrong_owner", RejectReason::WrongOwner, |c| {
            c.wrong_owner = true;
        }),
        reject("readonly_destination", RejectReason::NotWritable, |c| {
            c.destination_writable = false;
        }),
        reject("malformed_instruction", RejectReason::MalformedInstruction, |c| {
            c.instruction_len = 23;
        }),
        reject("zero_amount", RejectReason::ZeroAmount, |c| {
            c.amount = 0;
        }),
        reject("epoch_mismatch", RejectReason::EpochMismatch, |c| {
            c.epoch = 2;
        }),
    ]
}

fn reject(name: &'static str, reason: RejectReason, mutate: impl FnOnce(&mut FixtureCase)) -> FixtureCase {
    let mut case = FixtureCase::success_transfer();
    case.name = name;
    case.kind = CaseKind::Rejection;
    case.expected_reason = Some(reason);
    mutate(&mut case);
    case
}

pub fn fixture_keypair(case_index: usize, role: &str) -> Keypair {
    let digest = Sha256::digest(format!("ctc1-rust-fixture:{case_index}:{role}").as_bytes());
    Keypair::new_from_array(digest.into())
}

pub fn fixture_program_id() -> Address {
    Address::new_from_array([41u8; 32])
}

pub fn mint_bytes() -> [u8; 32] {
    [77u8; 32]
}

pub fn encode_case_cells(
    case: &FixtureCase,
    source: Address,
    destination: Address,
) -> ([u8; 96], [u8; 96]) {
    let mint = mint_bytes();
    let source_authority = if case.wrong_authority {
        destination.to_bytes()
    } else {
        source.to_bytes()
    };
    let dest_mint = if case.wrong_mint { [78u8; 32] } else { mint };
    let left = encode_cell(&Cell {
        mint,
        authority: source_authority,
        balance: case.source_balance,
        nonce: case.source_nonce,
        epoch: 1,
    })
    .expect("source cell");
    let right = encode_cell(&Cell {
        mint: dest_mint,
        authority: destination.to_bytes(),
        balance: case.destination_balance,
        nonce: 0,
        epoch: 1,
    })
    .expect("destination cell");
    (left, right)
}

pub fn instruction_bytes(case: &FixtureCase) -> Vec<u8> {
    if case.amount == 0 {
        let mut raw = vec![0u8; 24];
        raw[8..16].copy_from_slice(&case.nonce.to_le_bytes());
        raw[16..24].copy_from_slice(&case.epoch.to_le_bytes());
        raw.truncate(case.instruction_len);
        return raw;
    }
    let encoded = encode_transfer(&Transfer {
        amount: case.amount,
        nonce: case.nonce,
        epoch: case.epoch,
    })
    .expect("transfer encoding");
    encoded[..case.instruction_len.min(24)].to_vec()
}
