//! Crust PQ conformance harness (test-only).
//!
//! Reads one request per line on stdin, tab-separated, hex-encoded byte
//! fields, and answers one line per request on stdout:
//!
//!   <id> \t OK \t <field> ...      on success
//!   <id> \t ERR \t <message>       when the crate refused or panicked
//!
//! The Python runner (`python3 -m conformance.pq`) builds the requests from
//! pinned NIST vectors and compares the answers. This binary holds no
//! vectors and makes no pass/fail decision of its own.
#![allow(deprecated)]

use std::io::{self, BufRead, Write};
use std::panic::{self, AssertUnwindSafe};

use ml_dsa::{
    EncodedVerifyingKey, ExpandedSigningKey, ExpandedSigningKeyBytes, MlDsa44, MlDsa65, MlDsa87,
    MlDsaParams, Signature as MlSig, VerifyingKey as MlVk,
};

type Mu = hybrid_array::Array<u8, hybrid_array::typenum::U64>;

// ---------------------------------------------------------------- hex

fn unhex(s: &str) -> Result<Vec<u8>, String> {
    let s = s.trim();
    if s.len() % 2 != 0 {
        return Err("odd hex length".into());
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).map_err(|e| e.to_string()))
        .collect()
}

fn hex(b: &[u8]) -> String {
    const T: &[u8; 16] = b"0123456789ABCDEF";
    let mut o = String::with_capacity(b.len() * 2);
    for x in b {
        o.push(T[(x >> 4) as usize] as char);
        o.push(T[(x & 15) as usize] as char);
    }
    o
}

// ---------------------------------------------------------------- fixed rng
//
// ACVP gives the 32-byte `rnd` for hedged ML-DSA signing. The crate only
// takes it through an RNG, so this RNG hands back exactly those bytes.

struct FixedRng {
    buf: Vec<u8>,
    pos: usize,
}

#[derive(Debug)]
struct Exhausted;
impl core::fmt::Display for Exhausted {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        f.write_str("fixed rng exhausted")
    }
}
impl core::error::Error for Exhausted {}

impl rand_core10::TryRng for FixedRng {
    type Error = Exhausted;
    fn try_next_u32(&mut self) -> Result<u32, Exhausted> {
        let mut b = [0u8; 4];
        self.try_fill_bytes(&mut b)?;
        Ok(u32::from_le_bytes(b))
    }
    fn try_next_u64(&mut self) -> Result<u64, Exhausted> {
        let mut b = [0u8; 8];
        self.try_fill_bytes(&mut b)?;
        Ok(u64::from_le_bytes(b))
    }
    fn try_fill_bytes(&mut self, dst: &mut [u8]) -> Result<(), Exhausted> {
        if self.pos + dst.len() > self.buf.len() {
            return Err(Exhausted);
        }
        dst.copy_from_slice(&self.buf[self.pos..self.pos + dst.len()]);
        self.pos += dst.len();
        Ok(())
    }
}
impl rand_core10::TryCryptoRng for FixedRng {}

// Deterministic SHAKE256-based RNG for fn-dsa signing (rand_core 0.6
// traits as re-exported by fn-dsa). Seeded per test case, so runs repeat.
struct ShakeRng(fn_dsa::SHAKE256);
impl ShakeRng {
    fn new(seed: &[u8]) -> Self {
        let mut s = fn_dsa::SHAKE256::new();
        s.inject(b"crust-pq-conformance/fn-dsa-rng");
        s.inject(seed);
        s.flip();
        ShakeRng(s)
    }
}
impl fn_dsa::RngCore for ShakeRng {
    fn next_u32(&mut self) -> u32 {
        let mut b = [0u8; 4];
        self.0.extract(&mut b);
        u32::from_le_bytes(b)
    }
    fn next_u64(&mut self) -> u64 {
        let mut b = [0u8; 8];
        self.0.extract(&mut b);
        u64::from_le_bytes(b)
    }
    fn fill_bytes(&mut self, dst: &mut [u8]) {
        self.0.extract(dst)
    }
    fn try_fill_bytes(&mut self, dst: &mut [u8]) -> Result<(), fn_dsa::RngError> {
        self.0.extract(dst);
        Ok(())
    }
}
impl fn_dsa::CryptoRng for ShakeRng {}

// ---------------------------------------------------------------- ML-DSA

fn mldsa_keygen<P: MlDsaParams>(seed: &[u8]) -> Result<Vec<String>, String> {
    let seed: ml_dsa::B32 = seed.try_into().map_err(|_| "seed must be 32 bytes")?;
    let sk = ExpandedSigningKey::<P>::from_seed(&seed);
    let pk = sk.verifying_key().encode();
    Ok(vec![hex(pk.as_slice()), hex(sk.to_expanded().as_slice())])
}

fn mldsa_sign<P: MlDsaParams>(
    iface: &str,
    sk: &[u8],
    msg: &[u8],
    ctx: &[u8],
    rnd: &[u8],
) -> Result<Vec<String>, String> {
    let skb = ExpandedSigningKeyBytes::<P>::try_from(sk).map_err(|_| "bad sk length")?;
    let sk = ExpandedSigningKey::<P>::from_expanded(&skb);
    let deterministic = rnd.is_empty();
    let sig: MlSig<P> = match iface {
        "external" => {
            if deterministic {
                sk.sign_deterministic(msg, ctx).map_err(|e| e.to_string())?
            } else {
                let mut r = FixedRng { buf: rnd.to_vec(), pos: 0 };
                sk.sign_randomized(msg, ctx, &mut r).map_err(|e| e.to_string())?
            }
        }
        "internal" => {
            let r: ml_dsa::B32 = if deterministic {
                Default::default()
            } else {
                rnd.try_into().map_err(|_| "rnd must be 32 bytes")?
            };
            sk.sign_internal(&[msg], &r)
        }
        "mu" => {
            let mu: Mu = msg.try_into().map_err(|_| "mu must be 64 bytes")?;
            if deterministic {
                sk.sign_mu_deterministic(&mu)
            } else {
                let mut r = FixedRng { buf: rnd.to_vec(), pos: 0 };
                sk.sign_mu_randomized(&mu, &mut r).map_err(|e| e.to_string())?
            }
        }
        other => return Err(format!("unknown interface {other}")),
    };
    Ok(vec![hex(sig.encode().as_slice())])
}

fn mldsa_verify<P: MlDsaParams>(
    iface: &str,
    pk: &[u8],
    msg: &[u8],
    ctx: &[u8],
    sig: &[u8],
) -> Result<Vec<String>, String> {
    let pkb = EncodedVerifyingKey::<P>::try_from(pk).map_err(|_| "bad pk length")?;
    let vk = MlVk::<P>::decode(&pkb);
    // A signature that does not decode is a rejection, not a harness error.
    let sig = match MlSig::<P>::try_from(sig) {
        Ok(s) => s,
        Err(_) => return Ok(vec!["0".into(), "sig-decode-rejected".into()]),
    };
    let ok = match iface {
        "external" => vk.verify_with_context(msg, ctx, &sig),
        "internal" => vk.verify_internal(msg, &sig),
        "mu" => {
            let mu: Mu = msg.try_into().map_err(|_| "mu must be 64 bytes")?;
            vk.verify_mu(&mu, &sig)
        }
        other => return Err(format!("unknown interface {other}")),
    };
    Ok(vec![if ok { "1" } else { "0" }.into()])
}

macro_rules! mldsa_dispatch {
    ($ps:expr, $f:ident ( $($a:expr),* )) => {
        match $ps {
            "ML-DSA-44" => $f::<MlDsa44>($($a),*),
            "ML-DSA-65" => $f::<MlDsa65>($($a),*),
            "ML-DSA-87" => $f::<MlDsa87>($($a),*),
            other => Err(format!("unsupported parameter set {other}")),
        }
    };
}

// ---------------------------------------------------------------- SLH-DSA

fn slh_keygen<P: slh_dsa::ParameterSet>(
    sk_seed: &[u8],
    sk_prf: &[u8],
    pk_seed: &[u8],
) -> Result<Vec<String>, String> {
    let sk = slh_dsa::SigningKey::<P>::slh_keygen_internal(sk_seed, sk_prf, pk_seed);
    Ok(vec![hex(AsRef::<slh_dsa::VerifyingKey<P>>::as_ref(&sk).to_bytes().as_slice()), hex(sk.to_bytes().as_slice())])
}

fn slh_sign<P: slh_dsa::ParameterSet>(
    iface: &str,
    sk: &[u8],
    msg: &[u8],
    ctx: &[u8],
    addrnd: &[u8],
) -> Result<Vec<String>, String> {
    let sk = slh_dsa::SigningKey::<P>::try_from(sk).map_err(|e| e.to_string())?;
    let opt = if addrnd.is_empty() { None } else { Some(addrnd) };
    let sig = match iface {
        "external" => sk.try_sign_with_context(msg, ctx, opt).map_err(|e| e.to_string())?,
        "internal" => sk.slh_sign_internal(&[msg], opt),
        other => return Err(format!("unknown interface {other}")),
    };
    Ok(vec![hex(&sig.to_vec())])
}

fn slh_verify<P: slh_dsa::ParameterSet>(
    iface: &str,
    pk: &[u8],
    msg: &[u8],
    ctx: &[u8],
    sig: &[u8],
) -> Result<Vec<String>, String> {
    let vk = slh_dsa::VerifyingKey::<P>::try_from(pk).map_err(|e| e.to_string())?;
    let sig = match slh_dsa::Signature::<P>::try_from(sig) {
        Ok(s) => s,
        Err(_) => return Ok(vec!["0".into(), "sig-decode-rejected".into()]),
    };
    let ok = match iface {
        "external" => vk.try_verify_with_context(msg, ctx, &sig).is_ok(),
        "internal" => vk.slh_verify_internal(&[msg], &sig).is_ok(),
        other => return Err(format!("unknown interface {other}")),
    };
    Ok(vec![if ok { "1" } else { "0" }.into()])
}

macro_rules! slh_dispatch {
    ($ps:expr, $f:ident ( $($a:expr),* )) => {
        match $ps {
            "SLH-DSA-SHA2-128s" => $f::<slh_dsa::Sha2_128s>($($a),*),
            "SLH-DSA-SHA2-128f" => $f::<slh_dsa::Sha2_128f>($($a),*),
            "SLH-DSA-SHA2-192s" => $f::<slh_dsa::Sha2_192s>($($a),*),
            "SLH-DSA-SHA2-192f" => $f::<slh_dsa::Sha2_192f>($($a),*),
            "SLH-DSA-SHA2-256s" => $f::<slh_dsa::Sha2_256s>($($a),*),
            "SLH-DSA-SHA2-256f" => $f::<slh_dsa::Sha2_256f>($($a),*),
            "SLH-DSA-SHAKE-128s" => $f::<slh_dsa::Shake128s>($($a),*),
            "SLH-DSA-SHAKE-128f" => $f::<slh_dsa::Shake128f>($($a),*),
            "SLH-DSA-SHAKE-192s" => $f::<slh_dsa::Shake192s>($($a),*),
            "SLH-DSA-SHAKE-192f" => $f::<slh_dsa::Shake192f>($($a),*),
            "SLH-DSA-SHAKE-256s" => $f::<slh_dsa::Shake256s>($($a),*),
            "SLH-DSA-SHAKE-256f" => $f::<slh_dsa::Shake256f>($($a),*),
            other => Err(format!("unsupported parameter set {other}")),
        }
    };
}

// ---------------------------------------------------------------- Falcon / FN-DSA
//
// fn-dsa 0.4.0 stores a signing key as the Falcon round-3 private key
// (0x50+logn || f || g || F) followed by SHAKE256(verifying key) (64 bytes).
// The runner passes the KAT key in that form.

fn falcon_pk_from_sk(sk: &[u8]) -> Result<Vec<String>, String> {
    use fn_dsa::SigningKey;
    let k = fn_dsa::SigningKey512::decode(sk).ok_or("signing key did not decode")?;
    let mut vk = vec![0u8; fn_dsa::vrfy_key_size(k.get_logn())];
    k.to_verifying_key(&mut vk);
    Ok(vec![hex(&vk)])
}

fn falcon_pk_decode(pk: &[u8]) -> Result<Vec<String>, String> {
    use fn_dsa_vrfy::VerifyingKey;
    Ok(vec![if fn_dsa_vrfy::VerifyingKey512::decode(pk).is_some() { "1" } else { "0" }.into()])
}

fn falcon_sign_verify(sk: &[u8], pk: &[u8], msg: &[u8], seed: &[u8]) -> Result<Vec<String>, String> {
    use fn_dsa::SigningKey;
    use fn_dsa_vrfy::VerifyingKey;
    let mut k = fn_dsa::SigningKey512::decode(sk).ok_or("signing key did not decode")?;
    let vk = fn_dsa_vrfy::VerifyingKey512::decode(pk).ok_or("verifying key did not decode")?;
    let mut sig = vec![0u8; fn_dsa::signature_size(k.get_logn())];
    let mut rng = ShakeRng::new(seed);
    k.sign(&mut rng, &fn_dsa::DOMAIN_NONE, &fn_dsa::HASH_ID_RAW, msg, &mut sig)
        .ok_or("signing failed")?;
    let ok = vk.verify(&sig, &fn_dsa_vrfy::DOMAIN_NONE, &fn_dsa_vrfy::HASH_ID_RAW, msg);
    let mut tampered = msg.to_vec();
    if tampered.is_empty() {
        tampered.push(0);
    } else {
        tampered[0] ^= 1;
    }
    let rejects = !vk.verify(&sig, &fn_dsa_vrfy::DOMAIN_NONE, &fn_dsa_vrfy::HASH_ID_RAW, &tampered);
    Ok(vec![
        if ok { "1" } else { "0" }.into(),
        if rejects { "1" } else { "0" }.into(),
    ])
}

/// A fresh fn-dsa 0.4.0 key and signature: pk, sig, accepted, tampered refused.
fn fndsa_keygen_sign_verify(seed: &[u8], msg: &[u8]) -> Result<Vec<String>, String> {
    use fn_dsa::{KeyPairGenerator, KeyPairGenerator512, FN_DSA_LOGN_512};
    let mut sk = vec![0u8; fn_dsa::sign_key_size(FN_DSA_LOGN_512)];
    let mut pk = vec![0u8; fn_dsa::vrfy_key_size(FN_DSA_LOGN_512)];
    KeyPairGenerator512::default().keygen(FN_DSA_LOGN_512, &mut ShakeRng::new(seed), &mut sk, &mut pk);
    let verdicts = falcon_sign_verify(&sk, &pk, msg, seed)?;
    let mut k = <fn_dsa::SigningKey512 as fn_dsa::SigningKey>::decode(&sk).ok_or("signing key did not decode")?;
    let mut sig = vec![0u8; fn_dsa::signature_size(FN_DSA_LOGN_512)];
    fn_dsa::SigningKey::sign(&mut k, &mut ShakeRng::new(seed), &fn_dsa::DOMAIN_NONE, &fn_dsa::HASH_ID_RAW, msg, &mut sig)
        .ok_or("signing failed")?;
    Ok([vec![hex(&pk), hex(&sig)], verdicts].concat())
}

// ---------------------------------------------------------------- driver

fn handle(f: &[&str]) -> Result<Vec<String>, String> {
    let b = |i: usize| -> Result<Vec<u8>, String> {
        unhex(f.get(i).copied().unwrap_or("")).map_err(|e| format!("field {i}: {e}"))
    };
    let s = |i: usize| -> &str { f.get(i).copied().unwrap_or("") };
    match s(0) {
        "VERSION" => Ok(vec![
            "ml-dsa=0.1.2".into(),
            "slh-dsa=0.2.0".into(),
            "fn-dsa=0.4.0".into(),
            "fn-dsa-vrfy=0.4.0".into(),
        ]),
        "MLDSA_KEYGEN" => {
            let seed = b(2)?;
            mldsa_dispatch!(s(1), mldsa_keygen(&seed))
        }
        "MLDSA_SIGN" => {
            let (sk, m, c, r) = (b(3)?, b(4)?, b(5)?, b(6)?);
            mldsa_dispatch!(s(1), mldsa_sign(s(2), &sk, &m, &c, &r))
        }
        "MLDSA_VERIFY" => {
            let (pk, m, c, sg) = (b(3)?, b(4)?, b(5)?, b(6)?);
            mldsa_dispatch!(s(1), mldsa_verify(s(2), &pk, &m, &c, &sg))
        }
        "SLH_KEYGEN" => {
            let (a, p, q) = (b(2)?, b(3)?, b(4)?);
            slh_dispatch!(s(1), slh_keygen(&a, &p, &q))
        }
        "SLH_SIGN" => {
            let (sk, m, c, r) = (b(3)?, b(4)?, b(5)?, b(6)?);
            slh_dispatch!(s(1), slh_sign(s(2), &sk, &m, &c, &r))
        }
        "SLH_VERIFY" => {
            let (pk, m, c, sg) = (b(3)?, b(4)?, b(5)?, b(6)?);
            slh_dispatch!(s(1), slh_verify(s(2), &pk, &m, &c, &sg))
        }
        "FALCON_PK_FROM_SK" => falcon_pk_from_sk(&b(1)?),
        "FALCON_PK_DECODE" => falcon_pk_decode(&b(1)?),
        "FALCON_SIGN_VERIFY" => falcon_sign_verify(&b(1)?, &b(2)?, &b(3)?, &b(4)?),
        "FNDSA_KEYGEN_SIGN_VERIFY" => fndsa_keygen_sign_verify(&b(1)?, &b(2)?),
        other => Err(format!("unknown op {other}")),
    }
}

fn main() {
    panic::set_hook(Box::new(|_| {}));
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    for line in stdin.lock().lines() {
        let line = line.expect("stdin");
        if line.trim().is_empty() {
            continue;
        }
        let parts: Vec<&str> = line.split('\t').collect();
        let id = parts[0];
        let res = panic::catch_unwind(AssertUnwindSafe(|| handle(&parts[1..])))
            .unwrap_or_else(|_| Err("panic in crate".into()));
        match res {
            Ok(fields) => writeln!(out, "{id}\tOK\t{}", fields.join("\t")),
            Err(e) => writeln!(out, "{id}\tERR\t{}", e.replace(['\t', '\n'], " ")),
        }
        .expect("stdout");
        out.flush().expect("flush");
    }
}
