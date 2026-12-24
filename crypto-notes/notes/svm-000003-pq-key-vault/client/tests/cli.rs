//! The `pqv` binary's transactions, signed by a stand-in wallet and run in LiteSVM.
use base64::{prelude::BASE64_STANDARD, Engine as _};
use litesvm::LiteSVM;
use solana_address::Address;
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_transaction::Transaction;
use std::{process::Command, str::FromStr};

fn pqv(args: &[&str]) -> Result<String, String> {
    let o = Command::new(env!("CARGO_BIN_EXE_pqv")).args(args).output().unwrap();
    let text = |b: Vec<u8>| String::from_utf8(b).unwrap().trim().to_string();
    if o.status.success() { Ok(text(o.stdout)) } else { Err(text(o.stderr)) }
}

fn run(svm: &mut LiteSVM, b64: &str, wallets: &[&Keypair]) -> Result<(), String> {
    let mut tx: Transaction = bincode::deserialize(&BASE64_STANDARD.decode(b64).unwrap()).unwrap();
    assert!(!tx.is_signed());
    tx.sign(wallets, tx.message.recent_blockhash);
    svm.send_transaction(tx).map(|_| ()).map_err(|e| format!("{:?}", e.err))
}

#[test]
fn keygen_address_init_withdraw() {
    let so = |v: &str| std::env::var(v).unwrap_or_else(|_| panic!("set {v}"));
    let mut svm = LiteSVM::new();
    svm.warp_to_slot(100);
    let program = Address::new_unique();
    svm.add_program_from_file(program, so("VAULT_SO")).unwrap();
    svm.add_program_from_file(pq_key_vault::VERIFIER, so("FNDSA_VERIFIER_SO")).unwrap();
    let (payer, authority) = (Keypair::new(), Keypair::new());
    svm.airdrop(&payer.pubkey(), 10_000_000_000).unwrap();
    let dir = tempfile::tempdir().unwrap();
    let key = dir.path().join("vault.key");
    let key = key.to_str().unwrap();
    pqv(&["keygen", "--key", key]).unwrap();
    assert!(pqv(&["keygen", "--key", key]).is_err(), "a key file must never be overwritten");

    let (id, me, auth) = (program.to_string(), payer.pubkey().to_string(), authority.pubkey().to_string());
    for policy in [&[][..], &["--authority", &auth, "--cutover", "1000000"][..]] {
        let common = [&["--key", key, "--program", &id, "--cluster", "mainnet-beta"][..], policy].concat();
        let cmd = |name: &'static str, rest: &[&str]| pqv(&[&[name][..], &common, rest].concat());
        let vault = Address::from_str(&cmd("address", &[]).unwrap()).unwrap();
        // Paying the address before it exists on chain is fine.
        svm.airdrop(&vault, 1_000_000_000).unwrap();
        let hash = svm.latest_blockhash().to_string();
        run(&mut svm, &cmd("init", &["--payer", &me, "--blockhash", &hash]).unwrap(), &[&payer]).unwrap();

        let to = Address::new_unique();
        let to_s = to.to_string();
        let args = ["--payer", &me, "--blockhash", &hash, "--to", &to_s, "--lamports", "5000000", "--nonce", "0", "--expires-slot", "500"];
        let tx = cmd("withdraw", &args).unwrap();
        let wallets: &[&Keypair] = if policy.is_empty() { &[&payer] } else { &[&payer, &authority] };
        run(&mut svm, &tx, wallets).unwrap();
        assert_eq!(svm.get_balance(&to), Some(5_000_000));
        // The same nonce again, freshly signed, is refused.
        svm.expire_blockhash();
        let hash = svm.latest_blockhash().to_string();
        let args = ["--payer", &me, "--blockhash", &hash, "--to", &to_s, "--lamports", "5000000", "--nonce", "0", "--expires-slot", "500"];
        assert!(run(&mut svm, &cmd("withdraw", &args).unwrap(), wallets).unwrap_err().contains("Custom(5)"));
    }
}
