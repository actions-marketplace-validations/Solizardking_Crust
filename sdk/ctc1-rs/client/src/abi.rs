//! CTC1 classical transfer ABI constants. Keep in lockstep with sdk/ctc1/abi.json.

pub const PROGRAM_NAME: &str = "ctc1-classical-transfer";
pub const MAGIC: &[u8; 4] = b"CTC1";
pub const CLASSICAL_MODE: u8 = 0;
pub const CELL_LEN: usize = 96;
pub const IX_LEN: usize = 24;
pub const REJECT_CUSTOM_CODE: u32 = 1;

pub const MODE_OFFSET: usize = 4;
pub const RESERVED_OFFSET: usize = 5;
pub const RESERVED_LEN: usize = 3;
pub const MINT_OFFSET: usize = 8;
pub const AUTHORITY_OFFSET: usize = 40;
pub const BALANCE_OFFSET: usize = 72;
pub const NONCE_OFFSET: usize = 80;
pub const EPOCH_OFFSET: usize = 88;

pub const AMOUNT_OFFSET: usize = 0;
pub const IX_NONCE_OFFSET: usize = 8;
pub const IX_EPOCH_OFFSET: usize = 16;

pub const ACCOUNT_SOURCE: usize = 0;
pub const ACCOUNT_DESTINATION: usize = 1;
