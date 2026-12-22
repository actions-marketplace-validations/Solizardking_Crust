//! Typed client for the classical CTC1 transfer instruction.
//!
//! Encoding matches [`sdk/ctc1/abi.json`](../../ctc1/abi.json) and the
//! TypeScript client in `sdk/ctc1`. This crate does not sign, talk to RPC,
//! mint, burn, or deploy.

mod abi;
mod cell;
mod error;
mod instruction;
mod transfer;

pub use abi::{
    ACCOUNT_DESTINATION, ACCOUNT_SOURCE, CELL_LEN, CLASSICAL_MODE, EPOCH_OFFSET, IX_LEN, MAGIC,
    PROGRAM_NAME, REJECT_CUSTOM_CODE,
};
pub use cell::{decode_cell, encode_cell, inspect_balances, Cell, CellBalances};
pub use error::{
    classify_transfer, decode_custom_code, decode_instruction_error, ClientError, InstructionFailure,
    ProgramError, RejectReason, TransferAccounts,
};
pub use instruction::{transfer_account_metas, transfer_instruction, AccountLayout};
pub use transfer::{decode_transfer, encode_transfer, Transfer};

pub use solana_address::Address;
pub use solana_instruction::{AccountMeta, Instruction};

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_cell() -> Cell {
        Cell {
            mint: [7u8; 32],
            authority: [1u8; 32],
            balance: 100,
            nonce: 0,
            epoch: 1,
        }
    }

    #[test]
    fn transfer_bytes_match_abi() {
        let encoded = encode_transfer(&Transfer {
            amount: 30,
            nonce: 0,
            epoch: 1,
        })
        .unwrap();
        let mut expected = [0u8; 24];
        expected[0..8].copy_from_slice(&30u64.to_le_bytes());
        expected[8..16].copy_from_slice(&0u64.to_le_bytes());
        expected[16..24].copy_from_slice(&1u64.to_le_bytes());
        assert_eq!(encoded, expected);
        assert_eq!(decode_transfer(&encoded).unwrap().amount, 30);
    }

    #[test]
    fn rejects_zero_amount_and_epoch() {
        assert_eq!(
            encode_transfer(&Transfer {
                amount: 0,
                nonce: 0,
                epoch: 1
            }),
            Err(ClientError::AmountMustBePositive)
        );
        assert_eq!(
            encode_transfer(&Transfer {
                amount: 1,
                nonce: 0,
                epoch: 0
            }),
            Err(ClientError::InvalidEpoch)
        );
    }

    #[test]
    fn cell_roundtrip_and_balances() {
        let cell = sample_cell();
        let encoded = encode_cell(&cell).unwrap();
        assert_eq!(&encoded[..4], MAGIC);
        assert_eq!(decode_cell(&encoded).unwrap(), cell);
        let dest = encode_cell(&Cell {
            balance: 50,
            authority: [2u8; 32],
            ..cell.clone()
        })
        .unwrap();
        let view = inspect_balances(&encoded, &dest).unwrap();
        assert_eq!(view.source_balance, 100);
        assert_eq!(view.destination_balance, 50);
        assert_eq!(view.source_nonce, 0);
    }

    #[test]
    fn account_metas_match_abi_order() {
        let program = Address::new_from_array([9u8; 32]);
        let source = Address::new_from_array([1u8; 32]);
        let dest = Address::new_from_array([2u8; 32]);
        let ix = transfer_instruction(
            program,
            source,
            dest,
            &Transfer {
                amount: 30,
                nonce: 0,
                epoch: 1,
            },
        )
        .unwrap();
        assert_eq!(ix.accounts.len(), 2);
        assert_eq!(ix.accounts[0].pubkey, source);
        assert!(ix.accounts[0].is_signer && ix.accounts[0].is_writable);
        assert_eq!(ix.accounts[1].pubkey, dest);
        assert!(!ix.accounts[1].is_signer && ix.accounts[1].is_writable);
        assert!(transfer_instruction(
            program,
            source,
            source,
            &Transfer {
                amount: 1,
                nonce: 0,
                epoch: 1
            }
        )
        .is_err());
    }

    #[test]
    fn maps_custom_one_to_rejected() {
        assert_eq!(decode_custom_code(1), ProgramError::Rejected);
        assert_eq!(
            decode_instruction_error("Error processing Instruction 0: Custom(1)"),
            InstructionFailure::Program(ProgramError::Rejected)
        );
        assert_eq!(
            decode_instruction_error("custom program error: 0x10"),
            InstructionFailure::Program(ProgramError::UnknownCustom(16))
        );
        assert_eq!(
            decode_instruction_error("{\"Custom\":10}"),
            InstructionFailure::Program(ProgramError::UnknownCustom(10))
        );
        assert_eq!(
            decode_custom_code(7),
            ProgramError::UnknownCustom(7)
        );
    }
}
