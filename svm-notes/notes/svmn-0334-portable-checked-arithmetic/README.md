# SVMN-0334: Portable checked arithmetic — do Linux and macOS agree?

Status: author-run on Linux; ubuntu+macOS GitHub Actions run passed
(https://github.com/creasylol/Crust/actions/runs/51743548485);
independent review pending. Bounty SVMN-B03, issue #334.

## Claim and scope

For a synthetic corpus of 146,344 checked add/sub cases over `u8`, `u64`,
`i64` and `u128`, Rust `checked_add`/`checked_sub` host builds produce
byte-identical canonical results on Linux and macOS, in debug and release,
and every result matches an independent Python big-integer oracle.
This establishes host-build agreement for this corpus only. It does not
establish anything about SBF/on-chain execution, other compilers, or
arithmetic operations other than checked add/sub.

## Model and assumptions

- Semantics: result is the exact integer sum/difference if it lies in the
  type's range, otherwise the explicit token `overflow`. No wrapping,
  saturation, or panicking arithmetic is used.
- Corpus (deterministic, seed 20261224): exhaustive `u8` add/sub pairs
  (131,072 rows); boundary pairs for `u64`/`i64`/`u128` (0, 1, 2, -1,
  MIN, MIN+1, MAX-1, MAX, mid-range, powers of two ±1 within range);
  2,000 fixed-seed sampled pairs per type. Total 146,344 rows.
- Expected values come from `gen_corpus.py`, a Python big-integer oracle
  written separately from the Rust runner. `verify.py` recomputes via an
  independent width-masking path. The Rust runner (`runner.rs`) is a third
  implementation using native `checked_add`/`checked_sub`.
- Trusted components: Python 3 and rustc on each host; SHA-256 for byte
  identity of corpus and canonical outputs. A hash identifies bytes; it is
  not a proof of correctness.
- Synthetic local examples only. No live programs, network, keys or funds.

## Reproduction

Source commit: see EVIDENCE.json. From this directory:

```sh
python3 gen_corpus.py corpus.csv
python3 verify.py corpus.csv
rustc --edition 2021 -C debug-assertions=on -o runner-debug runner.rs
./runner-debug corpus.csv out-debug.csv
rustc --edition 2021 -O -o runner-release runner.rs
./runner-release corpus.csv out-release.csv
sha256sum corpus.csv out-debug.csv out-release.csv   # shasum -a 256 on macOS
```

Expected: corpus sha256
`4958914a15b04cb23768355e1f699543a3695435e6ca3896644424348751d304`;
canonical output sha256
`2c8830c17ebb8567cd316f79697712de1e8f4fac5dfbbb7e2377d722743fd334`
in all four runs (Linux/macOS × debug/release); 146,344 rows,
0 mismatches everywhere. Platform metadata (OS, arch, versions) is
recorded separately in EVIDENCE.json so it cannot hide a result
difference: the canonical output contains results only.

Negative control: corrupting one expected value
(`sed '2s/.*/u8,add,0,0,999/' corpus.csv > corpus-bad.csv`) makes both
`verify.py` and the Rust runner report exactly 1 mismatch and exit 1 —
the comparison fails closed.

## Results

- Linux x86_64, Python 3.12.3, rustc 1.100.1: debug and release both
  146,344 rows, 0 mismatches, canonical hash as above. Negative control
  rejected (1 mismatch, exit 1) by both verifiers.
- macOS + Ubuntu GitHub Actions: run
  https://github.com/creasylol/Crust/actions/runs/51743548485 passed
  both legs (debug + release, negative control rejected), corpus and
  canonical output hashes matching the Linux author run above.
- No disagreements, timeouts, or incomplete checks. No mathematical
  proof is claimed: exhaustive only for `u8`; wider types are
  boundary + sampled, so untested pairs are unproved.

## Limitations

- Host builds only; no SBF execution claim.
- Exhaustive coverage only for `u8`; `u64`/`i64`/`u128` are boundary
  pairs plus a fixed-seed sample.
- Oracle and verifier share a language (Python); the Rust runner is the
  independent implementation, and all three agree.
- One rustc version per platform as recorded; other toolchains untested.

## Independent review

Pending. No real keys, wallet connection, live funds or private data.

AI assistance was used in drafting and running this note and is disclosed
in the PR.
