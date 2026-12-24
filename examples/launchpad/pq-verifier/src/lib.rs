//! EXPERIMENTAL, UNAUDITED. Do not deploy with real funds behind it.
//!
//! Checks one ML-DSA-44 signature over a launchpad request and writes a verdict account that
//! `../launchpad.crust` reads. A key and a signature (3,732 bytes) do not fit in one transaction, so
//! they are first written to a stage account, as in `examples/pq-registry-gate/verifier`.
//!
//! The signed message names the cluster, this program, the curve, the new value, what it is for and the
//! request number. The launchpad compares each with its own state and accepts a request number once.
//! There is no expiry: a signed request stays usable until the curve's request number moves on.

use {
    solana_account_info::AccountInfo,
    solana_address::Address,
    solana_ml_dsa::ml_dsa_44::{Signature, VerifyingKey, PUBLIC_KEY_LEN, SIGNATURE_LEN},
    solana_program_error::{ProgramError, ProgramResult},
    solana_sha256_hasher::hashv,
};

/// The genesis hash of the cluster this build is for (`edgenet` by default, or `devnet` / `mainnet`)
/// is selected by Cargo feature at the end of this file; see BUILDING.md for the build commands.
pub const DOMAIN: &[u8] = b"crust:launchpad-request:ml-dsa-44:v1\0";
pub const STAGE_TAG: &[u8; 8] = b"crustpls";
pub const VERDICT_TAG: &[u8; 8] = b"crustplv";
/// tag, writer, key, signature
pub const STAGE_HEAD: usize = 40;
pub const STAGE_LEN: usize = STAGE_HEAD + PUBLIC_KEY_LEN + SIGNATURE_LEN;
/// tag, SHA-256 of the key, then the request: subject, value, kind (u64), epoch (u64)
pub const REQUEST_LEN: usize = 80;
pub const VERDICT_LEN: usize = 40 + REQUEST_LEN;

pub const E_ACCOUNT: u32 = 6200;
pub const E_USED: u32 = 6201;
pub const E_SIGNATURE: u32 = 6204;

#[cfg(not(feature = "no-entrypoint"))]
solana_program_entrypoint::entrypoint!(process);

fn fail<T>(code: u32) -> Result<T, ProgramError> {
    Err(ProgramError::Custom(code))
}

pub fn process(program_id: &Address, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    match data.split_first() {
        Some((0, [])) => init(program_id, accounts),
        Some((1, rest)) => write(program_id, accounts, rest),
        Some((2, rest)) => verify(program_id, accounts, rest),
        _ => Err(ProgramError::InvalidInstructionData),
    }
}

/// `[stage: writable + signer, writer: signer]`. Claims a new, zeroed stage account for `writer`.
fn init(program_id: &Address, accounts: &[AccountInfo]) -> ProgramResult {
    let [stage, writer] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    if !writer.is_signer || !stage.is_signer || stage.owner != program_id || !stage.is_writable {
        return fail(E_ACCOUNT);
    }
    let mut data = stage.try_borrow_mut_data()?;
    if data.len() != STAGE_LEN {
        return fail(E_ACCOUNT);
    }
    if data[..8] != [0; 8] {
        return fail(E_USED);
    }
    data[..8].copy_from_slice(STAGE_TAG);
    data[8..40].copy_from_slice(writer.key.as_ref());
    Ok(())
}

/// `[stage: writable, writer: signer]`, data: offset (u16), bytes. Offset 0 is the key's first byte.
fn write(program_id: &Address, accounts: &[AccountInfo], rest: &[u8]) -> ProgramResult {
    let [stage, writer] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    if rest.len() < 2 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let (offset, bytes) = rest.split_at(2);
    if !writer.is_signer || stage.owner != program_id || !stage.is_writable {
        return fail(E_ACCOUNT);
    }
    let mut data = stage.try_borrow_mut_data()?;
    if data.len() != STAGE_LEN || data[..8] != *STAGE_TAG || data[8..40] != *writer.key.as_ref() {
        return fail(E_ACCOUNT);
    }
    let start = STAGE_HEAD + u16::from_le_bytes([offset[0], offset[1]]) as usize;
    data.get_mut(start..start + bytes.len())
        .ok_or(ProgramError::InvalidInstructionData)?
        .copy_from_slice(bytes);
    Ok(())
}

/// `[stage, verdict: writable + signer]`, data: the request. Fills a new, zeroed verdict account.
fn verify(program_id: &Address, accounts: &[AccountInfo], request: &[u8]) -> ProgramResult {
    let [stage, verdict] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    if request.len() != REQUEST_LEN {
        return Err(ProgramError::InvalidInstructionData);
    }
    if stage.owner != program_id || verdict.owner != program_id || !verdict.is_signer || !verdict.is_writable {
        return fail(E_ACCOUNT);
    }
    let stage = stage.try_borrow_data()?;
    let mut out = verdict.try_borrow_mut_data()?;
    if stage.len() != STAGE_LEN || stage[..8] != *STAGE_TAG || out.len() != VERDICT_LEN {
        return fail(E_ACCOUNT);
    }
    if out[..8] != [0; 8] {
        return fail(E_USED);
    }
    let (key, signature) = stage[STAGE_HEAD..].split_at(PUBLIC_KEY_LEN);

    let mut message = [0u8; DOMAIN.len() + 64 + REQUEST_LEN];
    let mut at = 0;
    for part in [DOMAIN, GENESIS.as_ref(), program_id.as_ref(), request] {
        message[at..at + part.len()].copy_from_slice(part);
        at += part.len();
    }
    let hash = hashv(&[key]);
    let key = VerifyingKey::<false>::ref_from_bytes(key).map_err(|_| ProgramError::Custom(E_SIGNATURE))?;
    let signature = Signature::ref_from_bytes(signature).map_err(|_| ProgramError::Custom(E_SIGNATURE))?;
    if key.verify(&message, signature).is_err() {
        return fail(E_SIGNATURE);
    }

    out[..8].copy_from_slice(VERDICT_TAG);
    out[8..40].copy_from_slice(hash.as_ref());
    out[40..].copy_from_slice(request);
    Ok(())
}

/// The genesis hash of the cluster this build is for, selected by exactly one
/// Cargo feature: `edgenet` (the default), `devnet`, or `mainnet`. The values
/// are the `GENESIS` pins in `crustcli/solana_ops.py` (`mainnet` there is
/// `mainnet-beta`). Selecting two networks, or none, is a compile error, so a
/// build can never silently carry another cluster's genesis hash.
#[cfg(all(feature = "edgenet", any(feature = "devnet", feature = "mainnet")))]
compile_error!("select exactly one network feature: edgenet, devnet, or mainnet");
#[cfg(all(feature = "devnet", feature = "mainnet"))]
compile_error!("select exactly one network feature: edgenet, devnet, or mainnet");
#[cfg(not(any(feature = "edgenet", feature = "devnet", feature = "mainnet")))]
compile_error!("select exactly one network feature: edgenet, devnet, or mainnet");

#[cfg(feature = "edgenet")]
pub const GENESIS: Address = Address::from_str_const("AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC");
#[cfg(feature = "devnet")]
pub const GENESIS: Address = Address::from_str_const("EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG");
#[cfg(feature = "mainnet")]
pub const GENESIS: Address = Address::from_str_const("5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d");
