//! Typed client generated from crust/anchor-abi/v1.
//! Encoding matches the Anchor discriminator and Borsh layout.
//! This crate does not sign, talk to RPC, or deploy.

pub mod cpi;

pub use cpi::AccountMeta;

pub const PROGRAM_NAME: &str = "x402_settlement";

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
pub struct InitializeArgs {
    pub fee_rate: u16,
}

pub fn initialize_instruction(program_id: [u8; 32], settlement_state: [u8; 32], authority: [u8; 32], system_program: [u8; 32], args: &InitializeArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::INITIALIZE_IX_LEN];
    cpi::pack_initialize(&mut data, args.fee_rate).map_err(|_| ClientError::Encode)?;
    let metas = cpi::initialize_metas(settlement_state, authority, system_program).map_err(|_| ClientError::AccountCount)?;
    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CreateEscrowArgs {
    pub amount: u64,
    pub recipient: [u8; 32],
    pub mint: [u8; 32],
    pub arbiter: [u8; 32],
    pub payment_nonce: u64,
    pub expires_at: u64,
    pub signature_hash: [u8; 32],
}

pub fn create_escrow_instruction(program_id: [u8; 32], escrow: [u8; 32], sender: [u8; 32], sender_token: [u8; 32], escrow_token: [u8; 32], settlement_state: [u8; 32], token_program: [u8; 32], system_program: [u8; 32], args: &CreateEscrowArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::CREATE_ESCROW_IX_LEN];
    cpi::pack_create_escrow(&mut data, args.amount, args.recipient, args.mint, args.arbiter, args.payment_nonce, args.expires_at, args.signature_hash).map_err(|_| ClientError::Encode)?;
    let metas = cpi::create_escrow_metas(escrow, sender, sender_token, escrow_token, settlement_state, token_program, system_program).map_err(|_| ClientError::AccountCount)?;
    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ReleaseEscrowArgs {
    pub signature_hash: [u8; 32],
}

pub fn release_escrow_instruction(program_id: [u8; 32], escrow: [u8; 32], escrow_token: [u8; 32], recipient_token: [u8; 32], treasury_token: [u8; 32], caller: [u8; 32], settlement_state: [u8; 32], settled_nonce: [u8; 32], token_program: [u8; 32], args: &ReleaseEscrowArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::RELEASE_ESCROW_IX_LEN];
    cpi::pack_release_escrow(&mut data, args.signature_hash).map_err(|_| ClientError::Encode)?;
    let metas = cpi::release_escrow_metas(escrow, escrow_token, recipient_token, treasury_token, caller, settlement_state, settled_nonce, token_program).map_err(|_| ClientError::AccountCount)?;
    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RefundEscrowArgs {
    pub _unused: (),
}

pub fn refund_escrow_instruction(program_id: [u8; 32], escrow: [u8; 32], sender: [u8; 32], sender_token: [u8; 32], escrow_token: [u8; 32], token_program: [u8; 32], _args: &RefundEscrowArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::REFUND_ESCROW_IX_LEN];
    cpi::pack_refund_escrow(&mut data).map_err(|_| ClientError::Encode)?;
    let metas = cpi::refund_escrow_metas(escrow, sender, sender_token, escrow_token, token_program).map_err(|_| ClientError::AccountCount)?;
    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RecordPaymentArgs {
    pub from_agent: [u8; 32],
    pub to_agent: [u8; 32],
    pub mint: [u8; 32],
    pub pay_to: [u8; 32],
    pub amount: u64,
    pub required_amount: u64,
    pub payment_nonce: u64,
    pub signature_hash: [u8; 32],
}

pub fn record_payment_instruction(program_id: [u8; 32], payment_record: [u8; 32], settled_nonce: [u8; 32], payer: [u8; 32], settlement_state: [u8; 32], system_program: [u8; 32], args: &RecordPaymentArgs) -> Result<Instruction, ClientError> {
    let mut data = [0u8; cpi::RECORD_PAYMENT_IX_LEN];
    cpi::pack_record_payment(&mut data, args.from_agent, args.to_agent, args.mint, args.pay_to, args.amount, args.required_amount, args.payment_nonce, args.signature_hash).map_err(|_| ClientError::Encode)?;
    let metas = cpi::record_payment_metas(payment_record, settled_nonce, payer, settlement_state, system_program).map_err(|_| ClientError::AccountCount)?;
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
        let mut data = [0u8; cpi::INITIALIZE_IX_LEN];
        cpi::pack_initialize(&mut data, 0).unwrap();
        assert_eq!(&data[..8], &cpi::INITIALIZE_DISCRIMINATOR);
        assert_eq!(data.len(), cpi::INITIALIZE_IX_LEN);
    }
}
