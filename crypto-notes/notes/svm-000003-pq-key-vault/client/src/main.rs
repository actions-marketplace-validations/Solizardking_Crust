//! `pqv`: offline client for pq-key-vault. No network access.
//!
//! It holds only the FN-DSA key. It never reads a Solana keypair: `init` and
//! `withdraw` print an unsigned transaction (base64) for the fee payer's own
//! wallet to review, sign and send.
use base64::{prelude::BASE64_STANDARD, Engine as _};
use fn_dsa::*;
use pq_key_vault as pv;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use std::{collections::HashMap, error::Error, io::Write as _, str::FromStr as _};
use zeroize::Zeroizing;

type Res<T> = Result<T, Box<dyn Error>>;

const USAGE: &str = "usage:
  pqv keygen   --key FILE
  pqv address  --key FILE --program ID --cluster C [--authority ADDR --cutover SLOT]
  pqv init     (address options) --payer ADDR --blockhash HASH
  pqv withdraw (address options) --payer ADDR --blockhash HASH --to ADDR --lamports N --nonce N --expires-slot N

C is mainnet-beta, devnet or testnet. Without --authority the vault is post-quantum only.
With it, both signatures are needed before --cutover. The policy options are part of the
address: keep them with the key file. Lose either and the funds cannot be moved.";

fn genesis(cluster: &str) -> Res<Address> {
    Ok(Address::from_str(match cluster {
        "mainnet-beta" => "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d",
        "devnet" => "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG",
        "testnet" => "4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY",
        _ => return Err("unknown --cluster".into()),
    })?)
}

fn sign(sk: &[u8], pk: &[u8], msg: &[u8]) -> Res<Vec<u8>> {
    let mut sig = vec![0; pv::SIG_LEN];
    SigningKeyStandard::decode(sk)
        .ok_or("the key file is damaged")?
        .sign(&mut rand_core06::OsRng, &DomainContext(pv::SIGN_CTX), &HASH_ID_RAW, msg, &mut sig)
        .ok_or("signing failed")?;
    // Never hand out a signature the chain would refuse.
    let ok = VerifyingKeyStandard::decode(pk).is_some_and(|k| k.verify(&sig, &DomainContext(pv::SIGN_CTX), &HASH_ID_RAW, msg));
    ok.then_some(sig).ok_or_else(|| "self-check failed".into())
}

fn keygen(path: &str) -> Res<()> {
    let mut sk = Zeroizing::new(vec![0; sign_key_size(FN_DSA_LOGN_512)]);
    let mut pk = vec![0; vrfy_key_size(FN_DSA_LOGN_512)];
    KeyPairGeneratorStandard::default().keygen(FN_DSA_LOGN_512, &mut rand_core06::OsRng, &mut sk, &mut pk);
    sign(&sk, &pk, b"pqv keygen self-check")?;
    let mut o = std::fs::OpenOptions::new();
    o.write(true).create_new(true); // never overwrite a key
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut o, 0o600);
    let mut f = o.open(path)?;
    f.write_all(pv::SCHEME)?;
    f.write_all(b"\n")?;
    f.write_all(&Zeroizing::new([&sk[..], &pk].concat()))?;
    f.sync_all()?;
    println!("wrote {path} ({}). It is not encrypted. Back it up offline.", std::str::from_utf8(pv::SCHEME)?);
    Ok(())
}

fn load_key(path: &str) -> Res<(Zeroizing<Vec<u8>>, Vec<u8>)> {
    let raw = Zeroizing::new(std::fs::read(path)?);
    let body = raw
        .strip_prefix(pv::SCHEME)
        .and_then(|b| b.strip_prefix(b"\n"))
        .filter(|b| b.len() == sign_key_size(FN_DSA_LOGN_512) + pv::PK_LEN)
        .ok_or("not a pqv key file for this scheme version")?;
    let (sk, pk) = body.split_at(sign_key_size(FN_DSA_LOGN_512));
    Ok((Zeroizing::new(sk.to_vec()), pk.to_vec()))
}

fn unsigned(ixs: &[Instruction], payer: &Address, blockhash: &str) -> Res<String> {
    let mut m = solana_message::Message::new(ixs, Some(payer));
    m.recent_blockhash = solana_hash::Hash::from_str(blockhash)?;
    let bytes = bincode::serialize(&solana_transaction::Transaction::new_unsigned(m))?;
    // The empty signature slots are already counted.
    if bytes.len() > 1232 {
        return Err(format!("transaction is {} bytes", bytes.len()).into());
    }
    Ok(BASE64_STANDARD.encode(bytes))
}

fn main() {
    if let Err(e) = run() {
        eprintln!("pqv: {e}");
        std::process::exit(1);
    }
}

fn run() -> Res<()> {
    let mut args = std::env::args().skip(1);
    let cmd = args.next().ok_or(USAGE)?;
    let mut o = HashMap::new();
    while let Some(k) = args.next() {
        let name = k.strip_prefix("--").ok_or(USAGE)?.to_string();
        if o.insert(name, args.next().ok_or(USAGE)?).is_some() {
            return Err(format!("{k} given twice").into());
        }
    }
    let get = |k: &str| o.get(k).map(String::as_str).ok_or_else(|| format!("--{k} is required\n{USAGE}"));
    if cmd == "keygen" {
        return keygen(get("key")?);
    }
    let (sk, pk) = load_key(get("key")?)?;
    let program = Address::from_str(get("program")?)?;
    let genesis = genesis(get("cluster")?)?;
    let (authority, cutover) = match (o.get("authority"), o.get("cutover")) {
        (None, None) => (Address::default(), 0u64),
        (Some(a), Some(c)) => (Address::from_str(a)?, c.parse()?),
        _ => return Err("--authority and --cutover go together".into()),
    };
    let policy = [genesis.as_ref(), authority.as_ref(), &cutover.to_le_bytes(), &pk].concat();
    let vault = pv::vault_address(&program, &policy).0;
    match cmd.as_str() {
        "address" => println!("{vault}"),
        "init" => {
            let payer = Address::from_str(get("payer")?)?;
            let ix = Instruction {
                program_id: program,
                accounts: vec![
                    AccountMeta::new(payer, true),
                    AccountMeta::new(vault, false),
                    AccountMeta::new_readonly(solana_sdk_ids::system_program::ID, false),
                ],
                data: [&[pv::IX_INITIALIZE][..], &policy].concat(),
            };
            eprintln!("initialise vault {vault}");
            println!("{}", unsigned(&[ix], &payer, get("blockhash")?)?);
        }
        "withdraw" => {
            let payer = Address::from_str(get("payer")?)?;
            let to = Address::from_str(get("to")?)?;
            let (lamports, nonce, expires): (u64, u64, u64) =
                (get("lamports")?.parse()?, get("nonce")?.parse()?, get("expires-slot")?.parse()?);
            let msg = pv::withdraw_message(&program, &vault, genesis.as_ref(), nonce, expires, &to, lamports);
            let sig = sign(&sk, &pk, &msg)?;
            let mut accounts =
                vec![AccountMeta::new(vault, false), AccountMeta::new(to, false), AccountMeta::new_readonly(pv::VERIFIER, false)];
            if o.contains_key("authority") {
                accounts.push(AccountMeta::new_readonly(authority, true));
            }
            let data = [&[pv::IX_WITHDRAW][..], &lamports.to_le_bytes(), &expires.to_le_bytes(), &sig].concat();
            let limit = Instruction {
                program_id: solana_sdk_ids::compute_budget::ID,
                accounts: vec![],
                data: [&[2u8][..], &800_000u32.to_le_bytes()].concat(),
            };
            eprintln!("withdraw {lamports} lamports from {vault} to {to}, nonce {nonce}, valid through slot {expires}");
            println!("{}", unsigned(&[limit, Instruction { program_id: program, accounts, data }], &payer, get("blockhash")?)?);
        }
        _ => return Err(USAGE.into()),
    }
    Ok(())
}
