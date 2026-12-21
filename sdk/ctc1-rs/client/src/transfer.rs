use crate::abi::{AMOUNT_OFFSET, IX_EPOCH_OFFSET, IX_LEN, IX_NONCE_OFFSET};
use crate::error::ClientError;

/// 24-byte CTC1 transfer: amount, expected source nonce, expected epoch.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Transfer {
    pub amount: u64,
    pub nonce: u64,
    pub epoch: u64,
}

fn read_u64(data: &[u8], offset: usize) -> u64 {
    u64::from_le_bytes(data[offset..offset + 8].try_into().expect("u64 word"))
}

/// Encode a transfer. Amount and epoch must be positive, matching the TS client.
pub fn encode_transfer(transfer: &Transfer) -> Result<[u8; IX_LEN], ClientError> {
    if transfer.amount == 0 {
        return Err(ClientError::AmountMustBePositive);
    }
    if transfer.epoch == 0 {
        return Err(ClientError::InvalidEpoch);
    }
    let mut out = [0u8; IX_LEN];
    out[AMOUNT_OFFSET..AMOUNT_OFFSET + 8].copy_from_slice(&transfer.amount.to_le_bytes());
    out[IX_NONCE_OFFSET..IX_NONCE_OFFSET + 8].copy_from_slice(&transfer.nonce.to_le_bytes());
    out[IX_EPOCH_OFFSET..IX_EPOCH_OFFSET + 8].copy_from_slice(&transfer.epoch.to_le_bytes());
    Ok(out)
}

/// Decode a 24-byte transfer without applying the client's positivity checks.
pub fn decode_transfer(bytes: &[u8]) -> Result<Transfer, ClientError> {
    if bytes.len() != IX_LEN {
        return Err(ClientError::InvalidInstructionLength { got: bytes.len() });
    }
    Ok(Transfer {
        amount: read_u64(bytes, AMOUNT_OFFSET),
        nonce: read_u64(bytes, IX_NONCE_OFFSET),
        epoch: read_u64(bytes, IX_EPOCH_OFFSET),
    })
}
