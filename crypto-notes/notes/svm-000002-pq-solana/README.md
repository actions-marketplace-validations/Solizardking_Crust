# svm-000002: Exploring post-quantum cryptography through Solana

By 8bit ([Solizardking](https://github.com/Solizardking)). Written in the manner of [note 000012](../000012-pq-zcash/README.md), and much smaller.

Solana runs one of the busiest elliptic-curve deployments there is. Every account address is an Ed25519 public key, every transaction is signed with Ed25519, every shred of every block carries an Ed25519 signature, and consensus votes are BLS signatures that add up into one short certificate. Programs check secp256k1, secp256r1 and Ed25519 signatures through precompiles, hide token balances with twisted ElGamal, and verify Groth16 proofs with BN254 pairings.

[Shor](https://arxiv.org/abs/quant-ph/9508027)'s algorithm would break all of it on a large quantum computer.

This note is not a proposal for Solana. It uses Solana as a busy, real-world setting in which to explore how elliptic-curve primitives can be replaced by post-quantum ones. We list each job that curves do there, try hashes and lattices at each job, and then assemble the parts into four experimental *SVM ledgers*. Unlike 000012, we stay close to what can be built and measured on Solana now: its 1,232- and 4,096-byte transactions, its 1.4M compute units per transaction and its 4 KiB stack frames.

It is research-grade and unaudited. Anthropic decides what it notes; this is a contributed note in the `svm-` series, and nothing here speaks for Anthropic, Anza, Firedancer or the Solana Foundation. Nothing here should hold funds.

## The hard part is the address

Suppose that Alice holds SOL at address `A`. On Solana, `A` *is* her Ed25519 public key. Bitcoin hides a key behind its hash until the first spend; Solana has no such shield. So a quantum attacker needs only `A` to compute Alice's secret scalar, and then can sign anything as her: transfers, token approvals, a change of stake authority.

Three things follow, and most of this note is about them.

1. **An old address cannot be made safe by itself.** Alice can move her funds to a new kind of address, or commit, while Ed25519 still holds, to keys that will replace it. The [official PQ key registry](https://github.com/solana-program/pq-key-registry) does the second; [SIMD-0759](https://solana.com/upgrades/post-quantum-transaction-signing), merged on 17 December 2026, does the first ([Chapter 2](02-addresses.md)).
2. **The fee payer is the weakest key.** A program can guard a vault with any signature it likes, but [programs cannot pay fees](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary). Every transaction that reaches Alice's post-quantum vault today still carries an Ed25519 signature from its fee payer ([Chapter 3](03-transaction-signatures.md)).
3. **The signature is larger than the room for it.** An ML-DSA-44 signer under SIMD-0759 takes 3,734 bytes, which leaves 362 bytes of a 4,096-byte transaction for everything else. An SLH-DSA-128s signature, 7,856 bytes, does not fit at all ([code/tx_sizes.out](code/tx_sizes.out)).

## What a check costs inside a program

Where Solana has no native verifier, a program must do the work in sBPF, under 1.4M compute units (CU) and 4 KiB stack frames.

| Check in a program | Compute | Label |
|-|-|-|
| FN-DSA-512, certified sBPF verifier, by CPI | 532,841 CU (634,990 max over 30,000 fuzz cases) | executable ([lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37), closed unmerged) |
| ML-DSA-44, `solana-ml-dsa` crate, in the registry's `Update` | about 1,338,000 CU | author-reported ([PROTOCOL.md](https://github.com/solana-program/pq-key-registry/blob/main/docs/PROTOCOL.md)) |
| SLH-DSA-SHA2-128s, if every hash is a `sol_sha256` syscall | 296,291 CU mean, 334,435 max, syscalls only | executable cost model ([code/slh_dsa.out](code/slh_dsa.out)) |
| Winternitz, 28-byte hashes, w = 16 | 45,086 CU mean, syscalls only | executable cost model ([code/wots.out](code/wots.out)) |
| Groth16 over BN254 (for comparison) | 106,393 CU | executable ([Dark Protocol](https://github.com/Solizardking/Dark-Protocol), devnet) |
| Unmodified RustCrypto `ml-dsa`, `slh-dsa`, `fn-dsa-vrfy` | all fail; `ml-dsa` verify needs a 156,608-byte frame | executable ([bunker-mode](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md), LiteSVM) |

Two things stand out. Lattice verifiers fit, but take a third to nearly all of a transaction. And hash-based verification is cheaper than its reputation on Solana, because the runtime already prices a hash call at about 100 CU: the cost of SLH-DSA is its 7,856 bytes, not its compute ([Chapter 4](04-program-verifiers.md)). The model counts hash syscalls only, and no SLH-DSA verifier built that way has been measured; [one author-reported figure](EVIDENCE.md#author-reported) is 377,146 CU.

## Four experimental ledgers

[Chapter 11](11-designs.md) puts the parts together. Each design states, per transaction, what is model, what is measured and what is assumed ([code/designs.out](code/designs.out)).

| Design | Idea | Headline transaction | Bytes | Compute |
|-|-|-|-|-|
| A. Committed-key accounts | Register a Merkle root of PQ keys with Ed25519 before a cutover; after it, only keys under a root set before the cutover can spend | transfer by an FN-DSA-512 key in the root | 1,982 | in the runtime, not yet specified |
| B. One-time hash vaults | A Winternitz key guards a PDA; each spend closes the vault and moves the rest to a fresh key | split, w = 16, Ed25519 fee payer | 1,941 | 45,086 CU mean |
| C. Typed-signer accounts | The address is a hash of an ML-DSA-44 key, and that key signs and pays fees (our model of SIMD-0759) | SOL transfer | 3,904 | priced as one signature |
| D. Staged verification | Write a large signature to an account over several transactions, then verify and execute once | verify SLH-DSA-128s and execute, after 3 writes of 4,096 bytes | 345 | 296,291 CU mean |

None of them is complete on its own. A needs a patched runtime after the cutover. B protects only what sits in the vault, and its fee payer is still Ed25519 unless it is combined with C. C needs wallets to move funds, and does nothing for accounts that never move. D multiplies transactions and fees.

## What is proved

Each design has a rule that should hold whatever the attacker computes, and we state it in [Crust](https://github.com/Solizardking/Crust) and prove it in Lean 4.36.0. Twenty obligations, four receipts, no `sorry`, `admit`, `native_decide` or added axiom; Lean reports only `propext`, `Quot.sound` and `Classical.choice` ([proof index](lean-index.md)).

- **A**: from the cutover on, a spend with valid Ed25519 and no PQ signature is refused; so is one under a root set at or after the cutover; and any run of updates authorized by Ed25519 alone leaves the root unchanged.
- **B**: along any run of spend attempts, a vault accepts at most one; and raising any Winternitz digit lowers the checksum, so hashing forward forces an inversion.
- **C**: Ed25519 cannot sign for a key-hash address, a signature bound to one address is refused at another, and fees move only after authorization, with lamports conserved.
- **D**: a staged authorization never executes a message other than the one whose signature was checked, never before all chunks arrive, never after a later write, and at most once.

These are **model proofs** about short functions that state each rule. They say nothing about a deployed program, a validator, or a signature scheme. Hash functions and signatures appear as booleans and equalities: collision resistance and unforgeability are assumed, not proved ([SOUNDNESS.md](SOUNDNESS.md)).

## Is Solana quantum-ready?

No claim of ours says so, and we do not think the word applies yet. The Solana Foundation's [roadmap](https://solana.com/news/solana-accelerates-post-quantum-roadmap-to-february-including-consensus) targets February 2027 for post-quantum signatures on mainnet and for post-quantum finality, and the end of 2027 for Quantumglow. Those are plans. Here is what would have to be true before we would call Solana quantum-ready, and where each item stands on 22 December 2026.

| Would have to be true | Status |
|-|-|
| A post-quantum key can authorize any transaction and pay its fee, natively | SIMD-0759 merged; on edgenet only; mainnet feature gate not assigned |
| Transactions have room for it beside real work | 4,096 bytes live (362 left after one ML-DSA-44 signer); 8 KB proposed in SIMD-0742 |
| Every account that matters has moved or committed before Ed25519 falls | Opt-in; the registry has no fixed program ID; no rule yet for accounts that never act |
| After a cutover, Ed25519 alone authorizes nothing | No cutover is specified anywhere |
| Programs, upgrade authorities, stake and vote accounts are under PQ keys | Not specified; SIMD-0772 registers vote keys with Ed25519 authority |
| Finality cannot be forged | SIMD-0772 is a draft |
| Liveness: blocks and votes cannot be forged | Quantumglow, end of 2027 |
| Shreds are authenticated without Ed25519 | Quantumglow's block commitment; not specified as a SIMD |
| Confidential balances and pairing-based apps have PQ replacements | None on Solana; [Chapters 9](09-confidential.md) and [10](10-zk-apps.md) |
| The verifiers are conformance-tested and audited | Not yet; FIPS 206 (FN-DSA) is not final |

[Chapter 13](13-open-problems.md) lists the open problems behind each row.

## Contents

After Chapter 1, each chapter stands alone.

1. [What curves do on Solana](01-solana.md)

**Keys and signatures**

2. [Addresses that are keys](02-addresses.md): key hashes, PDAs and registries.
3. [Transaction signatures and fee payers](03-transaction-signatures.md)
4. [Signature checks inside programs](04-program-verifiers.md): precompiles, sBPF verifiers, stack frames.
5. [One-time hash vaults](05-one-time-vaults.md)
6. [Witnesses larger than a transaction](06-staging.md)

**The network**

7. [Signed shreds](07-shreds.md)
8. [Votes and certificates](08-consensus.md)

**Applications**

9. [Confidential transfers](09-confidential.md): twisted ElGamal and its proofs.
10. [Pairing-based applications](10-zk-apps.md): alt_bn128, Poseidon, Groth16.

**The whole**

11. [Four ledgers](11-designs.md)
12. [What the proofs say](12-proofs.md)
13. [Lessons and open problems](13-open-problems.md)

We also list [goals](goals.md), [terms and limits](conventions.md) and [references](references.md).

## What is proved, and how to check it

[EVIDENCE.md](EVIDENCE.md) gives every figure one label: **model proof**, **signature conformance**, **executable** or **author-reported**. [SOUNDNESS.md](SOUNDNESS.md) says what each claim assumes and trusts. [The proof index](lean-index.md) lists every obligation.

    ./check.sh            # the Python programs against their .out files, then crust check, prove and verify for each spec
    python3 code/check.py # only the Python programs, in about a second

`check.sh` needs Python 3.10+, Lean 4.36.0 and the `crust` command (`curl -fsSL https://install.crust.trade | sh -s -- --lean`, or `CRUST=/path/to/crust`).
