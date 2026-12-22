//! EXPERIMENTAL, UNAUDITED. Local fixture only: do not deploy or fund.
//!
//! Checks one ML-DSA-44 signature over a registry intent and writes the result to a verdict
//! account that `compiler/sbpf_pq_registry_gate.py` reads.
//!
//! A key and a signature (3,732 bytes) do not fit beside the rest of a transaction, so they are
//! first written to a stage account. `Verify` reads them, and does all of the following in one
//! instruction:
//!
//! 1. hashes the key and follows its opening proof to the registry commitment, which binds the
//!    authority and the number of keys;
//! 2. rebuilds the intent (`docs/REGISTRY-INTENT-VERIFIER.md` in the registry project), with this
//!    program's own id and the pinned registry id;
//! 3. refuses an intent whose last slot has passed;
//! 4. verifies the signature (FIPS 204 pure mode, empty context);
//! 5. writes the verdict: the intent's SHA-256, the commitment, and the last slot.
//!
//! It does not read the registry. The gate compares the commitment with the live record. It keeps
//! no nonce: whoever acts on a verdict must stop it from being used twice.
//!
//! Nobody has to trust the stage: its content only matters if the signature over it is valid.
//! A verdict account must sign, so only the holder of its key can fill it, and only once.

use {
    solana_account_info::AccountInfo,
    solana_address::Address,
    solana_clock::Clock,
    solana_get_sysvar::GetSysvar,
    solana_ml_dsa::ml_dsa_44::{Signature, VerifyingKey, PUBLIC_KEY_LEN, SIGNATURE_LEN},
    solana_program_error::{ProgramError, ProgramResult},
    solana_sha256_hasher::hashv,
};

/// The CLAWD PQ key registry on Solana devnet.
pub const REGISTRY: Address = Address::from_str_const("42u3sULmoTU9FTL26CXeXnDGEHevNy6sqmVQCE4VDDFj");

pub const STAGE_TAG: &[u8; 8] = b"crustpqs";
pub const VERDICT_TAG: &[u8; 8] = b"crustpqv";
/// tag, writer, key, signature
pub const STAGE_LEN: usize = STAGE_HEAD + PUBLIC_KEY_LEN + SIGNATURE_LEN;
pub const STAGE_HEAD: usize = 40;
/// tag, valid (u64), intent digest, registry commitment, last slot (u64)
pub const VERDICT_LEN: usize = 88;

const ML_DSA_44: u16 = 0x0020;
const MAX_KEYS: usize = 8;
const MAX_STEPS: usize = 3;
const LEAF_TAG: &[u8] = b"clawd-pqkr-v1:leaf";
const NODE_TAG: &[u8] = b"clawd-pqkr-v1:node";
const ROOT_TAG: &[u8] = b"clawd-pqkr-v1:root";
const DOMAIN: &[u8] = b"clawd:registry-intent:ml-dsa-44:v1\0";
const INTENT_LEN: usize = DOMAIN.len() + 6 * 32 + 16;

/// Custom error codes.
pub const E_ACCOUNT: u32 = 6200;
pub const E_USED: u32 = 6201;
pub const E_PROOF: u32 = 6202;
pub const E_EXPIRED: u32 = 6203;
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

/// `[stage: writable, writer: signer]`. Claims a new, zeroed stage account for `writer`.
fn init(program_id: &Address, accounts: &[AccountInfo]) -> ProgramResult {
    let [stage, writer] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    // The stage signs too: otherwise someone else could claim it between creation and here.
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

/// `[stage, verdict: writable + signer]`, data: authority, genesis, action digest, nonce (u64),
/// last slot (u64), opening proof (index u8, key count u8, steps u8, then side u8 + sibling each).
fn verify(program_id: &Address, accounts: &[AccountInfo], rest: &[u8]) -> ProgramResult {
    let [stage, verdict] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    if rest.len() < 115 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let (fixed, proof) = rest.split_at(112);
    let (authority, genesis, action) = (&fixed[..32], &fixed[32..64], &fixed[64..96]);
    let (nonce, last_slot) = (&fixed[96..104], &fixed[104..112]);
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

    let Some(commitment) = open(authority, key, proof) else {
        return fail(E_PROOF);
    };
    let mut last = [0u8; 8];
    last.copy_from_slice(last_slot);
    if Clock::get()?.slot > u64::from_le_bytes(last) {
        return fail(E_EXPIRED);
    }

    let mut intent = [0u8; INTENT_LEN];
    let mut at = 0;
    for part in [
        DOMAIN, genesis, REGISTRY.as_ref(), program_id.as_ref(), authority, &commitment[..], action, nonce, last_slot,
    ] {
        intent[at..at + part.len()].copy_from_slice(part);
        at += part.len();
    }
    let key = VerifyingKey::<false>::ref_from_bytes(key).map_err(|_| ProgramError::Custom(E_SIGNATURE))?;
    let signature = Signature::ref_from_bytes(signature).map_err(|_| ProgramError::Custom(E_SIGNATURE))?;
    if key.verify(&intent, signature).is_err() {
        return fail(E_SIGNATURE);
    }

    out[..8].copy_from_slice(VERDICT_TAG);
    out[8..16].copy_from_slice(&1u64.to_le_bytes());
    out[16..48].copy_from_slice(hashv(&[&intent]).as_ref());
    out[48..80].copy_from_slice(&commitment);
    out[80..88].copy_from_slice(last_slot);
    Ok(())
}

/// The registry commitment that `key` opens to, or `None` if the proof is not the canonical one
/// for its index and key count.
pub fn open(authority: &[u8], key: &[u8], proof: &[u8]) -> Option<[u8; 32]> {
    let (&[index, count, steps], mut rest) = proof.split_first_chunk::<3>()?;
    let (mut i, mut n) = (index as usize, count as usize);
    if n == 0 || n > MAX_KEYS || i >= n || steps as usize > MAX_STEPS || rest.len() != 33 * steps as usize {
        return None;
    }
    let mut acc = hashv(&[LEAF_TAG, &ML_DSA_44.to_le_bytes(), &(key.len() as u32).to_le_bytes(), key]).to_bytes();
    while n > 1 {
        // The last node of an odd level moves up unchanged and has no step.
        if i ^ 1 < n {
            let (step, tail) = rest.split_first_chunk::<33>()?;
            let left = i & 1 == 1;
            if step[0] != left as u8 {
                return None;
            }
            let sibling = &step[1..];
            acc = if left { hashv(&[NODE_TAG, sibling, &acc]) } else { hashv(&[NODE_TAG, &acc, sibling]) }.to_bytes();
            rest = tail;
        }
        i /= 2;
        n = n.div_ceil(2);
    }
    rest.is_empty().then(|| hashv(&[ROOT_TAG, authority, &[count], &acc]).to_bytes())
}
