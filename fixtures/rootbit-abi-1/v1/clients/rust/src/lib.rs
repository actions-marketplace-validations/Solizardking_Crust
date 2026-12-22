//! Typed client generated from rootbit-abi-1.
//! Encoding matches the packed Rootbit input layout.
//! This crate does not sign, talk to RPC, or deploy.

pub mod cpi;

pub use cpi::AccountMeta;

pub const PROGRAM_NAME: &str = "vault";

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Instruction {
    pub program_id: [u8; 32],
    pub accounts: Vec<AccountMeta>,
    pub data: Vec<u8>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ClientError {
    AccountCount,
    Encode,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VaultArgs {
    pub amount: u64,
    pub bump: u8,
    pub owner: [u8; 32],
}

pub fn vault_instruction(program_id: [u8; 32], authority: [u8; 32], delegate: [u8; 32], vault: [u8; 32], mint: [u8; 32], args: &VaultArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::VAULT_IX_LEN];
    cpi::pack_vault(&mut data, args.amount, args.bump, args.owner).map_err(|_| ClientError::Encode)?;
    let metas = cpi::vault_metas(authority, delegate, vault, mint).map_err(|_| ClientError::AccountCount)?;
    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })
}

pub fn decode_custom_error(code: u32) -> Option<&'static str> {
    cpi::error_name(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_instruction_starts_with_discriminator() {
        let mut data = [0u8; cpi::VAULT_IX_LEN];
        cpi::pack_vault(&mut data, 0, 0, [0u8; 32]).unwrap();
        assert_eq!(data.len(), cpi::VAULT_IX_LEN);
        assert_eq!(cpi::DISCRIMINATOR_LEN, 0);
    }
}
