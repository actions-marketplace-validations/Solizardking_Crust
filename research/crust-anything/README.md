# Crust Anything

Independent experimental source migration project inspired by [Blood Anything](https://github.com/cmdr-chara/blood-anything), not affiliated with it. Aim: automatically translate Rust bodies to native Crust, compile the outputs and validate behavior. Compare against the exact ten-library corpus. The current reference reports 3,629/6,696 generated bodies (54.2%), 1,873 runtime-checked functions and 91,886 comparisons. 6,696/6,696 is a stretch goal, not an existing outcome.

Read [COVERAGE.md](COVERAGE.md) for the unified lane-by-lane snapshot, or the public page at https://crust.trade/anything after deployment. Each lane retains its own denominator and evidence scope.

## First bootstrap (not typed Rust translation)
The intentionally conservative selected-file translator extracts top-level public scalar candidates and uses Crust's real parser and type checker. On the pinned MIT-licensed factorial fixture one of three public candidates is emitted automatically; two are explicitly blocked (range/product and BigUint). The target interpreter matches Python math.factorial for 0 through 20 and traps at 21. No Rust compiler is installed on this host, so no Rust runtime comparisons yet. Generated count is selected-file syntax candidates only; do not compare to the active rustc denominator. The fixture and its MIT license are preserved in fixtures/.

Run from repo root:
```sh
PYTHONPATH=. python3 research/crust-anything/translate.py research/crust-anything/fixtures/factorial.rs /tmp/ca-port
PYTHONPATH=. python3 research/crust-anything/test_bootstrap.py
```
The bootstrap only accepts explicitly selected trusted plain Rust files. It is not a general parser, cfg resolver, proof of source equivalence, Cargo runner or sandbox. Do not process unreviewed project build scripts or macros. Replace the syntactic front end with pinned rustc typed expanded inventory before scoring the full corpus.

## Next
1. Freeze exact Blood Anything reference revision and rustc target/features; build immutable IDs for each active body (exclude derived implementations, count originals once, preserve blocked bodies). Record cargo dependency and license pins; build reviewed dependencies in an isolated no-credentials environment.
2. Add typed lowering for scalar arithmetic including checked/wrapping distinctions, then aggregates, flow/borrows, calls and generics; report blocked functions and dependent callers with reasons. Do not silently substitute hand-written functions or unsafe assumptions.
3. Emit genuine .crust, check/lower through the compiler and run deterministic Rust/Crust differential tests on benign local fixtures. Distinguish generated, checked, executable, tested, and proved; count each independently.
4. Build host native experiments on the reviewed LLVM backend and optional Solana-compatible subset only where appropriate, without altering the sBPF backend. Do not claim an entire library port from isolated bodies.
5. Publish per-library coverage, compile/time/memory, seeded comparisons and limitations. Independent repetition required before marketing comparisons.

## Fellowship lanes (funded commitments)
CA-01–10 in corpus.json were funded as owner-approved commitments via [PR #522](https://github.com/Solizardking/Crust/pull/522): 0.25 SOL each, 2.50 SOL total. The canonical bounty ledger owns status and payout terms. One lane per contributor. Each lane delivers an audited input inventory, reproducible automatic subset lowering with a documented baseline and a meaningful verified improvement, exact source/tool pins, compile and differential evidence for supported functions, explicit blocked reasons, licensed attribution, and signed-off PR. Numeric/JSON/regex/image test inputs must be bounded and benign, local only. No security/exploit work, real data, deployed programs, credentials, transactions, or wallets. Individual acceptance requires independent maintainer review; full coverage is not a minimum bounty requirement. No new commitments or payouts are created by this document.

## Refresh the consolidated snapshot

Run `python3 -B scripts/build_anything_catalog.py` after reviewing each lane and updating coverage-notes.json. Run the same command with `--check` to confirm deterministic output. The website and Markdown are dated snapshots; the ledger and GitHub issue remain authoritative for current terms. A newly accepted PR that differs from the recorded evidence requires a notes update, not an inferred coverage claim.
