//! One escrow, its accounts, and the release instruction built by the
//! generated Rust client. Keys are derived from fixed public seeds: they are
//! test fixtures, not wallets.

use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_signer::Signer;
use x402_settlement_client::{cpi, release_escrow_instruction, ReleaseEscrowArgs};

pub const TOKEN_PROGRAM: Address =
    Address::from_str_const("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA");
pub const ESCROW_DISCRIMINATOR: [u8; 8] = [31, 213, 123, 187, 186, 22, 218, 155];
pub const STATE_DISCRIMINATOR: [u8; 8] = [32, 107, 224, 72, 68, 162, 247, 192];
pub const NONCE_DISCRIMINATOR: [u8; 8] = [31, 9, 31, 131, 42, 171, 58, 30];
pub const FAR_FUTURE: u64 = 4_102_444_800; // 2100-01-01
const RENT: u64 = 10_000_000;

pub fn program_id() -> Address {
    Address::new_from_array([42; 32])
}

pub fn key(index: u8, role: u8) -> Keypair {
    let mut seed = [role; 32];
    seed[0] = index;
    seed[1] = 0xc5;
    Keypair::new_from_array(seed)
}

/// What a case changes compared with a valid release.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Change {
    None,
    ArbiterReleases,
    ZeroFee,
    FullFee,
    Outsider,
    CallerDoesNotSign,
    WrongRecipientOwner,
    WrongMint,
    Expired,
    NonceUsed,
    AlreadyReleased,
    ZeroAmount,
    FeeOverflow,
    FeeAboveMaximum,
    WrongTreasury,
    WrongHash,
    ForeignNonce,
    EscrowNotPda,
    StateNotPda,
    DuplicateAccount,
    EscrowUnderfunded,
}

pub struct Case {
    pub name: &'static str,
    pub change: Change,
    /// `None` for an accepted release, else the custom program error.
    pub error: Option<u32>,
}

pub fn cases() -> Vec<Case> {
    let ok = |name, change| Case { name, change, error: None };
    let no = |name, change, error| Case { name, change, error: Some(error) };
    vec![
        ok("sender releases", Change::None),
        ok("arbiter releases", Change::ArbiterReleases),
        ok("zero fee", Change::ZeroFee),
        ok("fee takes the whole amount", Change::FullFee),
        no("outsider cannot release", Change::Outsider, 6001),
        no("caller must sign", Change::CallerDoesNotSign, 6001),
        no("recipient token account has another owner", Change::WrongRecipientOwner, 6002),
        no("token accounts use another mint", Change::WrongMint, 6007),
        no("escrow has expired", Change::Expired, 6011),
        no("nonce is already settled", Change::NonceUsed, 6003),
        no("escrow is already released", Change::AlreadyReleased, 6000),
        no("escrow amount is zero", Change::ZeroAmount, 6009),
        no("fee arithmetic would overflow", Change::FeeOverflow, 6010),
        no("fee rate is above 100%", Change::FeeAboveMaximum, 6010),
        no("treasury belongs to someone else", Change::WrongTreasury, 1),
        no("signature hash does not match", Change::WrongHash, 1),
        no("settled-nonce account is for another payment", Change::ForeignNonce, 1),
        no("escrow is not its PDA", Change::EscrowNotPda, 1),
        no("settlement state is not its PDA", Change::StateNotPda, 1),
        no("treasury and recipient are the same account", Change::DuplicateAccount, 1),
        // The token program refuses the first transfer and the whole transaction reverts.
        no("escrow token account is underfunded", Change::EscrowUnderfunded, 1),
    ]
}

pub struct Fixture {
    pub accounts: Vec<(Address, Account)>,
    pub instruction: Instruction,
    pub caller: Keypair,
    pub caller_signs: bool,
    /// escrow, recipient and treasury token accounts
    pub balances: [Address; 3],
    /// recipient and treasury proceeds of an accepted release
    pub payouts: (u64, u64),
}

fn token_account(mint: &Address, owner: &Address, amount: u64) -> Vec<u8> {
    let mut data = vec![0; 165];
    data[..32].copy_from_slice(mint.as_ref());
    data[32..64].copy_from_slice(owner.as_ref());
    data[64..72].copy_from_slice(&amount.to_le_bytes());
    data[108] = 1; // initialized
    data
}

fn mint_account(supply: u64) -> Vec<u8> {
    let mut data = vec![0; 82];
    data[36..44].copy_from_slice(&supply.to_le_bytes());
    data[44] = 6;
    data[45] = 1;
    data
}

pub fn build(index: u8, change: Change) -> Fixture {
    let program = program_id();
    let (sender, recipient, arbiter, authority, outsider) =
        (key(index, 1), key(index, 2), key(index, 3), key(index, 4), key(index, 5));
    let address = |role: u8| key(index, role).pubkey();
    let (mint, other_mint) = (address(6), address(7));
    let nonce = 1_000 + u64::from(index);
    let hash = [0x5a ^ index; 32];

    let amount: u64 = match change {
        Change::ZeroAmount => 0,
        Change::FeeOverflow => 1 << 62,
        _ => 1_000_000,
    };
    let fee_bps: u16 = match change {
        Change::ZeroFee => 0,
        Change::FullFee => 10_000,
        Change::FeeAboveMaximum => 10_001,
        _ => 250,
    };
    let expires_at = if change == Change::Expired { 1 } else { FAR_FUTURE };
    let status = u8::from(change == Change::AlreadyReleased);

    let mut escrow =
        Address::find_program_address(&[b"escrow", sender.pubkey().as_ref(), &nonce.to_le_bytes()], &program).0;
    if change == Change::EscrowNotPda {
        escrow = address(8);
    }
    let mut state = Address::find_program_address(&[b"settlement"], &program).0;
    if change == Change::StateNotPda {
        state = address(9);
    }
    let (escrow_token, recipient_token, mut treasury_token, settled_nonce) =
        (address(10), address(11), address(12), address(13));

    let mut escrow_data = ESCROW_DISCRIMINATOR.to_vec();
    for field in [&sender.pubkey(), &recipient.pubkey(), &arbiter.pubkey(), &mint] {
        escrow_data.extend_from_slice(field.as_ref());
    }
    escrow_data.extend_from_slice(&amount.to_le_bytes());
    escrow_data.extend_from_slice(&fee_bps.to_le_bytes());
    escrow_data.extend_from_slice(&nonce.to_le_bytes());
    escrow_data.extend_from_slice(&hash);
    escrow_data.push(status);
    for value in [7, expires_at, 0u64] {
        escrow_data.extend_from_slice(&value.to_le_bytes());
    }

    // One settlement state serves every case, so its authority is shared.
    let shared_authority = if change == Change::StateNotPda { authority.pubkey() } else { key(255, 4).pubkey() };
    let mut state_data = STATE_DISCRIMINATOR.to_vec();
    state_data.extend_from_slice(shared_authority.as_ref());
    state_data.extend_from_slice(&[0; 18]);

    let mut nonce_data = NONCE_DISCRIMINATOR.to_vec();
    let recorded = nonce + u64::from(change == Change::ForeignNonce);
    nonce_data.extend_from_slice(&recorded.to_le_bytes());
    nonce_data.extend_from_slice(&hash);
    nonce_data.push(u8::from(change == Change::NonceUsed));

    let token_mint = if change == Change::WrongMint { other_mint } else { mint };
    let recipient_owner =
        if change == Change::WrongRecipientOwner { outsider.pubkey() } else { recipient.pubkey() };
    let treasury_owner = if change == Change::WrongTreasury { outsider.pubkey() } else { shared_authority };
    let held = if change == Change::EscrowUnderfunded { amount - 1 } else { amount };

    let account = |owner: Address, data: Vec<u8>| Account {
        lamports: RENT,
        data,
        owner,
        executable: false,
        rent_epoch: u64::MAX,
    };
    let accounts = vec![
        (escrow, account(program, escrow_data)),
        (state, account(program, state_data)),
        (settled_nonce, account(program, nonce_data)),
        (mint, account(TOKEN_PROGRAM, mint_account(held))),
        (other_mint, account(TOKEN_PROGRAM, mint_account(held))),
        (escrow_token, account(TOKEN_PROGRAM, token_account(&token_mint, &escrow, held))),
        (recipient_token, account(TOKEN_PROGRAM, token_account(&token_mint, &recipient_owner, 0))),
        (treasury_token, account(TOKEN_PROGRAM, token_account(&token_mint, &treasury_owner, 0))),
    ];
    if change == Change::DuplicateAccount {
        treasury_token = recipient_token;
    }

    let caller = match change {
        Change::ArbiterReleases => arbiter,
        Change::Outsider => outsider,
        _ => sender,
    };
    let mut argument = hash;
    if change == Change::WrongHash {
        argument[0] ^= 1;
    }
    let built = release_escrow_instruction(
        program.to_bytes(),
        escrow.to_bytes(),
        escrow_token.to_bytes(),
        recipient_token.to_bytes(),
        treasury_token.to_bytes(),
        caller.pubkey().to_bytes(),
        state.to_bytes(),
        settled_nonce.to_bytes(),
        TOKEN_PROGRAM.to_bytes(),
        &ReleaseEscrowArgs { signature_hash: argument },
    )
    .expect("generated client accepts eight accounts");
    let mut instruction = convert(built.program_id, &built.accounts, built.data);
    let caller_signs = change != Change::CallerDoesNotSign;
    instruction.accounts[4].is_signer = caller_signs;

    let fee = (u128::from(amount) * u128::from(fee_bps) / 10_000) as u64;
    Fixture {
        accounts,
        instruction,
        caller,
        caller_signs,
        balances: [escrow_token, recipient_token, address(12)],
        payouts: (amount.saturating_sub(fee), fee),
    }
}

pub fn convert(program: [u8; 32], accounts: &[cpi::AccountMeta], data: Vec<u8>) -> Instruction {
    Instruction {
        program_id: Address::new_from_array(program),
        accounts: accounts
            .iter()
            .map(|meta| AccountMeta {
                pubkey: Address::new_from_array(meta.pubkey),
                is_signer: meta.is_signer,
                is_writable: meta.is_writable,
            })
            .collect(),
        data,
    }
}

pub fn token_amount(data: &[u8]) -> u64 {
    u64::from_le_bytes(data[64..72].try_into().expect("165-byte token account"))
}
