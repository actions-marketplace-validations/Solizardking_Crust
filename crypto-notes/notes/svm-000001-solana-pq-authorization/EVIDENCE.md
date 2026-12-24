# Evidence ledger

Every figure in this note has exactly one label. The labels follow the `crust-svm-research/v1` evidence classes, kept strictly apart:

| Label | Meaning | What it does not mean |
|-|-|-|
| **model proof** | A Lean 4 kernel-checked theorem about a model, with no `sorry`, no `native_decide` and no added axiom. | Nothing about a compiled program or a deployed account. |
| **signature conformance** | An implementation agreed with published or pinned test vectors, including negative cases. | Not a side-channel result, not on-chain verification. |
| **executable** | A program ran: LiteSVM, a local validator, devnet or mainnet, with the cluster, program id or transaction named. | Not a proof, not an audit. Devnet is not mainnet. |
| **author-reported** | Stated by the author; no receipt is linked yet. | Not checked by anyone else. Promote it once a receipt is linked. |

## Model proof

| Claim | Where | Checked |
|-|-|-|
| Classical keys alone never authorize; unregistered PQ keys never authorize; hybrid required before cutover; PQ alone suffices after cutover (4 obligations) | [`spec/svm_pq_authorize.crust`](spec/svm_pq_authorize.crust), receipt [`receipts/svm_pq_authorize.receipt.json`](receipts/svm_pq_authorize.receipt.json) | `crust prove` + `crust verify`, Lean 4.36.0, 2026-12-22 |
| Registry: 25 theorems (signer and PDA required, owner-only record changes, lamport conservation, exact deposit refund, deposit-backed records) | [PqRegistry-Lean-package](https://github.com/Solizardking/PqRegistry-Lean-package) `PqRegistry/Theorems.lean` | `lake build`, Lean 4.36.0, 20 jobs, 2026-12-22 |
| PqShield acceptance model: requires PQ, requires scope, hybrid requires both, live mode rejected, unsupported suite rejected | [Crust `PqShield.lean`](https://github.com/Solizardking/Crust/blob/main/PqShield.lean) | `lean PqShield.lean`: none of the 5 depends on any axiom, 2026-12-22 |
| Dark Protocol `dark_protocol.deposit.binding` | [Dark-Protocol `proofs/`](https://github.com/Solizardking/Dark-Protocol/tree/main/proofs) | Aristotle verdict PROVED 2026-12-05 under the call-contract assumptions listed there; proofs held by Aristotle, not re-run here |

## Signature conformance

| Claim | Source |
|-|-|
| Falcon-512 verifier: 50/50 vectors incl. 12 official round-3 KATs; FN-DSA-512: 52/52 vectors whose verdicts are `fn-dsa-vrfy` 0.4.0's own, which is agreement with that library and not with FIPS 206; 30,000-case differential fuzz vs `fn-dsa-vrfy`, every verdict matching | [lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37) (closed unmerged) |
| Clawd Connect Bunker Mode WASM matches vectors printed by the bunker-mode Rust code | [clawd-wallet `tests/bunker.test.ts`](https://github.com/Solizardking/clawd-wallet), WASM pinned in [`public/bunker/PROVENANCE.md`](https://github.com/Solizardking/clawd-wallet/blob/main/public/bunker/PROVENANCE.md): bunker-mode `06847c49848119539e646938b31ba8342eea4b81`, sha256 `ad845871d4ae6f8db05e4a2a1fe0607812fc804a50add65f4c8749280c530f48` |
| Registry wire format: byte-exact vectors consumed unchanged by Rust, Python and Lean | [solana-os-pq `vectors/`](https://github.com/Solizardking/solana-os-pq) |

## Executable

| Figure | Value | Where it ran | Source |
|-|-|-|-|
| ML-DSA-65 / FN-DSA-512 / SLH-DSA-SHA2-128s sizes (pk, sig) | 1,952 / 3,309; 897 / 666; 32 / 7,856 bytes | host build | [bunker-mode MEASUREMENTS.md](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md) |
| Unmodified crates verified in SBF, 1.4M CU, 256 KiB heap | all three FAIL | LiteSVM 0.18.3 | same |
| SBF frame estimates (limit 4,096) | ml-dsa verify 156,608; slh-dsa 16,064; fn-dsa 6,464 bytes | cargo-build-sbf | same |
| `SubmitApproved` with on-chain FN-DSA CPI, 2-of-3 attesters, 3-of-3 PQ receipt | 565,757 CU, 698-byte tx | LiteSVM, local | same |
| Certified FN-DSA-512 verifier, 152-byte message, 21-byte context | 532,841 CU (634,990 max valid over fuzz) | LiteSVM | lean-svm PR #37 |
| Certified Falcon-512 verifier, reference KAT | 502,337 CU (589,637 max) | LiteSVM | lean-svm PR #37 |
| PQ key registry, Solana devnet | `42u3sULmoTU9FTL26CXeXnDGEHevNy6sqmVQCE4VDDFj`, Register → Replace → Remove passed | devnet, 2026-12-05 | [solana-os-pq docs/DEVNET-DEPLOY.md](https://github.com/Solizardking/solana-os-pq) |
| PQ key registry, Solana mainnet | `4Qsunqiug2kSojoMWPPtnfShe7U3M3KiWmnBWPBrDkig`, on-chain bytes have SHA-256 `b0808be9a05a93c75ba270f90b47245cacabec06a1d10edfdf101de00fe7855d`; upgradeable by a Squads vault, `7Kzv9sd4nPDQuRYV9LohTCbrV2ecyJvsn51Cf13nbexg` | mainnet, read back 2026-12-22 | solana-os-pq docs/MAINNET-RUNBOOK.md |
| FN-DSA-512 verifier ELF rebuilt from lean-svm `f55fdf8` | 10,872 bytes, sBPF v3, SHA-256 `8f1ed507b61d8862ef663387679813de9913bc1cf8d9dcf2a52db9e225ea6ad1`, equal to the published digest | local build, 2026-12-22; two unrelated lemmas and two proof modules were left out to fit memory | [bunker-mode BUNKER-V2.md](https://github.com/Solizardking/bunker-mode/blob/main/docs/BUNKER-V2.md) |
| 4,096-byte v1 transactions; sBPF v3 required for new deploys | active on mainnet since slots 447,120,000 and 479,952,000 | mainnet feature accounts, read 2026-12-22 | `txv1aq4pp281K9um3tnPgkfX8UqtFT6wcVW3hNezGLL`, `B8JJXCy5amZyWG9r7EnUYLwzXSXTxG7GZ1qZ1qggo83g` |
| Dark Protocol shielded pool | deposits ~34.7K CU, withdraws ~125–131K CU | devnet `2GmpuVGfFVfhiqUWrrhkkWBk3i8TpbTuqyiZNXETA5kL` | [Dark-Protocol W5-REHEARSAL.md](https://github.com/Solizardking/Dark-Protocol/blob/main/dark-protocol/docs/W5-REHEARSAL.md) |

## Challenge results (public leaderboard)

Read from the public [Solana Quantum Readiness Challenges boards](https://solana.com/quantum/readiness-challenges/boards) on 2026-12-22, builder **clawd** ([profile](https://solana.com/quantum/readiness-challenges/u/1nC8k9pfAe6AtRHL6N2TgydND43XTS8b19qcGDY7Bje), devnet key `1nC8k9pfAe6AtRHL6N2TgydND43XTS8b19qcGDY7Bje`). The profile shows 10 of 10 challenges passed on 2026-12-22. Label: **executable** for the figures as the boards publish them; the boards do not link a transaction to each row, so per-challenge signatures come from the author's own records, replayed below.

| Challenge | Board metric | clawd | Rank |
|-|-|-|-|
| 02 First Vector | CU of the transfer | 177,702 CU | 6 of 7 |
| 03 One-Time Vault | CU of the spend | 35,552 CU | 5 of 7 |
| 04 Falcon Gate | CU of the transfer | 173,397 CU | 7 of 7 |
| 05 The Heavy Key | CU of the verify | 263,787 CU | 6 of 7 |
| 06 Quantum Swap | CU of the swap | 232,295 CU | 5 of 6 |
| 07 Airlock | transaction bytes | 2,428 bytes | 3 of 6 (tied with the best) |
| 08 Crypto Agility | CU of the migration | 1,158,233 CU | 6 of 6 |
| 09 SPHINCS+ the Hard Way | CU of the verify, normalized | 376,466 CU | 5 of 5 |

Devnet receipts for challenges 01 and 05–10 were replayed from public RPC on 2026-12-22, all successful; see [pqai RESULTS.md](https://github.com/Solizardking/pqai/pull/28). Challenge 09's transaction used 377,146 CU; the board scores a normalized verify, 376,466 CU.
