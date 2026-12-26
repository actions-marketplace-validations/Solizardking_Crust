# CA-08 (#519): serde-rs/json automatic translation

Pinned source: `serde-rs/json` @ `fb0e0849a5f39efdf2847519d762fd130ec9f290`
(serde_json 1.0.157, MIT OR Apache-2.0; licenses preserved verbatim).

## Counts (separate, blocked kept in denominator)
- Inventory: 1,156 fn bodies (`inventory.json` / `inventory.tsv`, stable IDs)
- Generated: 8 functions / 7 fn bodies (0 hand-ported counted)
- Type-checked: 8 · Executable: 8 · Runtime-tested: 8 · Formally proved: 0
- Blocked: 1,149 fn bodies outside the bounded subset

## Subset (all synthesized by `lower_json.py` from parsed source)
1. `is_null/is_boolean/is_number/is_string/is_array/is_object` — from
   `pub enum Value` variant order + `is_*` bodies (`src/value/mod.rs`).
   `is_i64/is_u64/is_f64` blocked: inner Number representation.
2. `escape_byte(b)` — static `ESCAPE[256]` table (`src/ser.rs`), 34 nonzero.
3. `error_message(tag)` — `Display for ErrorCode` arms (`src/error.rs`),
   25 messages; Message/Io payload arms blocked (empty string).

## Rust differential (separate harness, pinned build)
92-case JSON corpus vs pinned serde_json: agree 87, mismatch 5
(`1e400` out-of-range + nesting depth >128 x4 — documented serde limits),
2 runs identical.

## Reproduce
```
python3 research/crust-anything/ca08-json/lower_json.py /path/to/serde-rs-json
PYTHONPATH=. python3 -m unittest discover -s research/crust-anything/ca08-json -p 'test_*.py' -v
```

## Limitations & AI disclosure
Source-level inventory (not HIR/MIR); kind/tag encoding is declaration
index, not a Value representation; no formal proofs; no live systems,
funds, keys, signing, or deployment. Authored with AI coding-assistant
support, verified locally against Crust's parser/typechecker/interpreter.
Signed-off commit. No payout details in this PR.
