# svm-000001: Post-quantum authorization on Solana

By 8bit ([Solizardking](https://github.com/Solizardking)).

Notes [000001](../000001-threshold-ml-dsa/README.md) through [000012](../000012-pq-zcash/README.md) cover threshold ML-DSA, verified ML-DSA, a Bitcoin upgrade path and post-quantum Zcash. Where Solana comes up, as in [000001's chain obstacles](../000001-threshold-ml-dsa/ideas/chain/obstacles.md), it is for validator votes (Quantumglow). Nothing covers how a Solana *user account* moves to post-quantum keys. This note fills that gap, explains why the gap exists, and collects the Solana-side evidence that already runs.

Every number below carries one of four evidence labels, defined in [EVIDENCE.md](EVIDENCE.md): **model proof**, **signature conformance**, **executable**, or **author-reported**. Nothing here is audited, and nothing here should hold real funds.

## Why Solana was missing

The ML-DSA designs in 000001 assume the verifier is "unmodified FIPS 204 at ML-DSA-65" and that the transport can carry a few kilobytes per signer. On Solana both assumptions break at the account layer, before any threshold question comes up.

1. **The address is the key.** An ordinary Solana address *is* an Ed25519 public key, so every wallet's public key is on chain from its first transaction. Bitcoin's P2PKH/P2WPKH hash shield has no counterpart, so there is no "unspent and therefore hidden" population to protect. Anza's address-versioning proposal would index new PQ accounts by key hash, but it is a proposal. *(Anza, "Securing Solana Against a Powerful Quantum Adversary", 2026-04-27, as summarized in [Dark-Protocol research/quantum](https://github.com/Solizardking/Dark-Protocol/blob/main/research/quantum/notes/2026-11-25-c01-solana-pq-signature-paths.md).)*
2. **Fee payers cannot be vaulted, until SIMD-0759 ships.** A program can guard a vault with any policy, but programs cannot pay transaction fees, so on mainnet today every fee payer is an Ed25519 key. [SIMD-0759](https://solana.com/upgrades/post-quantum-transaction-signing), merged on 2026-12-17, adds a v2 transaction in which an ML-DSA-44 key signs and pays fees, from an address derived from the key's hash. It runs on edgenet only, with no mainnet feature gate assigned yet. See [svm-000002, Chapter 3](../svm-000002-pq-solana/03-transaction-signatures.md).
3. **Transactions are small.** v1 transactions of 4,096 bytes have been live on mainnet since epoch 1035 (2026-09-15); legacy transactions stay at 1,232. An ML-DSA-44 signer under SIMD-0759 takes 3,734 bytes, leaving 362 for everything else; 8 KB transactions (SIMD-0742) are proposed for January 2027. An ML-DSA-65 signature is 3,309 bytes and its public key 1,952. 000001's cheapest row for 17-of-25, "17 individual signatures", is 56,253 bytes of ML-DSA-65 signatures, 13.7 times a v1 transaction; with FN-DSA-512 (666 bytes each) it is still 11,322 bytes. *(executable: [bunker-mode MEASUREMENTS](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md).)*
4. **The compute cap is 1.4M CU per transaction.** An in-program FN-DSA-512 verifier costs 532,841 CU for a 152-byte message (634,990 CU max over 30,000 fuzz cases), so one transaction verifies at most two signatures. Seventeen would take about 9.06M CU, 6.5 times the cap. *(executable: [lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37), closed unmerged.)*
5. **SBF has no room for off-the-shelf verifiers.** Frames are capped at 4,096 bytes. Compiled for SBF, unmodified RustCrypto `ml-dsa` 0.1.2's verify needs an estimated 156,608-byte frame, `slh-dsa` 0.2.0 16,064 and `fn-dsa-vrfy` 0.4.0 6,464. Under a mainnet-like budget (1.4M CU, 256 KiB heap) all three failed in LiteSVM. *(executable: bunker-mode MEASUREMENTS.)*
6. **There is no PQ precompile or syscall.** Signature precompiles are elliptic-curve only. SIMD-0579, a generic Keccak-p1600 syscall that would make hash-based and Falcon-style verification cheaper, reached "all approvals received" on 2026-11-25 but is not a signature verifier. *(Dark-Protocol research/quantum, cycle 1.)*

So the threshold question 000001 asks is downstream of a more basic one on Solana: where does a post-quantum key live, and what can check it?

## What exists today

| Piece | What it does | Boundary | Label |
|-|-|-|-|
| [PQ Key Registry v1](https://github.com/solana-program/pq-key-registry) and the Clawd registry ([solana-os-pq](https://github.com/Solizardking/solana-os-pq)) | An Ed25519 authority commits a 32-byte SHA-256 Merkle root over its PQ public keys in a PDA, before it needs them. Register, Replace, Remove. | Stores commitments only. Verifies no PQ signature. Mutations still use Ed25519. | executable (devnet `42u3sULm…DDFj`, Register → Replace → Remove smoke test; mainnet `4Qsunqiu…Dkig`, bytes match build `b0808be9…7855d`) |
| [PqRegistry Lean model](https://github.com/Solizardking/PqRegistry-Lean-package) | 25 theorems over register, replace and remove: signer and PDA required, only the owner's record changes, lamports conserved, remove refunds exactly the deposit, records stay deposit-backed. | A model of the registry, not a proof about the deployed ELF. | model proof (`lake build` on Lean 4.36.0 passes, 20 jobs) |
| Certified FN-DSA-512 and Falcon-512 verifiers ([lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37)) | Pure Lean specs plus sBPF programs built with `--certify` (0 unverified peephole rewrites). FN-DSA-512 is a zero-account program called by CPI, like a precompile. | PR closed unmerged. Instruction data (1,564 bytes plus context and message) fits a CPI or a v1 transaction, not a 1,232-byte one. | signature conformance (50 Falcon and 52 FN-DSA vectors, 30,000-case differential fuzz against `fn-dsa-vrfy`, every verdict matching) and executable (CU figures above) |
| [bunker-mode](https://github.com/Solizardking/bunker-mode) | 3-of-3 cold-storage policy over ML-DSA-65, FN-DSA-512 and SLH-DSA-SHA2-128s, an enforced bunker state machine, M-of-N Ed25519 attesters and an on-chain vault. A `SubmitApproved` withdrawal with a valid 3-of-3 receipt and the FN-DSA check done on chain by CPI ran at 565,757 CU in a 698-byte transaction. | LiteSVM only, not deployed. ML-DSA and SLH-DSA are checked off chain; attesters are Ed25519. | executable (LiteSVM, local) |
| [Clawd Connect wallet](https://github.com/Solizardking/clawd-wallet) 0.7.0, Bunker Mode | Derives one key per scheme from the recovery phrase and signs bunker intents through `clawd:bunker` / `bunkerSignIntent`, never auto-approved, checking all three signatures locally before returning them. | Devnet and Clawd test chain only. All three keys live in one browser profile. Ordinary accounts and fees stay Ed25519. | signature conformance (`tests/bunker.test.ts` against Rust-printed vectors); WASM pinned by [PROVENANCE.md](https://github.com/Solizardking/clawd-wallet/blob/main/public/bunker/PROVENANCE.md) to bunker-mode `06847c49…4b81`, sha256 `ad845871…0f48` |
| [Crust](https://github.com/Solizardking/Crust) PQ preview | `stdlib/pq.crust` policy, detached ML-DSA-44 and conjunctive Ed25519 + ML-DSA-44 checks (`pq_shield.py`), registry-intent fixture replay (`pq_registry.py`), and `PqShield.lean`. | Fixture mode only; live mode is rejected by construction. | model proof (`PqShield.lean`: 5 theorems, none depends on an axiom) and signature conformance |
| [pqai](https://github.com/Solizardking/pqai) bitSOL VM | One ~50-byte policy with a 32-byte commitment, linted exactly for escape hatches on Solana, Bitcoin, Zcash, Ethereum, Tempo and Midnight. | Reference interpreter: verifies no signature and runs on no chain. | executable (local lint and pinned vectors) |
| [Dark Protocol](https://github.com/Solizardking/Dark-Protocol) | Groth16 / BN254 / Poseidon shielded SOL pool on devnet (`2GmpuVGf…A5kL`), deposits ~34.7K CU, withdraws ~125–131K CU; Aristotle proved `dark_protocol.deposit.binding` on 2026-12-05 under documented call-contract assumptions. Its quantum research feed is the source for points 1, 2 and 6 above. | BN254 pairings are not post-quantum. Mainnet not deployed; six of seven Aristotle properties unresolved. | executable (devnet) and model proof (Aristotle, assumptions listed in its `proofs/`) |

## The policy, proved in Crust

The one thing every piece above must agree on is the authorization rule: classical keys alone never authorize, an unregistered PQ key never authorizes, and the Ed25519 leg is required only until a cutover slot. [`spec/svm_pq_authorize.crust`](spec/svm_pq_authorize.crust) states that rule and four obligations, and Lean proves all four:

```console
$ ./crust prove spec/svm_pq_authorize.crust --out receipts/svm_pq_authorize.receipt.json
classical_alone_denied: proved via lean-local
unregistered_denied: proved via lean-local
hybrid_before_cutover: proved via lean-local
pq_only_after_cutover: proved via lean-local
VERIFIED: 4/4 obligations proved (model-level)
$ ./crust verify receipts/svm_pq_authorize.receipt.json
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
```

This is a model proof about the rule, not about any program that enforces it. It is the same rule pqai's linter calls "escape hatch CLOSED".

## Mapping 000001's running example onto Solana

| 000001 setting, 17-of-25 | Bytes it needs | Fits a Solana transaction? |
|-|-|-|
| 17 individual ML-DSA-65 signatures | 56,253 | No. 14 v1 transactions; staged upload over many transactions. |
| 17 individual FN-DSA-512 signatures | 11,322 | No. Even verified one per CPI, two per transaction at most by CU. |
| One shared ML-DSA-65 key (any shared-key design) | 3,309 signature + 1,952 key | Signature fits a v1 transaction with little room left; key lives in an account. |
| One FN-DSA-512 signature checked by CPI | 1,564 + context + message | Yes, even in a 1,232-byte legacy transaction, if the key is in an account: only the 666-byte signature travels. With the key inline it needs a v1 transaction. |

The practical consequence: on Solana today, the threshold designs in 000001 only become reachable if the aggregate is a *single* signature that an on-chain verifier can check within the compute cap, or if signatures are staged in accounts across transactions and checked off chain. Size is no longer the first limit; verification cost is. That is why the shared-key rows of 000001 matter more for Solana than the "plain list" row that 000001 recommends elsewhere.

## Two Falcon formats

"Falcon-512" names two incompatible formats in this area. They have the same key and signature lengths, so a length check cannot tell them apart.

| Profile | Where | Status |
|-|-|-|
| `falcon-round3` | Solana PQ key registry id `0x0201`; the published NIST round-3 KATs | Has official vectors |
| `fn-dsa-draft-0.4.0` | bunker-mode, PQai, Clawd registry id `0x0001`, the FN-DSA verifier above | Pre-standard; no official vectors |

Each refuses the other's keys. FN-DSA (FIPS 206) is not final, so conformance to it is pending for every row of this note. Keys must never be converted or reused between formats.

## Open problems

- SIMD-0759 on mainnet, with wallet, SDK and indexer support for v2 transactions, and a rule for when Ed25519 alone stops authorizing.
- Program upgrade, stake, vote and mint authorities, which remain Ed25519 keys.
- A PQ verifier as a syscall or precompile, or SIMD-0579-class syscalls cheap enough that two signatures per transaction stops being the ceiling.
- A proof that ties the Crust policy above to an executable program, closing the gap between the model proof and the executable rows.
- Keys on independent devices for Bunker Mode, rather than one browser profile.

## Check it

```
./check.sh          # crust check + Lean proof of the spec, receipt re-verify, Lean hygiene scan
```

[EVIDENCE.md](EVIDENCE.md) lists every figure with its label and source, including the challenge results the author reports that do not yet have a linked receipt.
