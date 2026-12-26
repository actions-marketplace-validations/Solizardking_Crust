# Crust Anything coverage

10 lanes · 6 accepted · 4 active · 0 paid · 2.50 SOL committed

Evidence review date: 2026-12-25; ledger snapshot: 2026-12-25T20:34:15Z.

Each lane uses its own inventory and test domain. Do not sum full functions, partial projections, tables or theorem counts, or treat these denominators as a head-to-head score. The reference profile is historical and not independently rerun here.

Historical Blood Anything reference: 3,629/6,696 generated. [Reference](https://github.com/cmdr-chara/blood-anything/blob/main/docs/status.md). This is not a Crust result.

## CA-01 · TheAlgorithms/Rust
- Status: active · @chenyiheng162-byte · [bounty](https://github.com/Solizardking/Crust/issues/512)
- Revision: `976f1cdcdab3fab85301c38b28c28e6c5c503e9a`
- Evidence: bootstrap selected-file example
- Inventory: 3 selected factorial candidates (not corpus-wide)
- Generated: 1 selected candidate; 2 blocked
- Comparisons: Python factorial 0–20; overflow refused at 21
- Limits: Bounty submission pending; no Rust runtime comparison.

## CA-02 · image-rs/imageproc
- Status: accepted · @599665118 · [bounty](https://github.com/Solizardking/Crust/issues/513) · [PR](https://github.com/Solizardking/Crust/pull/532)
- Revision: `f28465ed1dcf35c55f9a7ebf2b22033bed168354`
- Evidence: merged scoped differential evidence
- Inventory: 480 source bodies
- Generated: 12 generated; 468 blocked
- Comparisons: 87,234 matching cases per Crust backend; 52 refusals
- Limits: Rust fixture generation author-reported; 0 formal proofs.

## CA-03 · rust-itertools/itertools
- Status: active · @rjrajput-web3 · [bounty](https://github.com/Solizardking/Crust/issues/514)
- Revision: `1cfc0a7e9a18dc223a61af9edcb010337df59165`
- Evidence: assigned; submission pending
- Inventory: not yet reported
- Generated: not yet reported
- Comparisons: not yet reported
- Limits: No results claimed.

## CA-04 · dtolnay/itoa
- Status: accepted · @Mamco1ntrg · [bounty](https://github.com/Solizardking/Crust/issues/515) · [PR](https://github.com/Solizardking/Crust/pull/529)
- Revision: `9339ca99a43c550b5ee36e2afe524d1c90413461`
- Evidence: merged scoped differential evidence
- Inventory: 26 source/template-derived bodies
- Generated: 1 full supported-domain lowering + 14 partial projections; 11 blocked
- Comparisons: 2,591 offset and 10,000 divmod100 cases; 4 traps
- Limits: Rust replay author-reported; independent Python reference; no full integer formatter proof.

## CA-05 · dtolnay/ryu
- Status: active · @kevkaseeker-source · [bounty](https://github.com/Solizardking/Crust/issues/516) · [PR](https://github.com/Solizardking/Crust/pull/620)
- Revision: `75f9e707e77c89717ffb9c2a01fe2c28a016cc82`
- Evidence: submitted; independent review pending
- Inventory: 40 active (author-reported)
- Generated: 17 integer helpers; 23 blocked
- Comparisons: 671,985 matching inputs reported; 68 Rust panics, 56 Crust traps, 12 out-of-domain signed inputs
- Limits: No float formatting or formal proof; not independently replayed here.

## CA-06 · rust-lang/regex
- Status: accepted · @wuru960429-art · [bounty](https://github.com/Solizardking/Crust/issues/517) · [PR](https://github.com/Solizardking/Crust/pull/595)
- Revision: `fde4946d4a3cb367338a21493ec91ec7106a12b4`
- Evidence: merged scoped differential evidence
- Inventory: 3,161 active bodies; 294 top-level candidates
- Generated: 10 generated; 284 top-level blocked; 2,867 outside top-level scope
- Comparisons: 1,450 benign plus 8 edge per-function comparisons
- Limits: Inventory cross-artifact checked; Rust fixture generation author-reported; 0 formal proofs.

## CA-07 · rust-lang/log
- Status: accepted · @cjc-0 · [bounty](https://github.com/Solizardking/Crust/issues/518) · [PR](https://github.com/Solizardking/Crust/pull/530)
- Revision: `38d4dd42bac93ebca745e1d5e935205275ae8861`
- Evidence: merged scoped differential evidence
- Inventory: 277 non-test static source bodies
- Generated: 16 generated; 261 blocked
- Comparisons: 200 vectors (189 accepted, 11 matching refusals)
- Limits: Crust replayed; Rust side statically reviewed; 0 formal proofs.

## CA-08 · serde-rs/json
- Status: accepted · @Rahulboss7788 · [bounty](https://github.com/Solizardking/Crust/issues/519) · [PR](https://github.com/Solizardking/Crust/pull/538)
- Revision: `fb0e0849a5f39efdf2847519d762fd130ec9f290`
- Evidence: merged scoped projection evidence
- Inventory: 1,156 static inventory rows, not a cfg-resolved count
- Generated: 0 full translations; 6 tag projections, 1 static table, 1 tag-message map
- Comparisons: 5/5 Crust tests; 87/92 upstream Rust harness results
- Limits: Rust harness is not full Rust-versus-Crust parser equivalence; 5 exclusions; 0 proofs.

## CA-09 · image-rs/image
- Status: accepted · @TANGJIE-0212 · [bounty](https://github.com/Solizardking/Crust/issues/520) · [PR](https://github.com/Solizardking/Crust/pull/593)
- Revision: `e70e9fe5073f4b298a33b72993847241a8eaaca6`
- Evidence: merged; independent native Rust replay
- Inventory: 971 profile-specific body IDs
- Generated: 8 methods; 963 blocked
- Comparisons: 72,981 scalar results per backend; 60 ABI refusals; actual pinned Rust output matched
- Limits: Single image layout subset; one architecture-specific blocked span; 0 proofs.

## CA-10 · rust-lang/libm
- Status: active · @azadmancha · [bounty](https://github.com/Solizardking/Crust/issues/521) · [PR](https://github.com/Solizardking/Crust/pull/612)
- Revision: `8f7436d260f000f054042545bb6e4c0d99fe35b2`
- Evidence: corrected submission; independent re-review pending
- Inventory: 443 static bodies; 413 module-referenced
- Generated: 44 templates: 30 f32/f64 and 14 feature-gated f16; 399 blocked
- Comparisons: 10,890 standalone and 9,012 real-libm comparisons reported; 10 standalone Lean theorems reported
- Limits: No full library/bytecode proof. New generator and Rust/Lean receipts require renewed independent replay.

