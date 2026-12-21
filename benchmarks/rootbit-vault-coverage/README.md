# Crust × Rootbit: Vault Coverage lowering experiment

This is a **hybrid** executable: the exact Rootbit v2.5.0 baseline with
only opcode 10's arithmetic arm replaced by source-driven Crust lowering.
The dispatcher, loader, ELF size, and the other 13 operations are retained.
This is neither a full native Crust port nor an official leaderboard entry.

## Rust harness result

| Workload | Rootbit v2.5.0 | Crust-lowered hybrid |
| --- | ---: | ---: |
| Vault Coverage (10,000 paired successes) | 53 CU | 50 CU |
| All 14 operations (140,000 paired successes, mean) | 237.244607 CU | 237.030321 CU |
| Full ELF size | 10,248 B | 10,248 B |

Vault Coverage improved by 5.66% on every paired success. The other 130,000
pairs tied. Both builds passed the unmodified harness's output-oracle check.
See [Rust receipt](rust-receipt.json), [environment](environment.json), and the
raw CSV SHA-256 digests. The regenerated CSV fields say `rootbit` for both builds because
both were replayed in that harness slot; file names identify the variants.
The Rust corpus is success-only; the separate Python replay covers failures.

## Rootbit's pinned Rust harness (local only)

Use Python 3.12 and Rust 1.100.1. Set `PYTHONPATH` to the authorized Crust
checkout and run `bash lab/rust_replay.sh` from the scratch directory.
The script compiles the unmodified `decisions` binary with `Cargo.lock`,
runs each ELF in the same Rootbit slot in separate scratch directories,
then verifies fixture ordering, artifact hashes, and paired CU results.
The Rust harness itself asserts output account bytes against the oracle.
The summary records raw CSV digests; regenerate CSVs with the script.

## Separate Python replay

Put this directory at `lab/` in a new scratch directory. Use authorized
access to Crust at 991e40e8a3cb0badd0d9c8766a9001ecaf3cf044 (the compiler
frontend is not redistributed here), Rootbit at
e582f7d8cfd868076718add547b241a0d04b6fce (v2.5.0), and Lean-Rattle at
d9db05979dbe443e50ad96aaa45c0f5a1b36365a. Put the two upstream checkouts
next to lab as `rootbit/` and `upstream/`. Use Python with Solders 0.29.0.

```sh
cd rootbit
python rootbit.py --compact-errors compare/full.root -o ../rootbit.so
python rootbit.py --compact-errors ../lab/rootbit-single.root -o ../rootbit-single.so
python compare/full.py ../upstream > ../full.csv
cd ../lab
export PYTHONPATH=/absolute/path/to/authorized/Crust
python coverage.py coverage.crust ../crust.so
python integrate.py
python replay.py --seed 560011 > fresh-reproduced.json
python full_replay.py > official-reproduced.json
```

Only the upstream Python vector sources are needed; do not run the
unofficial compiler snapshot. No wallet, RPC or deployment is required.

The Rootbit single-op comparison is reported separately from the full
hybrid comparison. The official corpus is success-sampled, not exhaustive.
The fresh opcode-10 lane additionally checks staged underflow and unchanged
output account on rejection. The results are local observations, not a
formal equivalence proof. Rootbit's official Rust harness is pinned to
LiteSVM 0.18.1; this independently repeats the corpus on the same pinned
Solders Python runtime for both artifacts. The Rust receipt is separate from the Python reports.

## Python replay cross-check

- All 140,000 official accepted cases matched the oracle for both ELFs.
- Vault Coverage: 50 vs 53 CU on all 10,000 paired successes (5.66% lower).
- The other 130,000 paired observations tied. Aggregate mean: 237.030321 vs 237.244607 CU.
- Both full ELFs: 10,248 bytes. The isolated comparison is 536 B / 50 CU
  for Crust vs 568 B / 54 CU for the separately compiled Rootbit counterpart.
- Fresh opcode-10 replay: 10,000 successes and 1,006 rejections matched
  for each artifact, with unchanged output accounts on rejection.
