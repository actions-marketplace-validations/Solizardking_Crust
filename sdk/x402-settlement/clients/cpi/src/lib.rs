#![no_std]
#![allow(dead_code)]
//! no_std CPI helpers generated from crust/anchor-abi/v1.
//! Compatible with solana-program / Anchor CPI: pack bytes and metas only.

pub const PROGRAM_NAME: &str = "x402_settlement";
pub const DISCRIMINATOR_LEN: usize = 8;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AccountMeta {
    pub pubkey: [u8; 32],
    pub is_signer: bool,
    pub is_writable: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CpiError {
    BufferTooSmall,
    AccountCount,
}

pub const INITIALIZE_DISCRIMINATOR: [u8; 8] = [175, 175, 109, 31, 13, 152, 155, 237];
pub const INITIALIZE_IX_LEN: usize = 10;

pub fn pack_initialize(out: &mut [u8], fee_rate: u16) -> Result<usize, CpiError> {
    if out.len() < INITIALIZE_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[..8].copy_from_slice(&INITIALIZE_DISCRIMINATOR);
    out[8..10].copy_from_slice(&fee_rate.to_le_bytes());
    Ok(INITIALIZE_IX_LEN)
}

pub fn initialize_metas(settlement_state: [u8; 32], authority: [u8; 32], system_program: [u8; 32]) -> Result<[AccountMeta; 3], CpiError> {
    Ok([
        AccountMeta { pubkey: settlement_state, is_signer: false, is_writable: true },
        AccountMeta { pubkey: authority, is_signer: true, is_writable: true },
        AccountMeta { pubkey: system_program, is_signer: false, is_writable: false },
    ])
}

pub const CREATE_ESCROW_DISCRIMINATOR: [u8; 8] = [253, 215, 165, 116, 36, 108, 68, 80];
pub const CREATE_ESCROW_IX_LEN: usize = 160;

pub fn pack_create_escrow(out: &mut [u8], amount: u64, recipient: [u8; 32], mint: [u8; 32], arbiter: [u8; 32], payment_nonce: u64, expires_at: u64, signature_hash: [u8; 32]) -> Result<usize, CpiError> {
    if out.len() < CREATE_ESCROW_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[..8].copy_from_slice(&CREATE_ESCROW_DISCRIMINATOR);
    out[8..16].copy_from_slice(&amount.to_le_bytes());
    out[16..48].copy_from_slice(&recipient);
    out[48..80].copy_from_slice(&mint);
    out[80..112].copy_from_slice(&arbiter);
    out[112..120].copy_from_slice(&payment_nonce.to_le_bytes());
    out[120..128].copy_from_slice(&expires_at.to_le_bytes());
    out[128..160].copy_from_slice(&signature_hash);
    Ok(CREATE_ESCROW_IX_LEN)
}

pub fn create_escrow_metas(escrow: [u8; 32], sender: [u8; 32], sender_token: [u8; 32], escrow_token: [u8; 32], settlement_state: [u8; 32], token_program: [u8; 32], system_program: [u8; 32]) -> Result<[AccountMeta; 7], CpiError> {
    Ok([
        AccountMeta { pubkey: escrow, is_signer: false, is_writable: true },
        AccountMeta { pubkey: sender, is_signer: true, is_writable: true },
        AccountMeta { pubkey: sender_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: escrow_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: settlement_state, is_signer: false, is_writable: true },
        AccountMeta { pubkey: token_program, is_signer: false, is_writable: false },
        AccountMeta { pubkey: system_program, is_signer: false, is_writable: false },
    ])
}

pub const RELEASE_ESCROW_DISCRIMINATOR: [u8; 8] = [146, 253, 129, 233, 20, 145, 181, 206];
pub const RELEASE_ESCROW_IX_LEN: usize = 40;

pub fn pack_release_escrow(out: &mut [u8], signature_hash: [u8; 32]) -> Result<usize, CpiError> {
    if out.len() < RELEASE_ESCROW_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[..8].copy_from_slice(&RELEASE_ESCROW_DISCRIMINATOR);
    out[8..40].copy_from_slice(&signature_hash);
    Ok(RELEASE_ESCROW_IX_LEN)
}

pub fn release_escrow_metas(escrow: [u8; 32], escrow_token: [u8; 32], recipient_token: [u8; 32], treasury_token: [u8; 32], caller: [u8; 32], settlement_state: [u8; 32], settled_nonce: [u8; 32], token_program: [u8; 32]) -> Result<[AccountMeta; 8], CpiError> {
    Ok([
        AccountMeta { pubkey: escrow, is_signer: false, is_writable: true },
        AccountMeta { pubkey: escrow_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: recipient_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: treasury_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: caller, is_signer: true, is_writable: false },
        AccountMeta { pubkey: settlement_state, is_signer: false, is_writable: false },
        AccountMeta { pubkey: settled_nonce, is_signer: false, is_writable: true },
        AccountMeta { pubkey: token_program, is_signer: false, is_writable: false },
    ])
}

pub const REFUND_ESCROW_DISCRIMINATOR: [u8; 8] = [107, 186, 89, 99, 26, 194, 23, 204];
pub const REFUND_ESCROW_IX_LEN: usize = 8;

pub fn pack_refund_escrow(out: &mut [u8]) -> Result<usize, CpiError> {
    if out.len() < REFUND_ESCROW_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[..8].copy_from_slice(&REFUND_ESCROW_DISCRIMINATOR);
    Ok(REFUND_ESCROW_IX_LEN)
}

pub fn refund_escrow_metas(escrow: [u8; 32], sender: [u8; 32], sender_token: [u8; 32], escrow_token: [u8; 32], token_program: [u8; 32]) -> Result<[AccountMeta; 5], CpiError> {
    Ok([
        AccountMeta { pubkey: escrow, is_signer: false, is_writable: true },
        AccountMeta { pubkey: sender, is_signer: true, is_writable: true },
        AccountMeta { pubkey: sender_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: escrow_token, is_signer: false, is_writable: true },
        AccountMeta { pubkey: token_program, is_signer: false, is_writable: false },
    ])
}

pub const RECORD_PAYMENT_DISCRIMINATOR: [u8; 8] = [226, 154, 10, 27, 9, 14, 148, 137];
pub const RECORD_PAYMENT_IX_LEN: usize = 192;

pub fn pack_record_payment(out: &mut [u8], from_agent: [u8; 32], to_agent: [u8; 32], mint: [u8; 32], pay_to: [u8; 32], amount: u64, required_amount: u64, payment_nonce: u64, signature_hash: [u8; 32]) -> Result<usize, CpiError> {
    if out.len() < RECORD_PAYMENT_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[..8].copy_from_slice(&RECORD_PAYMENT_DISCRIMINATOR);
    out[8..40].copy_from_slice(&from_agent);
    out[40..72].copy_from_slice(&to_agent);
    out[72..104].copy_from_slice(&mint);
    out[104..136].copy_from_slice(&pay_to);
    out[136..144].copy_from_slice(&amount.to_le_bytes());
    out[144..152].copy_from_slice(&required_amount.to_le_bytes());
    out[152..160].copy_from_slice(&payment_nonce.to_le_bytes());
    out[160..192].copy_from_slice(&signature_hash);
    Ok(RECORD_PAYMENT_IX_LEN)
}

pub fn record_payment_metas(payment_record: [u8; 32], settled_nonce: [u8; 32], payer: [u8; 32], settlement_state: [u8; 32], system_program: [u8; 32]) -> Result<[AccountMeta; 5], CpiError> {
    Ok([
        AccountMeta { pubkey: payment_record, is_signer: false, is_writable: true },
        AccountMeta { pubkey: settled_nonce, is_signer: false, is_writable: true },
        AccountMeta { pubkey: payer, is_signer: true, is_writable: true },
        AccountMeta { pubkey: settlement_state, is_signer: false, is_writable: true },
        AccountMeta { pubkey: system_program, is_signer: false, is_writable: false },
    ])
}

pub fn error_name(code: u32) -> Option<&'static str> {
    match code {
        6000 => Some("EscrowAlreadyProcessed"),
        6001 => Some("UnauthorizedRelease"),
        6002 => Some("RecipientOwnerMismatch"),
        6003 => Some("NonceAlreadySettled"),
        6004 => Some("RefundTooEarly"),
        6005 => Some("RefundDestinationMismatch"),
        6006 => Some("AmountMismatch"),
        6007 => Some("MintMismatch"),
        6008 => Some("PayToMismatch"),
        6009 => Some("ZeroAmount"),
        6010 => Some("FeeOverflow"),
        6011 => Some("ExpiredEscrow"),
        _ => None,
    }
}
