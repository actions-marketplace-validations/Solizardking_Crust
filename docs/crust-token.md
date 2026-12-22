# Crust Core / Crust Token — compact Solana-first roadmap

**Developer preview; offline reference transitions only.** Crust aims to compete
with [Pinocchio](https://github.com/anza-xyz/pinocchio) on deterministic small
programs, direct account views, minimal dependencies and specialized code
generation. Pinocchio is a Rust library, not a token standard. This milestone
does not compile token sBPF, access accounts or implement SPL interoperability.

## 1. Compact cell profile (CTC1)

A proposed fixed-width independent token account format, in little endian.
The authority is a 32-byte Ed25519 key. Hybrid authorization additionally
requires a trusted, role-scoped ML-DSA-44 enrollment. Keys are never compressed
or replaced with unverified commitments.

| Offset | Bytes | Field |
|---:|---:|---|
| 0 | 4 | Magic and version: ASCII CTC1 |
| 4 | 1 | Authorization mode: 0 classical, 1 hybrid |
| 5 | 3 | Reserved, must be zero |
| 8 | 32 | Mint identifier |
| 40 | 32 | Ed25519 authority |
| 72 | 8 | Balance (u64) |
| 80 | 8 | Outgoing nonce (u64) |
| 88 | 8 | Key epoch (positive u64) |

No padding, implicit defaults, unknown modes or trailing extension bytes.
The codec is a strict copying Python reference, **not zero-copy native code**.
No mint data layout, token creation, issuance, burn, close, rotation, delegation,
freeze, rent, CPI or account reallocation is implemented. This narrower feature
set is why a raw size comparison is not a feature-equivalent benchmark.

The 160-byte CTR1 fixture intent contains the 8-byte header (CTR1, mode, three
zero reserved bytes), four 32-byte identifiers (unique realm, source cell,
destination cell, mint), and three u64s (amount, source nonce, key epoch).
Exact signed data is either the classical token fixture domain followed by the
intent bytes, or the existing PQ Crust detached hybrid format over that same
intent's digest. Hybrid spending uses a trusted fixture enrollment matching
the subject (source authority), role, epoch, target, fixture network and suite;
both signatures must verify. No fallback is allowed. The classical path is
only available for explicitly classical cells.

Neither fixture mode offers chain-native authorization. The realm and account
mapping, current cell states and enrollment must come from a trusted fixture
configuration; callers must not accept these from untrusted messages. A realm
must be unique to its logical fixture ledger; cell IDs must not be reused across
ledger incarnations. Changing a realm, recipient, amount, nonce, or epoch
requires new signatures. Replaying against the same old snapshot is explicitly
possible: the preview has no persistence, concurrency control or finality.

## 2. Composable transition boundary

`stdlib/token.crust` supplies checked arithmetic in the existing typed Crust
language. The host reference checks canonical state, matching mint, source
nonce, selected mode, epoch, non-aliasing IDs, and detached signatures before
returning two immutable replacement cells. Rejection returns no update.

A successful update conserves the sum of the two balances, increments the
outgoing nonce and preserves all unrelated fields. The caller would need an
atomic compare-and-commit of both exact before-state cells; this function does
not commit state. The Lean file supplies candidate model theorems for bounded
arithmetic, conservation, replay nonce and hybrid conjunction. It needs fresh
kernel replay and implementation correspondence. It does not prove the Python
host, codec, cryptography, account ownership or emitted instructions.

## 3. Honest baseline and measurements

Use the [Solana original token account reference](https://solana.com/developers/docs/tokens/basics/create-token-account)
for the 165-byte legacy SPL balance account baseline.

| Item | Crust fixture result |
|---|---:|
| Balance cell | 96 bytes |
| Raw data saving vs 165-byte account | 69 bytes (41.82%) |
| Canonical fixture intent | 160 bytes |
| Classical detached signature | 64 bytes |
| Hybrid detached signatures | 2,484 bytes |
| Additional hybrid public key, excluding enrollment metadata | 1,312 bytes |
| sBPF ELF size, compute units, rent, transaction fee | Not measured |

Detached signatures and keys are not native transaction payloads. The registry
and enrollment footprint, message transport, verification costs, program/mint
rent and transaction overhead must be counted separately. Smaller cells do
not automatically mean lower fees, and there is no SPL wallet/DEX compatibility.

## 4. Native Crust Core acceptance gates

- Publish a pinned local benchmark harness. Compare equivalent native hello,
  counter, checked transfer, mint/burn, and token policy operations against
  Pinocchio and SPL/Token-2022. Report ELF bytes, instruction/CU distribution,
  state and all auxiliary accounts, signature bytes, and failure-path costs.
- Add typed bounded account views with explicit ownership, writability,
  initialization, layout and non-aliasing checks, preserving checked arithmetic.
  Measure zero-copy only after a reviewed native implementation exists.
- Add independent runtime tests, exact emitted-byte checking and Lean
  refinement over the supported instruction subset and account model.
- Specify atomic state commit, mint/supply accounting, key rotation/revocation,
  replay persistence, and approved initialization/closure semantics before
  any live use. Explicit authority checks cannot be optimized away.
- Define an opt-in SPL adapter; no implicit conversion, no wrapping or asset
  movement until separately reviewed. Actual CPI and wallet support require
  implementation and benchmarks; this independent codec is not SPL-compatible.
- Keep native PQ enforcement disabled until actual verification and authority
  binding are implemented and independently reproduced under runtime limits.
  Separate classical and hybrid benchmark categories. Do not compress or
  downgrade cryptographic signatures to win a benchmark.
- Keep Bitcoin evidence anchors and Ethereum origin attestations independent
  of Solana settlement. A proof capsule is not a transfer authorization.

## 5. Local reproduction

From the repository root, with the existing pinned optional crypto dependency
installed:

    python3 -m unittest -v tests.test_crust_token
    python3 -m crust_token
    lean CrustToken.lean

The test suite exercises boundary layouts, 4,401 arithmetic cases through
both current Crust backends plus an integer oracle, synthetic signature
verification, nonce replay against updated state, realm/request/key binding,
and missing or unsupported protection. Crypto integration uses disposable
test keys only; a missing optional provider skips crypto tests and evaluation
refuses authorization. No RPC calls, real wallets, signing of transactions,
submission or deployments are used.

The Lean command is a separate gate: no kernel pass is claimed for this draft.
