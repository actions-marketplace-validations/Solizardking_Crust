use solana_address::Address;

use crate::abi::{CELL_LEN, IX_LEN, REJECT_CUSTOM_CODE};
use crate::cell::{decode_cell, Cell};
use crate::transfer::Transfer;

/// Client-side encoding or layout error. These never come from the program.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ClientError {
    AmountMustBePositive,
    InvalidEpoch,
    AccountsMustDiffer,
    InvalidInstructionLength { got: usize },
    InvalidCellLength { got: usize },
    InvalidCellHeader,
}

impl std::fmt::Display for ClientError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::AmountMustBePositive => write!(f, "CTC1 amount must be positive"),
            Self::InvalidEpoch => write!(f, "CTC1 epoch must be positive"),
            Self::AccountsMustDiffer => write!(f, "CTC1 source and destination must differ"),
            Self::InvalidInstructionLength { got } => {
                write!(f, "CTC1 instruction must be {IX_LEN} bytes, got {got}")
            }
            Self::InvalidCellLength { got } => {
                write!(f, "CTC1 cell must be {CELL_LEN} bytes, got {got}")
            }
            Self::InvalidCellHeader => write!(f, "invalid classical CTC1 cell header"),
        }
    }
}

impl std::error::Error for ClientError {}

/// On-chain CTC1 program error. The transfer image returns Custom(1) for every reject.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ProgramError {
    Rejected,
    UnknownCustom(u32),
}

impl std::fmt::Display for ProgramError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Rejected => write!(
                f,
                "CTC1 transfer rejected (custom error {REJECT_CUSTOM_CODE})"
            ),
            Self::UnknownCustom(code) => write!(f, "unknown CTC1 custom error {code}"),
        }
    }
}

impl std::error::Error for ProgramError {}

/// Runtime or program failure observed after submitting a transfer.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum InstructionFailure {
    Program(ProgramError),
    MissingSignature,
    Runtime(String),
}

impl std::fmt::Display for InstructionFailure {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Program(err) => write!(f, "{err}"),
            Self::MissingSignature => write!(f, "CTC1 source signature missing"),
            Self::Runtime(msg) => write!(f, "{msg}"),
        }
    }
}

impl std::error::Error for InstructionFailure {}

/// Why a transfer would be rejected. The program still reports Custom(1);
/// this classification is derived from the ABI, accounts, and instruction.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RejectReason {
    MalformedInstruction,
    AccountAlias,
    MissingSigner,
    NotWritable,
    WrongOwner,
    InvalidCell,
    Unauthorized,
    MintMismatch,
    StaleNonce,
    EpochMismatch,
    ZeroAmount,
    InsufficientBalance,
    Overflow,
    NonceExhausted,
}

impl RejectReason {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::MalformedInstruction => "malformed_instruction",
            Self::AccountAlias => "account_alias",
            Self::MissingSigner => "missing_signer",
            Self::NotWritable => "not_writable",
            Self::WrongOwner => "wrong_owner",
            Self::InvalidCell => "invalid_cell",
            Self::Unauthorized => "unauthorized",
            Self::MintMismatch => "mint_mismatch",
            Self::StaleNonce => "stale_nonce",
            Self::EpochMismatch => "epoch_mismatch",
            Self::ZeroAmount => "zero_amount",
            Self::InsufficientBalance => "insufficient_balance",
            Self::Overflow => "overflow",
            Self::NonceExhausted => "nonce_exhausted",
        }
    }
}

/// Map a program custom error code to a typed variant.
pub fn decode_custom_code(code: u32) -> ProgramError {
    if code == REJECT_CUSTOM_CODE {
        ProgramError::Rejected
    } else {
        ProgramError::UnknownCustom(code)
    }
}

/// Decode a LiteSVM / Agave instruction failure string or custom code.
pub fn decode_instruction_error(err: &str) -> InstructionFailure {
    let lower = err.to_ascii_lowercase();
    if lower.contains("custom(1)")
        || lower.contains("custom program error: 0x1")
        || err.contains("\"Custom\": 1")
        || err.contains("\"Custom\":1")
        || lower.contains("custom program error: 0x1")
    {
        return InstructionFailure::Program(ProgramError::Rejected);
    }
    if let Some(code) = parse_custom_code(err) {
        return InstructionFailure::Program(decode_custom_code(code));
    }
    if lower.contains("signature") && (lower.contains("missing") || lower.contains("not signed")) {
        return InstructionFailure::MissingSignature;
    }
    InstructionFailure::Runtime(err.to_string())
}

fn parse_custom_code(err: &str) -> Option<u32> {
    for marker in ["Custom(", "custom program error: 0x", "\"Custom\":"] {
        if let Some(idx) = err.find(marker) {
            let rest = err[idx + marker.len()..].trim_start();
            let digits: String = rest
                .chars()
                .skip_while(|c| *c == ' ')
                .take_while(|c| c.is_ascii_hexdigit())
                .collect();
            if digits.is_empty() {
                continue;
            }
            let radix = if marker.contains("0x") { 16 } else { 10 };
            if let Ok(code) = u32::from_str_radix(&digits, radix) {
                return Some(code);
            }
        }
    }
    None
}

/// Account snapshot used to classify a rejection before or after execution.
#[derive(Clone, Debug)]
pub struct TransferAccounts<'a> {
    pub program_id: Address,
    pub source: Address,
    pub destination: Address,
    pub source_owner: Address,
    pub destination_owner: Address,
    pub source_signer: bool,
    pub source_writable: bool,
    pub destination_writable: bool,
    pub source_data: &'a [u8],
    pub destination_data: &'a [u8],
    pub instruction: &'a [u8],
}

/// Classify why the CTC1 program would reject this transfer, if it would.
pub fn classify_transfer(accounts: &TransferAccounts<'_>, transfer: Option<&Transfer>) -> Option<RejectReason> {
    if accounts.instruction.len() != IX_LEN {
        return Some(RejectReason::MalformedInstruction);
    }
    let decoded = match transfer {
        Some(value) => *value,
        None => match crate::transfer::decode_transfer(accounts.instruction) {
            Ok(value) => value,
            Err(_) => return Some(RejectReason::MalformedInstruction),
        },
    };
    if accounts.source == accounts.destination {
        return Some(RejectReason::AccountAlias);
    }
    if !accounts.source_signer {
        return Some(RejectReason::MissingSigner);
    }
    if !accounts.source_writable || !accounts.destination_writable {
        return Some(RejectReason::NotWritable);
    }
    if accounts.source_owner != accounts.program_id || accounts.destination_owner != accounts.program_id
    {
        return Some(RejectReason::WrongOwner);
    }
    let source = match decode_cell(accounts.source_data) {
        Ok(cell) => cell,
        Err(_) => return Some(RejectReason::InvalidCell),
    };
    let destination = match decode_cell(accounts.destination_data) {
        Ok(cell) => cell,
        Err(_) => return Some(RejectReason::InvalidCell),
    };
    classify_cells(&source, &destination, accounts.source, decoded)
}

fn classify_cells(
    source: &Cell,
    destination: &Cell,
    source_address: Address,
    transfer: Transfer,
) -> Option<RejectReason> {
    if source.authority != source_address.to_bytes() {
        return Some(RejectReason::Unauthorized);
    }
    if source.mint != destination.mint {
        return Some(RejectReason::MintMismatch);
    }
    if transfer.amount == 0 {
        return Some(RejectReason::ZeroAmount);
    }
    if transfer.epoch == 0 || source.epoch != transfer.epoch || destination.epoch != transfer.epoch {
        return Some(RejectReason::EpochMismatch);
    }
    if source.nonce != transfer.nonce {
        return Some(RejectReason::StaleNonce);
    }
    if source.nonce == u64::MAX {
        return Some(RejectReason::NonceExhausted);
    }
    if transfer.amount > source.balance {
        return Some(RejectReason::InsufficientBalance);
    }
    if destination.balance.checked_add(transfer.amount).is_none() {
        return Some(RejectReason::Overflow);
    }
    None
}
