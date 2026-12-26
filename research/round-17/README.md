# Round 17 — constructive assurance, provenance and reproducibility tracks

> Crust is undertaking an independent review of Percolator's published proof and toolchain evidence. Our goal is to improve reproducibility and clarity about formal assurance, not to imply an audit or official affiliation.

Status: owner-approved research tracks, merged in PR #710. Slots `R17-01` through `R17-05` are recorded in [`bounties/ledger.json`](../../bounties/ledger.json) at 0.25 SOL each (1.25 SOL total). A commitment is not escrow and not a payment. No slot is activated by this page; each slot counts as claimed only after a maintainer activates it on GitHub. This page is not an audit, not a security assessment, and not an official affiliation with Percolator or its authors.

## Scope

These five lanes are documentation, provenance and offline reproducibility work. They describe what published documents say, record which revisions and checksums those documents pin, and repeat a neutral local receipt check on a fictional Crust fixture.

They are separate from the upstream live-mainnet challenge. Nothing here is an entry to that challenge, and nothing here evaluates any deployed program.

## Guardrails (apply to every R17 slot)

- Offline and documentation only. No mainnet, testnet or devnet transactions. No keys, wallets, signing or funds.
- No live probing of any cluster, RPC endpoint, deployed program or hosted service.
- No exploit searches, no concrete exploit hypotheses, and no catalogues of live-protocol gaps.
- Published upstream documents are read strictly as documents at the pinned revisions below. Do not infer which bytes are deployed from a document revision.
- Do not claim that a bounty cannot be won, and do not claim that every transaction is safe.
- If a sensitive observation arises, stop and route it privately to authorized maintainers through their established responsible-disclosure process. Do not reconstruct, test, publish or operationalize it.
- One active bounty per stable GitHub numeric account ID, across the Crust ecosystem.
- Every submission needs a DCO `Signed-off-by` line and an AI-assistance disclosure (tool used, and what was checked by the contributor).
- Ask for activation before starting. Wait for explicit maintainer activation.
- Public claims go only through <https://crust.trade/claim>. Do not post payout addresses or other payout details in public threads or DMs.

## Published document pins

Recorded as published documents only. No cluster was queried.

| Document | Revision | Notes |
|---|---|---|
| [`aeyakovenko/percolator-lean`](https://github.com/aeyakovenko/percolator-lean/tree/54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd) | `54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd` | Round 17 pin. `lean-toolchain` is Lean 4.36.0; `lakefile.toml`, `lake-manifest.json` and README agree on `lean-svm` `e7a6bbd86d6be449ee9e404d8f8128a804ef06ad`. |
| [`aeyakovenko/percolator-lean`](https://github.com/aeyakovenko/percolator-lean/tree/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329) | `8504f03c9fceba94c1f2bf6dcb0d2b74b3236329` | Later published HEAD, 49 commits ahead of `54c7ebe`. `lean-svm` pin `f2dc7945dbd2af8a30c18a4a1fa6e33911d49995`. |
| [`aeyakovenko/percolator-cli`](https://github.com/aeyakovenko/percolator-cli/tree/9aa6ff63b80e403426ba4390a1e23ddefb0c7159) | `9aa6ff63b80e403426ba4390a1e23ddefb0c7159` | Default branch `master`. Its README still names the Round 17 programs as percolator-lean `54c7ebe`. |

Published wording that the lanes quote, not reinterpret:

- percolator-lean README: "Research software. No independent production audit is claimed."
- percolator-cli README: "For education only. Not audited: proofs in Lean are not an audit."
- percolator-lean README at `8504f03c9f`: "There is at the moment no theorem in this repository that ties a promise to the bytes." That is lean-svm#173.

## Slots

Each slot is 0.25 SOL, asset SOL, deadline 2027-01-06. See the live ledger for status. Total 1.25 SOL.

| Slot | Lane | Deliverable |
|---|---|---|
| `R17-01` | Documentation of assurance scope | A short reader note quoting the published "not audited" wording and the conditional assumptions those documents state, without protocol behavior instructions. |
| `R17-02` | Checksum and version provenance | A revision table of document pins, toolchain pins, and published size/hash manifests at `54c7ebe` and at later published HEAD `8504f03c9f`, each row labeled by revision. No live deployment comparison. |
| `R17-03` | [TCB evidence taxonomy](r17-03-evidence-glossary.md) | A glossary separating Documented, Model-level proof, Compiled-code certificate, Reproduced, and Independent audit, with one published example per label and a note on what each label does not establish. |
| `R17-04` | Neutral offline receipt reproducibility | Repeat a fictional local Crust fixture receipt check: pin the source, compile and prove twice, compare SHA-256 values, and show that an edited source does not match the saved receipt. The fixture must not model any deployed protocol. |
| `R17-05` | Cross-document consistency note | Record, as documents, that the CLI README at `9aa6ff63b8` still cites percolator-lean `54c7ebe` and `TypedCertifiedIndex`, while later lean HEAD `8504f03c9f` cites `programs.json` and says no theorem currently ties a promise to the bytes. No deployment inference. |

### Acceptance for each slot

- The deliverable names every source by repository, revision and file, and quotes rather than paraphrases the wording it relies on.
- Commands, toolchain versions and SHA-256 values are included where the lane produces artifacts.
- Build, runtime replay (LiteSVM/Agave), scoped proof, Lean exact-ELF proof and deployment are each reported as passed, failed or not run. A matching hash or a passing receipt is not a proof, and a Lean model theorem is not an exact-ELF proof.
- The submission states its limits and stays inside the guardrails above.
- A maintainer reviews the submission and posts acceptance on GitHub. Acceptance is not payment.

## Issue links

Each slot has its own dedicated GitHub bounty issue, and the ledger links each slot to it:

| Slot | Issue |
|---|---|
| `R17-01` | [#712](https://github.com/Solizardking/Crust/issues/712) |
| `R17-02` | [#713](https://github.com/Solizardking/Crust/issues/713) |
| `R17-03` | [#714](https://github.com/Solizardking/Crust/issues/714) |
| `R17-04` | [#715](https://github.com/Solizardking/Crust/issues/715) |
| `R17-05` | [#716](https://github.com/Solizardking/Crust/issues/716) |

The ledger change was approved and merged in pull request #710. Do not start work before maintainer activation.
