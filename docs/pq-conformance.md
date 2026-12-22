# PQ signature conformance

`conformance/pq` runs public NIST test vectors against the post-quantum
signature code Crust and its sibling stack actually ship, and writes one
result file per scheme. Evidence class: **`signature-conformance`**. It is
kept apart from model proofs (Lean / kernel evidence) and from executable or
on-chain evidence (receipts, deployed programs), and implies neither.

```sh
python3 -m conformance.pq                      # all tracks, vendored subset, writes results/
python3 -m conformance.pq run --scheme ml-dsa  # one track
python3 -m conformance.pq fetch --check-subset # download full set, check hashes and subset rule
python3 -m conformance.pq run --full           # all tracks on the full fetched set
python3 -m conformance.pq verify-vectors       # hash-check the vendored subset only
```

The ML-DSA Python track needs `pip install -r requirements-pq.txt`. The Rust
tracks need a working cargo toolchain with a C linker; the runner builds
`conformance/pq/rust` with `cargo build --release --locked` (set
`CRUST_PQ_CARGO_TARGET_DIR` to move the build, or `--rust-bin` /
`CRUST_PQ_RUST_HARNESS` to use a prebuilt harness). Missing tools make a
track `not-run` with the reason; nothing is ever marked passed without
running.

## Vectors

All sources are official and pinned by URL and SHA-256 in
`conformance/pq/vectors/MANIFEST.json`.

| Track | Source | Pinned |
| --- | --- | --- |
| ML-DSA (FIPS 204) | NIST ACVP-Server `gen-val/json-files/ML-DSA-{keyGen,sigGen,sigVer}-FIPS204/internalProjection.json` | commit `3adf0837732eab0f801b387692b2db2166687208` |
| SLH-DSA (FIPS 205) | NIST ACVP-Server `gen-val/json-files/SLH-DSA-{keyGen,sigGen,sigVer}-FIPS205/internalProjection.json` | same commit |
| Falcon-512 | Falcon round-3 KAT `falcon512-KAT.rsp` from `https://falcon-sign.info/falcon-round3.zip` (byte-identical in NIST's round-3 `Falcon-Round3.zip`) | zip and member SHA-256 |

`internalProjection.json` is NIST's own join of `prompt.json` and
`expectedResults.json` for the same vector set.

**Falcon round-3 and FN-DSA are separate schemes here.** They share key and
signature lengths and nothing else, so each has its own name and track:

| Scheme version | Track | Status |
| --- | --- | --- |
| `falcon-round3` | `falcon`: the official KATs through a reference verifier | passed |
| `fn-dsa-draft-0.4.0` | `fn-dsa`: self-consistency and cross-format refusals | `pending-standard` |

FIPS 206 is not final and the pinned ACVP-Server tree has no FN-DSA directory.
This suite does not invent FN-DSA vectors, and the `fn-dsa` track can never
report `passed`. Final FIPS 206 will be a third scheme with new keys. Keys are
never converted between formats.

The repository vendors a deterministic subset (gzip JSON for ACVP, verbatim
`.rsp` records for Falcon) so the suite runs offline. Whole upstream test
cases are selected; none is edited. The rule for each file is in the
manifest (`subset.rule`), for example: ML-DSA sigVer keeps, per test group,
the first case for each distinct `(testPassed, reason)`; SLH-DSA sigGen keeps
the first case of every non-preHash group. `fetch --check-subset` rebuilds
each subset from the full file and compares the content hash.

## Implementations

| Track | Implementation | Why this one |
| --- | --- | --- |
| ML-DSA | `cryptography` == pin in `requirements-pq.txt` | used by `pq_shield.py`, `pq_registry.py`, `crustcli/pq.py`, `shield_edgenet.py` (ML-DSA-44) |
| ML-DSA | RustCrypto `ml-dsa` 0.1.2 | pinned by bunker-mode / clawd-wallet |
| SLH-DSA | RustCrypto `slh-dsa` 0.2.0 | pinned by bunker-mode |
| Falcon round-3 | `conformance/pq/falcon_round3.py` | standard-library reference verifier written from the round-3 specification; test use only |
| FN-DSA draft | Pornin `fn-dsa` / `fn-dsa-vrfy` 0.4.0 | pinned by bunker-mode |

`conformance/pq/rust/Cargo.lock` is committed and the runner refuses to run
if it drifts from the bunker-mode pins.

What each check does, and what is skipped, is written into every result file
(`implementations[].checks`, `skip_reasons`). In short:

* **cryptography / ML-DSA**: keyGen (public key only; the API exposes the seed
  form, not the expanded secret key) and sigVer for the external/pure,
  internal and external-mu interfaces. sigGen is skipped: the API cannot load
  an expanded FIPS 204 secret key and signs only hedged with its own
  randomness. As a separate, clearly labelled mode it verifies each sigGen
  vector's expected signature. HashML-DSA (preHash) is not exposed.
* **ml-dsa / slh-dsa**: keyGen (pk and sk), sigGen (exact signature bytes,
  deterministic and with the vector randomness) and sigVer, for every
  parameter set; preHash variants are not exposed by these versions.
* **falcon_round3 / Falcon**: each KAT signature must verify, and must fail once a
  message bit is flipped. All 100 KATs pass with `--full`; the vendored subset has 10.
* **fn-dsa 0.4.0 / FN-DSA**: 20 generated keys sign and verify, each side refuses the
  other's keys, and round-3 refuses the draft's signatures.
* **fn-dsa 0.4.0 / Falcon**: `incompatible`. fn-dsa 0.4.0 is a pre-standard
  "best guess" FN-DSA whose README warns that keys and signatures are not
  backward compatible. It rejects every round-3 KAT public key at decode
  (its 14-bit packing is little-endian; the round-3 keys unpack cleanly only
  big-endian, see `format_probe`), its signing-key decode rejects the KAT
  private keys, and its message hashing differs from round-3. This is a
  format mismatch, not a measured conformance failure, and there is no
  official vector set in fn-dsa 0.4.0's format to run instead. The practical
  reading: keys and signatures from the bunker-mode Falcon path are not
  interchangeable with Falcon round-3 or (yet) with a published FN-DSA.

## Status values

`passed` — at least one implementation ran and every case it ran matched.
`failed` — some case mismatched (listed under `failures`). `incompatible` —
the implementation ran but rejected the vector encodings as outside its
format. `not-run` — no implementation could run (reason given). `pending-standard` — FN-DSA only:
there is no standard to conform to yet; `checks_status` says whether its own checks held. Counts are
`passed` / `failed` / `skipped` (+ `incompatible`) per implementation and per
mode.

## What passing does and does not mean

Passing means the named library build reproduced the listed public vectors
in the recorded environment. It does **not** mean:

* an audit, a side-channel or constant-time review, or FIPS 140 / CAVP
  validation;
* that any program verifies these signatures on-chain, or that an sBPF
  build behaves like the host build tested here;
* anything about the surrounding protocol (key registry, attestation format,
  replay rules), which other Crust evidence covers;
* coverage of the full vector set unless `vector_set` says `full`.

Every key in these vectors is a public test key. Never fund or trust one.
