#![no_std]
#![allow(dead_code)]
//! no_std CPI helpers generated from rootbit-abi-1.
//! Compatible with solana-program / Anchor CPI: pack bytes and metas only.

pub const PROGRAM_NAME: &str = "vault";
pub const DISCRIMINATOR_LEN: usize = 0;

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

pub const VAULT_IX_LEN: usize = 41;

pub fn pack_vault(out: &mut [u8], amount: u64, bump: u8, owner: [u8; 32]) -> Result<usize, CpiError> {
    if out.len() < VAULT_IX_LEN { return Err(CpiError::BufferTooSmall); }
    out[0..8].copy_from_slice(&amount.to_le_bytes());
    out[8..9].copy_from_slice(&bump.to_le_bytes());
    out[9..41].copy_from_slice(&owner);
    Ok(VAULT_IX_LEN)
}

pub fn vault_metas(authority: [u8; 32], delegate: [u8; 32], vault: [u8; 32], mint: [u8; 32]) -> Result<[AccountMeta; 4], CpiError> {
    Ok([
        AccountMeta { pubkey: authority, is_signer: true, is_writable: true },
        AccountMeta { pubkey: delegate, is_signer: true, is_writable: false },
        AccountMeta { pubkey: vault, is_signer: false, is_writable: true },
        AccountMeta { pubkey: mint, is_signer: false, is_writable: false },
    ])
}

pub fn error_name(code: u32) -> Option<&'static str> {
    match code {
        16 => Some("unauthorized"),
        17 => Some("insufficient_funds"),
        18 => Some("invalid_amount"),
        _ => None,
    }
}
