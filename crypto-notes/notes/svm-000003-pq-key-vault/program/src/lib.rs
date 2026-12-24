//! # pq-key-vault (unaudited)
//!
//! A SOL vault that a stolen or quantum-forged Ed25519 key cannot spend.
//!
//! * **The address is a hash of the post-quantum key.** The vault PDA's seed is
//!   SHA-256 over the whole policy: signature scheme version, cluster, public key,
//!   classical authority and cutover slot. Anyone may initialise a vault, but only with
//!   the policy its address already commits to.
//! * **Every withdrawal carries an FN-DSA-512 signature checked on chain**, by
//!   CPI to the verifier program fixed at compile time (`VERIFIER`). There is
//!   no operator, attester, admin, rotation or recovery path around it.
//! * **Hybrid until a cutover slot.** Before `cutover` the classical authority
//!   must also sign. From `cutover` on, the FN-DSA signature is sufficient.
//!   `cutover = 0` means post-quantum only from the start.
//!
//! To change keys, or to move to final FIPS 206 when it exists, withdraw to a new
//! vault. Keys are never converted between formats. The account is never closed, so
//! the nonce never resets and an old signature can never become valid again.
//!
//! Nothing here protects the transaction fee payer, which Solana requires to be
//! an Ed25519 account. The fee payer has no authority over the vault: anyone may
//! relay a signed withdrawal, and can only relay it as signed.
#![allow(unexpected_cfgs)]

use solana_account_info::AccountInfo;
use solana_address::Address;
use solana_clock::Clock;
use solana_cpi::{invoke, invoke_signed};
use solana_get_sysvar::GetSysvar as _;
use solana_instruction::Instruction;
use solana_program_error::{ProgramError, ProgramResult};
use solana_rent::Rent;
use solana_sha256_hasher::hashv;
use solana_system_interface::{instruction as system, program::ID as SYSTEM};

/// The FN-DSA-512 verifier (lean-svm `Examples.FnDsa512Verify`). Compiled in, so
/// no instruction or account can substitute another one. It must be immutable
/// before a vault holds funds: whoever can upgrade it can empty every vault.
pub const VERIFIER: Address = Address::from_str_const(env!(
    "PQ_VERIFIER_ID",
    "set PQ_VERIFIER_ID to the deployed FN-DSA-512 verifier's program id"
));

pub const PK_LEN: usize = 897;
pub const SIG_LEN: usize = 666;
pub const VAULT_SEED: &[u8] = b"pq-key-vault";
/// The one signature format a vault of this program accepts: `fn-dsa` 0.4.0's
/// pre-standard FN-DSA-512. It is not Falcon round-3 and not FIPS 206, which is not
/// final. The name is part of the address and of every signed message, so a program
/// for another format has other addresses and no signature carries over.
pub const SCHEME: &[u8] = b"fn-dsa-draft-0.4.0";
pub const POLICY_TAG: &[u8] = b"PQ-KEY-VAULT-POLICY-V1";
pub const WITHDRAW_TAG: &[u8] = b"PQ-KEY-VAULT-WITHDRAW-V1";
/// FN-DSA domain-separation context.
pub const SIGN_CTX: &[u8] = b"PQ-KEY-VAULT-V1/fn-dsa-draft-0.4.0";

pub const DISCRIMINATOR: [u8; 8] = *b"PQKVLT01";
// Account: discriminator 8 | bump 1 | nonce 8 | policy (genesis 32 | authority 32 | cutover 8 | pk 897)
const BUMP: usize = 8;
const NONCE: usize = 9;
const POLICY: usize = 17;
/// Policy bytes, stored verbatim: genesis 32 | authority 32 | cutover u64 LE | pk 897.
pub const POLICY_LEN: usize = 32 + 32 + 8 + PK_LEN;
pub const VAULT_LEN: usize = POLICY + POLICY_LEN;

pub const IX_INITIALIZE: u8 = 0;
pub const IX_WITHDRAW: u8 = 1;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u32)]
pub enum VaultError {
    BadInstruction = 100,
    BadVaultAddress = 101,
    BadVaultAccount = 102,
    BadVerifier = 103,
    BadDestination = 104,
    AuthorityRequired = 105,
    Expired = 106,
    InsufficientFunds = 107,
    Overflow = 108,
    /// Not a public key in this program's format, so nothing could ever be spent.
    BadPublicKey = 109,
}

impl From<VaultError> for ProgramError {
    fn from(e: VaultError) -> Self {
        ProgramError::Custom(e as u32)
    }
}

/// The 32-byte seed a vault address commits to.
pub fn policy_hash(policy: &[u8]) -> [u8; 32] {
    hashv(&[POLICY_TAG, SCHEME, policy]).to_bytes()
}

pub fn vault_address(program_id: &Address, policy: &[u8]) -> (Address, u8) {
    Address::find_program_address(&[VAULT_SEED, &policy_hash(policy)], program_id)
}

/// The message the FN-DSA key signs. The program always rebuilds it itself.
pub fn withdraw_message(
    program_id: &Address,
    vault: &Address,
    genesis: &[u8],
    nonce: u64,
    expires_at_slot: u64,
    destination: &Address,
    amount: u64,
) -> Vec<u8> {
    let mut m = Vec::with_capacity(WITHDRAW_TAG.len() + 4 * 32 + 3 * 8);
    m.extend_from_slice(WITHDRAW_TAG);
    m.extend_from_slice(program_id.as_ref());
    m.extend_from_slice(vault.as_ref());
    m.extend_from_slice(genesis);
    m.extend_from_slice(&nonce.to_le_bytes());
    m.extend_from_slice(&expires_at_slot.to_le_bytes());
    m.extend_from_slice(destination.as_ref());
    m.extend_from_slice(&amount.to_le_bytes());
    m
}

/// The authorization rule proved in `spec/pq_key_vault.crust`, minus the
/// signature itself: the classical leg is needed only before the cutover.
pub fn classical_leg_ok(slot: u64, cutover: u64, authority_signed: bool) -> bool {
    slot >= cutover || authority_signed
}

#[cfg(not(feature = "no-entrypoint"))]
solana_program_entrypoint::entrypoint!(process);

pub fn process(program_id: &Address, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    match data.split_first() {
        Some((&IX_INITIALIZE, policy)) if policy.len() == POLICY_LEN => initialize(program_id, accounts, policy),
        Some((&IX_WITHDRAW, rest)) if rest.len() == 16 + SIG_LEN => withdraw(program_id, accounts, rest),
        _ => Err(VaultError::BadInstruction.into()),
    }
}

/// Whether the verifier would decode `pk`: header 0x09, then 512 little-endian
/// 14-bit fields, each below q. A Falcon round-3 key packs them big-endian, so it
/// fails here with probability 1 - (q / 2^14)^512, about 1 - 10^-64.
pub fn public_key_decodes(pk: &[u8]) -> bool {
    pk.len() == PK_LEN
        && pk[0] == 0x09
        && pk[1..].chunks_exact(7).all(|c| {
            let v = c.iter().rev().fold(0u64, |v, b| v << 8 | *b as u64);
            (0..4).all(|i| (v >> (14 * i)) & 0x3fff < 12289)
        })
}

/// Accounts: `[signer, writable] payer`, `[writable] vault`, `[] system program`.
fn initialize(program_id: &Address, accounts: &[AccountInfo], policy: &[u8]) -> ProgramResult {
    let [payer, vault, system_program, ..] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    if system_program.key != &SYSTEM {
        return Err(ProgramError::IncorrectProgramId);
    }
    if !public_key_decodes(&policy[POLICY_LEN - PK_LEN..]) {
        return Err(VaultError::BadPublicKey.into());
    }
    let hash = policy_hash(policy);
    let (pda, bump) = Address::find_program_address(&[VAULT_SEED, &hash], program_id);
    if vault.key != &pda {
        return Err(VaultError::BadVaultAddress.into());
    }
    if vault.owner != &SYSTEM || !vault.data_is_empty() {
        return Err(ProgramError::AccountAlreadyInitialized);
    }
    // The address can be funded before it is initialised, so top it up rather
    // than `create_account`, which fails on any account that holds lamports.
    let need = Rent::get()?.minimum_balance(VAULT_LEN).saturating_sub(vault.lamports());
    if need > 0 {
        invoke(&system::transfer(payer.key, vault.key, need), &[payer.clone(), vault.clone()])?;
    }
    let seeds: &[&[u8]] = &[VAULT_SEED, &hash, &[bump]];
    invoke_signed(&system::allocate(vault.key, VAULT_LEN as u64), core::slice::from_ref(vault), &[seeds])?;
    invoke_signed(&system::assign(vault.key, program_id), core::slice::from_ref(vault), &[seeds])?;

    let mut d = vault.try_borrow_mut_data()?;
    d[..8].copy_from_slice(&DISCRIMINATOR);
    d[BUMP] = bump;
    d[NONCE..NONCE + 8].fill(0);
    d[POLICY..].copy_from_slice(policy);
    Ok(())
}

/// Accounts: `[writable] vault`, `[writable] destination`, `[] verifier`, and
/// before the cutover `[signer] authority`.
/// Data after the tag: amount u64 LE | expires_at_slot u64 LE | signature 666.
///
/// An `amount` of 0 is allowed. It proves on chain that the key can spend before
/// the vault is funded, and it burns a nonce to cancel an outstanding signature.
fn withdraw(program_id: &Address, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let [vault, destination, verifier, rest @ ..] = accounts else {
        return Err(ProgramError::NotEnoughAccountKeys);
    };
    let amount = read_u64(data, 0);
    let expires_at_slot = read_u64(data, 8);
    let sig = &data[16..];

    // Only `initialize` creates accounts owned by this program, and only at the
    // address its policy hashes to.
    if vault.owner != program_id || !vault.is_writable || vault.data_len() != VAULT_LEN {
        return Err(VaultError::BadVaultAccount.into());
    }
    if verifier.key != &VERIFIER {
        return Err(VaultError::BadVerifier.into());
    }
    if destination.key == vault.key || !destination.is_writable {
        return Err(VaultError::BadDestination.into());
    }

    let nonce;
    let verify = {
        let d = vault.try_borrow_data()?;
        if d[..8] != DISCRIMINATOR {
            return Err(VaultError::BadVaultAccount.into());
        }
        let (genesis, p) = d[POLICY..].split_at(32);
        let (authority, p) = p.split_at(32);
        let (cutover, pk) = p.split_at(8);
        nonce = read_u64(&d, NONCE);

        let slot = Clock::get()?.slot;
        if slot > expires_at_slot {
            return Err(VaultError::Expired.into());
        }
        let authority_signed = rest.first().is_some_and(|a| a.is_signer && a.key.as_ref() == authority);
        if !classical_leg_ok(slot, read_u64(cutover, 0), authority_signed) {
            return Err(VaultError::AuthorityRequired.into());
        }

        let msg = withdraw_message(program_id, vault.key, genesis, nonce, expires_at_slot, destination.key, amount);
        let mut ix = Vec::with_capacity(PK_LEN + SIG_LEN + 1 + SIGN_CTX.len() + msg.len());
        ix.extend_from_slice(pk);
        ix.extend_from_slice(sig);
        ix.push(SIGN_CTX.len() as u8);
        ix.extend_from_slice(SIGN_CTX);
        ix.extend_from_slice(&msg);
        Instruction { program_id: VERIFIER, accounts: vec![], data: ix }
    };
    // Fails the whole transaction unless the signature is valid.
    invoke(&verify, core::slice::from_ref(verifier))?;

    let floor = Rent::get()?.minimum_balance(VAULT_LEN);
    let left = vault.lamports().checked_sub(amount).filter(|l| *l >= floor).ok_or(VaultError::InsufficientFunds)?;
    let credited = destination.lamports().checked_add(amount).ok_or(VaultError::Overflow)?;
    let next = nonce.checked_add(1).ok_or(VaultError::Overflow)?;
    vault.try_borrow_mut_data()?[NONCE..NONCE + 8].copy_from_slice(&next.to_le_bytes());
    **vault.try_borrow_mut_lamports()? = left;
    **destination.try_borrow_mut_lamports()? = credited;
    Ok(())
}

fn read_u64(d: &[u8], at: usize) -> u64 {
    let mut b = [0u8; 8];
    b.copy_from_slice(&d[at..at + 8]);
    u64::from_le_bytes(b)
}
