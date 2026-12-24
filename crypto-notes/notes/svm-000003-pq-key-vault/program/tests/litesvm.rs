//! Runs the built vault and the certified FN-DSA-512 verifier ELF in LiteSVM.
//! Needs VAULT_SO and FNDSA_VERIFIER_SO (check.sh sets both). Every key is
//! generated in memory and discarded.
use fn_dsa::*;
use litesvm::LiteSVM;
use pq_key_vault::*;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_transaction::Transaction;
use sv_clock::Clock;

const SOL: u64 = 1_000_000_000;
const PACKET: usize = 1232;
const GENESIS: [u8; 32] = [7; 32];
const T0: u64 = 1_000;

struct Pq {
    sk: Vec<u8>,
    pk: Vec<u8>,
}
impl Pq {
    fn new() -> Self {
        let (mut sk, mut pk) = (vec![0; sign_key_size(FN_DSA_LOGN_512)], vec![0; vrfy_key_size(FN_DSA_LOGN_512)]);
        KeyPairGeneratorStandard::default().keygen(FN_DSA_LOGN_512, &mut rand_core06::OsRng, &mut sk, &mut pk);
        Pq { sk, pk }
    }
    fn sign_ctx(&self, ctx: &[u8], m: &[u8]) -> Vec<u8> {
        let mut s = vec![0; SIG_LEN];
        SigningKeyStandard::decode(&self.sk)
            .unwrap()
            .sign(&mut rand_core06::OsRng, &DomainContext(ctx), &HASH_ID_RAW, m, &mut s)
            .unwrap();
        s
    }
}

struct Env {
    svm: LiteSVM,
    id: Address,
    payer: Keypair,
    authority: Keypair,
    pq: Pq,
    policy: Vec<u8>,
    vault: Address,
}

fn policy(genesis: [u8; 32], authority: &Address, cutover: u64, pk: &[u8]) -> Vec<u8> {
    [&genesis[..], authority.as_ref(), &cutover.to_le_bytes(), pk].concat()
}

fn budget() -> Instruction {
    let data = [&[2u8][..], &1_000_000u32.to_le_bytes()].concat();
    Instruction { program_id: solana_sdk_ids::compute_budget::ID, accounts: vec![], data }
}

/// One withdrawal; tests change single fields to get each negative case.
#[derive(Clone)]
struct W {
    signed_nonce: u64,
    signed_amount: u64,
    signed_dest: Address,
    signed_genesis: [u8; 32],
    ctx: Vec<u8>,
    amount: u64,
    dest: Address,
    expires: u64,
    verifier: Address,
    authority: bool,
}

impl Env {
    fn bare(cutover: u64) -> Self {
        let mut svm = LiteSVM::new();
        let id = Address::new_unique();
        let so = |v: &str| std::env::var(v).unwrap_or_else(|_| panic!("set {v}"));
        svm.add_program_from_file(id, so("VAULT_SO")).unwrap();
        svm.add_program_from_file(VERIFIER, so("FNDSA_VERIFIER_SO")).unwrap();
        let (payer, authority, pq) = (Keypair::new(), Keypair::new(), Pq::new());
        svm.airdrop(&payer.pubkey(), 100 * SOL).unwrap();
        let policy = policy(GENESIS, &authority.pubkey(), cutover, &pq.pk);
        let vault = vault_address(&id, &policy).0;
        let mut e = Env { svm, id, payer, authority, pq, policy, vault };
        e.slot(T0);
        e
    }
    /// Initialised, holding 10 SOL above the rent floor.
    fn new(cutover: u64) -> Self {
        let mut e = Self::bare(cutover);
        e.init().unwrap();
        e.svm.airdrop(&e.vault, 10 * SOL).unwrap();
        e
    }
    fn slot(&mut self, slot: u64) {
        let mut c: Clock = self.svm.get_sysvar();
        c.slot = slot;
        self.svm.set_sysvar(&c);
    }
    fn send(&mut self, ixs: &[Instruction], with_authority: bool) -> Result<(u64, usize), String> {
        self.svm.expire_blockhash();
        let mut signers = vec![&self.payer];
        if with_authority {
            signers.push(&self.authority);
        }
        let tx = Transaction::new_signed_with_payer(ixs, Some(&self.payer.pubkey()), &signers, self.svm.latest_blockhash());
        let size = bincode::serialized_size(&tx).unwrap() as usize;
        assert!(size <= PACKET, "{size}-byte transaction");
        self.svm.send_transaction(tx).map(|m| (m.compute_units_consumed, size)).map_err(|f| format!("{:?} {:?}", f.err, f.meta.logs))
    }
    fn init_ix(&self, vault: Address, policy: &[u8]) -> Instruction {
        Instruction {
            program_id: self.id,
            accounts: vec![
                AccountMeta::new(self.payer.pubkey(), true),
                AccountMeta::new(vault, false),
                AccountMeta::new_readonly(solana_sdk_ids::system_program::ID, false),
            ],
            data: [&[IX_INITIALIZE][..], policy].concat(),
        }
    }
    fn init(&mut self) -> Result<(u64, usize), String> {
        let ix = self.init_ix(self.vault, &self.policy.clone());
        self.send(&[ix], false)
    }
    fn w(&self, nonce: u64, amount: u64) -> W {
        let dest = Address::new_unique();
        W {
            signed_nonce: nonce,
            signed_amount: amount,
            signed_dest: dest,
            signed_genesis: GENESIS,
            ctx: SIGN_CTX.to_vec(),
            amount,
            dest,
            expires: T0 + 100,
            verifier: VERIFIER,
            authority: false,
        }
    }
    fn sig(&self, w: &W) -> Vec<u8> {
        let m = withdraw_message(&self.id, &self.vault, &w.signed_genesis, w.signed_nonce, w.expires, &w.signed_dest, w.signed_amount);
        self.pq.sign_ctx(&w.ctx, &m)
    }
    fn submit(&mut self, w: &W, sig: &[u8]) -> Result<(u64, usize), String> {
        let mut accounts =
            vec![AccountMeta::new(self.vault, false), AccountMeta::new(w.dest, false), AccountMeta::new_readonly(w.verifier, false)];
        if w.authority {
            accounts.push(AccountMeta::new_readonly(self.authority.pubkey(), true));
        }
        let data = [&[IX_WITHDRAW][..], &w.amount.to_le_bytes(), &w.expires.to_le_bytes(), sig].concat();
        let ix = Instruction { program_id: self.id, accounts, data };
        self.send(&[budget(), ix], w.authority)
    }
    fn go(&mut self, w: &W) -> Result<(u64, usize), String> {
        let s = self.sig(w);
        self.submit(w, &s)
    }
    fn lamports(&self, a: &Address) -> u64 {
        self.svm.get_account(a).map_or(0, |a| a.lamports)
    }
    fn nonce(&self) -> u64 {
        u64::from_le_bytes(self.svm.get_account(&self.vault).unwrap().data[9..17].try_into().unwrap())
    }
    /// The withdrawal fails with this program error and changes nothing.
    fn refused(&mut self, w: &W, sig: &[u8], want: &str) {
        let before = self.svm.get_account(&self.vault).unwrap();
        let e = self.submit(w, sig).expect_err("must be refused");
        assert!(e.contains(want), "wanted {want}, got {e}");
        let after = self.svm.get_account(&self.vault).unwrap();
        assert_eq!((before.lamports, before.data), (after.lamports, after.data));
        assert_eq!(self.lamports(&w.dest), 0);
    }
    fn refused_signed(&mut self, w: &W, want: &str) {
        let s = self.sig(w);
        self.refused(w, &s, want);
    }
}

fn code(e: VaultError) -> String {
    format!("Custom({})", e as u32)
}
/// The verifier's own errors: 4 malformed signature, 5 failed the norm check.
const BAD_NORM: &str = "Custom(5)";

#[test]
fn pq_only_withdrawal_fits_one_legacy_transaction() {
    let mut e = Env::bare(0);
    let (cu, size) = e.init().unwrap();
    println!("MEASURE initialize {cu} CU, {size} bytes, {VAULT_LEN}-byte account");
    e.svm.airdrop(&e.vault.clone(), 10 * SOL).unwrap();
    let before = e.lamports(&e.vault);
    let w = e.w(0, 3 * SOL);
    let (cu, size) = e.go(&w).unwrap();
    println!("MEASURE withdraw pq-only {cu} CU, {size} bytes");
    assert_eq!(e.lamports(&w.dest), 3 * SOL);
    assert_eq!(e.lamports(&e.vault), before - 3 * SOL);
    assert_eq!(e.nonce(), 1);
}

#[test]
fn hybrid_until_cutover() {
    let mut e = Env::new(T0 + 50);
    // The PQ signature alone is not enough before the cutover.
    let mut w = e.w(0, SOL);
    e.refused_signed(&w, &code(VaultError::AuthorityRequired));
    // Both legs are.
    w.authority = true;
    let (cu, size) = e.go(&w).unwrap();
    println!("MEASURE withdraw hybrid {cu} CU, {size} bytes");
    // One slot before the cutover: still both. At the cutover: PQ alone.
    let w = e.w(1, SOL);
    e.slot(T0 + 49);
    e.refused_signed(&w, &code(VaultError::AuthorityRequired));
    e.slot(T0 + 50);
    e.go(&w).unwrap();
}

#[test]
fn classical_key_alone_never_spends() {
    for cutover in [0, T0 + 50] {
        let mut e = Env::new(cutover);
        let mut w = e.w(0, SOL);
        w.authority = true;
        e.refused(&w, &[0; SIG_LEN], "Custom(4)");
        // A real FN-DSA signature by some other key.
        let m = withdraw_message(&e.id, &e.vault, &GENESIS, 0, w.expires, &w.dest, w.amount);
        let forged = Pq::new().sign_ctx(SIGN_CTX, &m);
        e.refused(&w, &forged, BAD_NORM);
    }
}

#[test]
fn a_different_classical_signer_does_not_count() {
    let mut e = Env::new(T0 + 50);
    e.authority = Keypair::new();
    let mut w = e.w(0, SOL);
    w.authority = true;
    e.refused_signed(&w, &code(VaultError::AuthorityRequired));
}

#[test]
fn every_signed_field_is_bound() {
    let mut e = Env::new(0);
    let w = e.w(0, SOL);
    let s = e.sig(&w);
    let other = Address::new_unique();
    e.refused(&W { amount: 2 * SOL, ..w.clone() }, &s, BAD_NORM);
    e.refused(&W { dest: other, ..w.clone() }, &s, BAD_NORM);
    e.refused(&W { expires: w.expires + 1, ..w.clone() }, &s, BAD_NORM);
    e.refused_signed(&W { signed_nonce: 1, ..w.clone() }, BAD_NORM);
    e.refused_signed(&W { signed_genesis: [8; 32], ..w.clone() }, BAD_NORM);
    e.refused_signed(&W { ctx: b"ZOLANA-BUNKER-MODE-V1".to_vec(), ..w.clone() }, BAD_NORM);
    let mut flipped = s.clone();
    flipped[20] ^= 1;
    e.refused(&w, &flipped, BAD_NORM);
    // The untouched original still works, so the refusals above were the binding.
    e.submit(&w, &s).unwrap();
}

#[test]
fn a_signature_spends_once() {
    let mut e = Env::new(0);
    let w = e.w(0, SOL);
    let s = e.sig(&w);
    e.submit(&w, &s).unwrap();
    let before = e.lamports(&e.vault);
    assert!(e.submit(&w, &s).unwrap_err().contains(BAD_NORM));
    assert_eq!((e.lamports(&e.vault), e.nonce()), (before, 1));
}

#[test]
fn zero_withdrawal_cancels_an_outstanding_signature() {
    let mut e = Env::new(0);
    let outstanding = e.w(0, SOL);
    let s = e.sig(&outstanding);
    let mut cancel = e.w(0, 0);
    cancel.dest = e.payer.pubkey();
    cancel.signed_dest = cancel.dest;
    e.go(&cancel).unwrap();
    e.refused(&outstanding, &s, BAD_NORM);
}

#[test]
fn expiry() {
    let mut e = Env::new(0);
    let w = e.w(0, SOL);
    e.slot(w.expires + 1);
    e.refused_signed(&w, &code(VaultError::Expired));
    e.slot(w.expires);
    e.go(&w).unwrap();
}

#[test]
fn rent_floor_is_kept_and_everything_above_it_can_leave() {
    let mut e = Env::new(0);
    let w = e.w(0, 10 * SOL + 1);
    e.refused_signed(&w, &code(VaultError::InsufficientFunds));
    let w = e.w(0, u64::MAX);
    e.refused_signed(&w, &code(VaultError::InsufficientFunds));
    let w = e.w(0, 10 * SOL);
    e.go(&w).unwrap();
    assert_eq!(e.lamports(&e.vault), e.svm.minimum_balance_for_rent_exemption(VAULT_LEN));
}

#[test]
fn substituted_verifier_is_refused() {
    let mut e = Env::new(0);
    // A program that accepts any instruction data would approve any signature.
    let w = W { verifier: solana_sdk_ids::compute_budget::ID, ..e.w(0, SOL) };
    e.refused(&w, &[0; SIG_LEN], &code(VaultError::BadVerifier));
}

#[test]
fn vault_cannot_pay_itself() {
    let mut e = Env::new(0);
    let mut w = e.w(0, SOL);
    w.dest = e.vault;
    w.signed_dest = e.vault;
    let s = e.sig(&w);
    assert!(e.submit(&w, &s).unwrap_err().contains(&code(VaultError::BadDestination)));
}

#[test]
fn address_commits_to_the_whole_policy() {
    let mut e = Env::bare(0);
    let attacker = Pq::new();
    let mine = e.authority.pubkey();
    for bad in [
        policy(GENESIS, &mine, 0, &attacker.pk),
        policy(GENESIS, &Address::new_unique(), 0, &e.pq.pk),
        policy(GENESIS, &mine, 1, &e.pq.pk),
        policy([8; 32], &mine, 0, &e.pq.pk),
    ] {
        let ix = e.init_ix(e.vault, &bad);
        assert!(e.send(&[ix], false).unwrap_err().contains(&code(VaultError::BadVaultAddress)));
    }
    e.init().unwrap();
    // It cannot be initialised again, so the nonce cannot be reset.
    assert!(e.init().unwrap_err().contains("AlreadyInitialized"));
}

#[test]
fn address_can_be_funded_before_it_is_initialised() {
    let mut e = Env::bare(0);
    e.svm.airdrop(&e.vault.clone(), 5 * SOL).unwrap();
    e.init().unwrap();
    assert_eq!(e.lamports(&e.vault), 5 * SOL);
    let w = e.w(0, SOL);
    e.go(&w).unwrap();
}

#[test]
fn fake_vault_account_is_refused() {
    let mut e = Env::new(0);
    let real = e.svm.get_account(&e.vault).unwrap();
    // Same bytes, wrong owner.
    let fake = Address::new_unique();
    e.svm
        .set_account(fake, solana_account::Account { owner: Address::new_unique(), ..real })
        .unwrap();
    e.vault = fake;
    let w = e.w(0, SOL);
    e.refused_signed(&w, &code(VaultError::BadVaultAccount));
}

/// A published Falcon round-3 key has the same length and header byte as this
/// scheme's keys. Funds sent to a vault made from one could never be spent.
#[test]
fn falcon_round3_keys_and_signatures_are_refused() {
    let hex = |s: &str| (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect::<Vec<_>>();
    let kat = include_str!("data/falcon512-round3-kat0.txt");
    let field = |k: &str| hex(kat.lines().find_map(|l| l.strip_prefix(k)).unwrap());
    let (pk, nonce, esig) = (field("pk = "), field("nonce = "), field("esig = "));
    assert_eq!(pk.len(), PK_LEN);
    let mut sig = [&esig[..1], &nonce, &esig[1..]].concat();
    sig.resize(SIG_LEN, 0);

    // The key cannot make a vault.
    let mut e = Env::bare(0);
    let good = e.policy.clone();
    e.policy = policy(GENESIS, &e.authority.pubkey(), 0, &pk);
    e.vault = vault_address(&e.id, &e.policy).0;
    assert!(e.init().unwrap_err().contains(&code(VaultError::BadPublicKey)));
    // Under a good key, the round-3 signature is refused.
    e.vault = vault_address(&e.id, &good).0;
    e.policy = good;
    e.init().unwrap();
    e.svm.airdrop(&e.vault.clone(), 10 * SOL).unwrap();
    let w = e.w(0, SOL);
    let before = e.lamports(&e.vault);
    assert!(e.submit(&w, &sig).is_err());
    assert_eq!(e.lamports(&e.vault), before);
}
