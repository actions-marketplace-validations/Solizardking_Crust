use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};

use crate::error::ClientError;
use crate::transfer::{encode_transfer, Transfer};

/// Ordered CTC1 transfer accounts: source signs and is writable; destination is writable.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AccountLayout {
    pub program_id: Address,
    pub source: Address,
    pub destination: Address,
}

impl AccountLayout {
    pub fn new(
        program_id: Address,
        source: Address,
        destination: Address,
    ) -> Result<Self, ClientError> {
        if source == destination {
            return Err(ClientError::AccountsMustDiffer);
        }
        Ok(Self {
            program_id,
            source,
            destination,
        })
    }

    pub fn metas(&self) -> Vec<AccountMeta> {
        transfer_account_metas(&self.source, &self.destination)
    }
}

/// `[source (signer, writable), destination (writable)]`.
pub fn transfer_account_metas(source: &Address, destination: &Address) -> Vec<AccountMeta> {
    vec![
        AccountMeta::new(*source, true),
        AccountMeta::new(*destination, false),
    ]
}

/// Build the typed CTC1 transfer instruction.
pub fn transfer_instruction(
    program_id: Address,
    source: Address,
    destination: Address,
    transfer: &Transfer,
) -> Result<Instruction, ClientError> {
    let layout = AccountLayout::new(program_id, source, destination)?;
    Ok(Instruction {
        program_id: layout.program_id,
        accounts: layout.metas(),
        data: encode_transfer(transfer)?.to_vec(),
    })
}
