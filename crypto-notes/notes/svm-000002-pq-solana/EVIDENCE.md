# Evidence ledger

Every figure in this note has exactly one label. The labels follow [svm-000001's ledger](../svm-000001-solana-pq-authorization/EVIDENCE.md) and the `crust-svm-research/v1` evidence classes, kept strictly apart:

| Label | Meaning | What it does not mean |
|-|-|-|
| **model proof** | A Lean 4 kernel-checked theorem about a model, with no `sorry`, no `native_decide` and no added axiom. | Nothing about a compiled program or a deployed account. |
| **signature conformance** | An implementation agreed with published or pinned test vectors, including negative cases. | Not a side-channel result, not on-chain verification. |
| **executable** | A program ran: LiteSVM, a local validator, devnet or mainnet, or, for this note's cost models, a Python program in [code/](code/) whose output is committed and rerun by `check.sh`. The row names where. | Not a proof, not an audit. Devnet is not mainnet. A cost model's output is arithmetic, not a measurement on Solana. |
| **author-reported** | Stated by an author (ours or a third party's) and not rerun here; no receipt is linked. | Not checked by anyone else. Promote it once a receipt is linked. |

Specifications and proposals (SIMD texts, roadmap dates, protocol documents) are cited as sources in the chapters; they are statements of intent, not evidence, and carry no label.

## Model proof

| Claim | Where | Checked |
|-|-|-|
| Design A: from the cutover on, Ed25519 alone never authorizes; keys outside the root and roots set at or after the cutover never authorize; a registered key authorizes without Ed25519; Ed25519-only updates never move the root (5 obligations) | [spec/registry_cutover.crust](spec/registry_cutover.crust), [receipt](receipts/registry_cutover.receipt.json) | `crust prove` + `crust verify`, Lean 4.36.0, 2026-12-22 |
| Design B: a vault accepts at most one spend along any run; spent vaults and unbound messages are refused; raising a digit lowers the checksum (4 obligations) | [spec/wots_vault.crust](spec/wots_vault.crust), [receipt](receipts/wots_vault.receipt.json) | same |
| Design C: Ed25519 cannot sign for a key-hash address; key must hash to address; no cross-address replay; unknown kinds refused; no fee without authorization; lamports conserved (6 obligations) | [spec/typed_fee_payer.crust](spec/typed_fee_payer.crust), [receipt](receipts/typed_fee_payer.receipt.json) | same |
| Design D: executed message is the signed one; mismatched digest, incomplete stage and write-after-verify never execute; at most one execution along any run (5 obligations) | [spec/staged_verify.crust](spec/staged_verify.crust), [receipt](receipts/staged_verify.receipt.json) | same |

## Signature conformance

This note runs no conformance tests of its own. It relies on these, from [svm-000001](../svm-000001-solana-pq-authorization/EVIDENCE.md#signature-conformance):

| Claim | Source |
|-|-|
| Falcon-512 verifier: 50/50 vectors including 12 official round-3 KATs; FN-DSA-512: 52/52 vectors; 30,000-case differential fuzz against `fn-dsa-vrfy`, every verdict matching | [lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37), closed unmerged |
| The Winternitz model in `code/wots.py` signs and verifies 1,000 messages per parameter set and rejects each with one byte changed. This is a self-consistency check of the model, not conformance with any standard or with Blueshift's vault. | [code/wots.py](code/wots.py) |

## Executable

### Measured on Solana or LiteSVM

| Figure | Value | Where it ran | Source |
|-|-|-|-|
| Certified FN-DSA-512 verifier, 152-byte message, 21-byte context | 532,841 CU; 634,990 max valid over 30,000 fuzz cases | LiteSVM | lean-svm PR #37 |
| Certified Falcon-512 verifier, reference KAT | 502,337 CU; 589,637 max | LiteSVM | lean-svm PR #37 |
| Unmodified `ml-dsa` 0.1.2, `slh-dsa` 0.2.0, `fn-dsa-vrfy` 0.4.0 in SBF, 1.4M CU, 256 KiB heap | all FAIL | LiteSVM 0.18.3 | [bunker-mode MEASUREMENTS.md](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md) |
| SBF frame estimates (limit 4,096) | `ml-dsa` verify 156,608; `slh-dsa` 16,064; `fn-dsa-vrfy` 6,464 bytes | cargo-build-sbf | same |
| Staging payload per write | ~1,023 bytes legacy, ~3,887 v1 | host arithmetic over the measured layout | same |
| `SubmitApproved` with on-chain FN-DSA CPI | 565,757 CU, 698-byte transaction | LiteSVM | same |
| Dark Protocol Groth16 verify | 106,393 CU | devnet `2GmpuVGfFVfhiqUWrrhkkWBk3i8TpbTuqyiZNXETA5kL` | [POSEIDON-COST.md](https://github.com/Solizardking/Dark-Protocol/blob/main/dark-protocol/docs/POSEIDON-COST.md) |
| Dark Protocol withdrawals | 124,803 to 130,826 CU (four) | devnet | same |
| Dark Protocol software Poseidon in sBPF | > ~23,000 CU per hash | devnet rehearsal | [W5-REHEARSAL.md](https://github.com/Solizardking/Dark-Protocol/blob/main/dark-protocol/docs/W5-REHEARSAL.md) |

### Cost models in code/ (rerun by `check.sh`)

| Figure | Value | Program |
|-|-|-|
| v1 byte model calibration | `Update` 4,056 (stated 4,056); `Close` 4,024 and 4,056 (stated 4,025, 4,057) | [tx_sizes.py](code/tx_sizes.py) → [.out](code/tx_sizes.out) |
| Room after one ML-DSA-44 typed signer | 362 / 4,458 / 8,554 bytes at 4,096 / 8,192 / 12,288 | same |
| Winternitz, n = 28, w = 16 | 1,652-byte signature; 447 hash calls, 45,086 CU mean (syscalls only) | [wots.py](code/wots.py) → [.out](code/wots.out) |
| Winternitz, n = 28, w = 256 | 840-byte signature; 3,933 calls, 389,803 CU mean | same |
| SLH-DSA-SHA2-128s verify | 2,123 hash calls, 296,291 CU mean, 334,435 max (syscalls only) | [slh_dsa.py](code/slh_dsa.py) → [.out](code/slh_dsa.out) |
| SLH-DSA-SHA2-128f verify | 6,203 hash calls, 863,790 CU mean | same |
| Staging write counts | table in Chapter 6 | [staging.py](code/staging.py) → [.out](code/staging.out) |
| Shred data with a PQ signature | 963 → 361 bytes with FN-DSA-512; ML-DSA-44 does not fit | [network.py](code/network.py) → [.out](code/network.out) |
| SIMD-0772 vote traffic | 2,648 bytes per vote; 2.65 MB per slot for an illustrative 1,000 validators | same |
| Groth16 syscall floor | 72,727 + 4,174 per input; within 1,392 to 2,643 CU of Light Protocol's figures | [zk.py](code/zk.py) → [.out](code/zk.out) |
| Per-transaction tables of the four designs | Chapter 11 | [designs.py](code/designs.py) → [.out](code/designs.out) |

## Author-reported

| Figure | Value | Who | Source |
|-|-|-|-|
| ML-DSA-44 in-program verify (registry `Update`, `solana-ml-dsa`) | ~1,338,000 CU | registry authors, Mollusk | [PROTOCOL.md](https://github.com/solana-program/pq-key-registry/blob/main/docs/PROTOCOL.md) |
| Registry `Create` | 2,026 + 332 × (255 − bump) CU | same | same |
| Registry transaction sizes | `Update` 4,056; `Close` 4,025 / 4,057 bytes | same | same |
| Falcon-512 in-program, prepared key | ~175,000 CU (SHAKE256), ~133,000 (TurboSHAKE256) | Blueshift | [solana-falcon512](https://github.com/blueshift-gg/solana-falcon512), as cited in [Dark-Protocol research/quantum](https://github.com/Solizardking/Dark-Protocol/blob/main/research/quantum/notes/2026-11-25-c01-solana-pq-signature-paths.md) |
| Groth16 end to end, 1 / 8 public inputs | 78,293 / 108,762 CU | Light Protocol | [groth16-solana](https://github.com/Lightprotocol/groth16-solana) |
| ML-DSA-44 verify vs Ed25519 | optimized: equal; reference SDK branch: 2.2× slower | SIMD-0759 commenter | [SIMD-0759 comment](https://github.com/solana-foundation/solana-improvement-documents/pull/759#issuecomment-7785083044), as quoted on solana.com |
| Anza seed-knowledge proof | ~400 kB, ~55 ms to prove | Anza | [Anza blog](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary) |
| Quantumglow latency | same as Alpenglow on the normal path | Anza | [Quantumglow post](https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing) |
| SLH-DSA simulation, readiness challenge 09 | 377,146 CU | this note's author | [svm-000001](../svm-000001-solana-pq-authorization/EVIDENCE.md#author-reported-receipt-pending); devnet transaction pending |
| SIMD-0579 Keccak-p price | 10 + 5 × rounds CU | draft Agave implementation | [comment on SIMD-0579](https://github.com/solana-foundation/solana-improvement-documents/pull/579) |
