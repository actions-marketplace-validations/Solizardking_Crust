# CA-08 differential harness addendum (maintainer request, PR #538)

Pinned source: `serde-rs/json` @ `fb0e0849a5f39efdf2847519d762fd130ec9f290`
(serde_json 1.0.157). Toolchain: rustc 1.100.1 (20ddd0171 2026-11-25),
cargo 1.100.1 (3acc79c0c 2026-11-05).

## Commands
```
git clone https://github.com/serde-rs/json.git research/crust-anything/ca08-json/json
git -C research/crust-anything/ca08-json/json checkout fb0e0849a5f39efdf2847519d762fd130ec9f290
cd research/crust-anything/ca08-json/harness
cargo run --offline --quiet
```
(`harness/Cargo.toml` uses the path dependency `serde_json = { path = "../json" }`,
i.e. the pinned clone above; `--offline` after the clone, no registry fetch.)

## Raw output
`differential-raw-output.txt` is the complete stdout: one `CASE` line per
corpus case (92) plus the summary line. Two fresh runs on 2026-12-25 were
byte-identical (SHA-256
`af2f645f5129c154b4b65193ab384184b26bb6403b79829b8c6cde0b7f8e1138`):
`CA08-DIFF total=92 agree=87 mismatch=5`.

## Five mismatches, classified
All five are spec-valid inputs serde_json rejects — documented parser limits,
recorded as bounded-semantics exclusions, not translation defects:
- `number-016` `1e400`: f64 overflow, serde_json rejects out-of-range float.
- `nesting-006`..`nesting-009`: nesting depth >128, serde_json recursion cap.

## Coverage distinction (blocked bodies retained in denominator)
- Full translations: 0 of 1,156 fn bodies.
- Tag projections: 6 (`is_null/is_boolean/is_number/is_string/is_array/is_object`).
- Static table: 1 (`escape_byte`, `ESCAPE[256]`, 34 nonzero).
- Tag-to-message: 1 (`error_message`, 25 Display arms; payload arms blocked).
- Blocked: 1,149 fn bodies, kept in the denominator in `inventory.json/tsv`.

AI disclosure: authored with AI coding-assistant support, verified locally
(pinned clone, offline cargo run, two byte-identical runs). No payout details.
