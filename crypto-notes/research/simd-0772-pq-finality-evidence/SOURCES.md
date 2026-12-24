# Source and evidence index

Milestone 1: pin the proposal revision, index its dependencies, and separate specification requirements from implementation observations. All upstream inspection was read-only (`gh api`); nothing was commented on or changed upstream.

## Pinned inputs

| Source | Revision pinned | Digest | Notes |
|-|-|-|-|
| SIMD 0772, *Post-Quantum Consensus Safety* | merge commit [`22a89cbdb526db9f08ec05e5cc3f813ade5e5568`](https://github.com/solana-foundation/solana-improvement-documents/commit/22a89cbdb526db9f08ec05e5cc3f813ade5e5568) | file `proposals/0772-post-quantum-consensus-safety.md`, git blob `a8396da7dee0983247c86efec25e3ee38d0238b5`, SHA-256 `956b6c832f94d8391c54b693d8bb885884bac025c42a46b5a50d56f811525bbf` | PR [#772](https://github.com/solana-foundation/solana-improvement-documents/pull/772), PR title "SIMD 0772: Post Quantum Consensus Safety", author AshwinSekar, merged 2026-12-23 11:07 AM ET. Front matter: `status: Draft`, `category: Standard`, `type: Core`, created 2026-10-16, authors Charlie Li and Ashwin Sekar. At inspection time the file on `main` was the same blob. |
| NIST FIPS 204, *Module-Lattice-Based Digital Signature Standard* | final publication, as cited by SIMD 0772 | not fetched or hashed for this draft | Defines ML-DSA-44. This draft runs no ML-DSA code and checks no test vectors, so it claims no signature conformance. |
| [Solizardking/Crust](https://github.com/Solizardking/Crust) | `main` at [`78c48dfa9612232755bfd5c9d8ab7ab1c8e88c96`](https://github.com/Solizardking/Crust/commit/78c48dfa9612232755bfd5c9d8ab7ab1c8e88c96) | `crust` launcher SHA-256 `3633d642c1d3f11019575049802638884ebbb92bc98379370617549b1fd02fea`; `crust --version` → `crust 0.1.0` | Toolchain used for `check`, `eval`, `prove` and `verify`. `main` moved from `c8009ac` to `78c48df` during this work; the two differ only in workflow, benchmark-graphics and marketing files, and the fixture receipts were identical on both. |
| Lean | `leanprover/lean4:v4.36.0` | commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` | Kernel used by `crust prove`. |
| [Solizardking/pqai](https://github.com/Solizardking/pqai) | `main` at [`4b21567b00151d40d66ba5a6076554f692f14fe7`](https://github.com/Solizardking/pqai/commit/4b21567b00151d40d66ba5a6076554f692f14fe7) | — | Reference only, for the CLAWD PQ key registry interface (`registry/clawd-pq-key-registry-interface/README.md`, `formal/PqRegistry/`). No PQai code is run here. |
| [Solizardking/crypto-notes](https://github.com/Solizardking/crypto-notes) | `main` at [`984bdd44a087dc68733b50abc3bde8cde37ff120`](https://github.com/Solizardking/crypto-notes/commit/984bdd44a087dc68733b50abc3bde8cde37ff120) | — | Base of this branch. Conventions: [CONTRIBUTING-SVM.md](../../CONTRIBUTING-SVM.md); scope precedent: [svm-000005](../../notes/svm-000005-registry-scope/README.md); earlier SIMD-0772 description: [svm-000002 chapter 8](../../notes/svm-000002-pq-solana/08-consensus.md). |

## SIMD 0772 dependencies (as listed in the pinned text)

| Dependency | Role in SIMD 0772 | Status in its own front matter at `22a89cb` |
|-|-|-|
| SIMD-0326 Alpenglow | Defines direct finalization and the block ancestry used by the additional voting rule | Review |
| SIMD-0357 Alpenglow Validator Admission Ticket | How the participating validator set is selected for each epoch | Activated |
| SIMD-0759 Typed Transaction Signers | Lets the authorized withdrawer register or replace the ML-DSA-44 key using a v2 transaction (PR #759 merged 2026-12-17) | Idea |
| FIPS 204 | ML-DSA-44 key generation, signing and verification | Final NIST standard |

Also referenced inside the text: SIMD-0185 (VoteStateV4), SIMD-0385, SIMD-0387, SIMD-0648, SIMD-0674, SIMD-0742, and the Alpenglow v1.1 white paper §2.9 Theorem 1. The status column records what each document says about itself at the pinned commit. It is not a statement about feature activation on any network.

## Specification requirements (what the pinned text requires)

Quoted or closely paraphrased from the pinned text; section names in brackets.

1. **Registration [Registering an ML-DSA-44 public key].** `VoteInstruction::RegisterMlDsa44Pubkey` (discriminant `21u32`) carries a 1,312-byte public key and a 2,420-byte proof of possession. The Vote Program must verify the proof under the new key with context `ALPENGLOW_PQ_POP` over `vote_account_pubkey || ml_dsa_44_pubkey` before creating or changing the registration PDA. The PDA stores `PQF1` plus the public key (1,316 bytes) and does not store the proof.
2. **Unregistration [Unregistering].** Discriminant `22u32`; closes the PDA and refunds it; previously selected epoch records stay unchanged.
3. **VAT uniqueness [Requiring a unique key].** Once active, a vote account is excluded from VAT selection unless it has a valid registration, and if two or more accounts share one ML-DSA-44 key, all of them are excluded before ranking.
4. **Activation order [Activation order].** Registration activates before the VAT key requirement; voting activates at least two epochs after the VAT requirement.
5. **Casting [Casting a post-quantum finalization vote].** An admitted validator votes only after observing direct Alpenglow finalization, replaying the block, and checking the ancestry rule against its last post-quantum vote. The vote is pure ML-DSA-44 with context `ALPENGLOW_PQF` over `slot || block_id`, split into three QUIC chunks.
6. **Direct proof [Verifying a direct post-quantum proof].** For a block in epoch `E`, let `S` be the distinct vote accounts admitted in both `E` and `E + 1` with a valid vote for that slot and block ID. A direct proof requires `5 * stake(E, S) >= 3 * total(E)` and `5 * stake(E + 1, S) >= 3 * total(E + 1)`, where `total` counts all admitted stake.
7. **Reporting across epochs [Reporting finality across epochs].** If any epoch since voting activation lacks a direct post-quantum proof, the verifier withholds post-quantum finality for all later epochs, keeps the last verified result, and can fill a gap only with a direct proof for a slot in the missing epoch.
8. **Safety argument [Safety proof].** Under stated assumptions, the proposal argues that any two blocks accepted as post-quantum finalized lie on one chain. It assumes a common trusted start, deterministic replay, unforgeable ML-DSA-44 signatures, block IDs that commit to a unique parent chain, and that the stake able to violate the ancestry rule (including compromised ML-DSA-44 keys) is strictly less than 20% of each record's admitted stake. The proposal says it addresses finality safety only, not liveness.

## Implementation observations

**None.** This draft did not inspect, build or run any validator client, Vote Program implementation or verifier. Nothing here says whether any implementation matches the specification, and nothing says any feature is active.

## Note on an earlier description

[svm-000002 chapter 8](../../notes/svm-000002-pq-solana/08-consensus.md) describes SIMD-0772 from an earlier revision (`355a461`) and says the vote signs `(version, slot, block ID, vote account)`. The pinned merged text instead defines the signed message as `slot || block_id` with context `ALPENGLOW_PQF`, and puts `version` in the chunk header. This draft follows the pinned merged text. The difference is recorded for reviewers; it does not affect the arithmetic model, which uses no message format.
