use crate::abi::{
    AUTHORITY_OFFSET, BALANCE_OFFSET, CELL_LEN, CLASSICAL_MODE, EPOCH_OFFSET, MAGIC, MINT_OFFSET,
    MODE_OFFSET, NONCE_OFFSET, RESERVED_LEN, RESERVED_OFFSET,
};
use crate::error::ClientError;

/// 96-byte classical CTC1 balance cell.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Cell {
    pub mint: [u8; 32],
    pub authority: [u8; 32],
    pub balance: u64,
    pub nonce: u64,
    pub epoch: u64,
}

/// Source and destination balances plus the source nonce.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CellBalances {
    pub source_balance: u64,
    pub destination_balance: u64,
    pub source_nonce: u64,
}

fn read_u64(data: &[u8], offset: usize) -> u64 {
    u64::from_le_bytes(data[offset..offset + 8].try_into().expect("u64 word"))
}

fn write_u64(data: &mut [u8], offset: usize, value: u64) {
    data[offset..offset + 8].copy_from_slice(&value.to_le_bytes());
}

fn read_bytes32(data: &[u8], offset: usize) -> [u8; 32] {
    data[offset..offset + 32].try_into().expect("32-byte field")
}

/// Encode a classical CTC1 cell. Epoch must be positive.
pub fn encode_cell(cell: &Cell) -> Result<[u8; CELL_LEN], ClientError> {
    if cell.epoch == 0 {
        return Err(ClientError::InvalidEpoch);
    }
    let mut out = [0u8; CELL_LEN];
    out[..4].copy_from_slice(MAGIC);
    out[MODE_OFFSET] = CLASSICAL_MODE;
    out[MINT_OFFSET..MINT_OFFSET + 32].copy_from_slice(&cell.mint);
    out[AUTHORITY_OFFSET..AUTHORITY_OFFSET + 32].copy_from_slice(&cell.authority);
    write_u64(&mut out, BALANCE_OFFSET, cell.balance);
    write_u64(&mut out, NONCE_OFFSET, cell.nonce);
    write_u64(&mut out, EPOCH_OFFSET, cell.epoch);
    Ok(out)
}

/// Decode a classical CTC1 cell. Rejects hybrid mode, bad headers, and epoch 0.
pub fn decode_cell(bytes: &[u8]) -> Result<Cell, ClientError> {
    if bytes.len() != CELL_LEN {
        return Err(ClientError::InvalidCellLength { got: bytes.len() });
    }
    if &bytes[..4] != MAGIC
        || bytes[MODE_OFFSET] != CLASSICAL_MODE
        || bytes[RESERVED_OFFSET..RESERVED_OFFSET + RESERVED_LEN]
            .iter()
            .any(|b| *b != 0)
    {
        return Err(ClientError::InvalidCellHeader);
    }
    let epoch = read_u64(bytes, EPOCH_OFFSET);
    if epoch == 0 {
        return Err(ClientError::InvalidEpoch);
    }
    Ok(Cell {
        mint: read_bytes32(bytes, MINT_OFFSET),
        authority: read_bytes32(bytes, AUTHORITY_OFFSET),
        balance: read_u64(bytes, BALANCE_OFFSET),
        nonce: read_u64(bytes, NONCE_OFFSET),
        epoch,
    })
}

/// Read balances and the source nonce from two encoded cells.
pub fn inspect_balances(source: &[u8], destination: &[u8]) -> Result<CellBalances, ClientError> {
    let left = decode_cell(source)?;
    let right = decode_cell(destination)?;
    Ok(CellBalances {
        source_balance: left.balance,
        destination_balance: right.balance,
        source_nonce: left.nonce,
    })
}
