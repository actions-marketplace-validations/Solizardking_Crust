# RESULTS: percolator-antt (frozen 2026-12-19)

AnTT work is wound down; this repo is frozen. The detail, with commits and times, is in `ZTS.md` (the section
"RESULTS: the declared insurance module, full promise set, bytes chain" and the log above it).

## The insurance module, declared (svm.sBPF.Decl), full promise set

Gate: `antt check --no-cache src` exit 0 (4384 declarations), `tools/slop_check.py` 0.

Ten promises, each with a non-vacuity witness: share-sum on every trace of the declared world (`share-traceD`);
conservation per op (`dep-cons`, `wd-claim`, `req-cons`, `cancel-cons`); owner-only (`owner-onlyD`); no double claim
(`wd-claim`); claim without a separate exit at pool delay 0 (`wd-live-world`); close returns lamports (`close-rent`);
delay (`delay-wd`); liveness in the declared world (`req-live-world`, `wd-live-world`).

Audit surface (`tools/surface_full.py`, exact name resolution, promises + witnesses):

| part | lines |
|---|---|
| P1: 146 declared handlers + 70 program helpers | 216 |
| P2: promise statements | 34 |
| P3: definitions, incl. the premises ReqOk 10, WdOk 12, CoreOk 14 | 110 |
| P4: witness statements | 20 |
| **total** | **380 = 1.63x the 233-line program (2.60x the 146 declarations)** |

Counted apart: O1 svm 552; the other programs' models (Core / vault / Global / token) 1737.

Trust: no named trust assumption. Core's run of the payout CPI is derived from Core-side pre-state facts
(`CorePaysD.core-paysD`). This holds relative to the Core and SPL-token MODELS in the world.

## The bytes chain (O2)

`entry-on-bytes3`: the declared world's run of the module succeeds with `post` => the bytes the runtime loads from the
shipped ELF halt with r0 = 0 on the image of `post`.

Pieces: `entry-enc` / `entry-code`; `entry-okAt` (OkAt discharged on every path); the CPI callee stage from Core's
model (`callee-shapeD`, `pool-callD`); the timestamp gap closed by `runP-ts` + `entry-dead`.

Its premises are the runtime ones insFull's chain also names (ELF loaded, entry, clock, WfX, NX, bounds, budget
10240 + stepsS, callee, prog, key 9 = Core), plus `StagesD` / `WdPda` for a CPI op.

Witnesses: `nv-entry-bytes` (close fixture, 27986 CU); `nv-entry-bytes3` (funded deposit in the declared world, 28202 CU).

O3 kernel: judge 20.6K Rust trusted + proved 20.8K second check.

## Open gaps

- Core's books covering the cash bucket are premises (CoreOk), not derived from Core invariants on reachable states.
- Token-2022 is not covered (CoreOk fixes SPL Token).
- No joint witness for the withdraw path of `entry-on-bytes3`.
- Init is not covered.
- Promises 2 / 4a / 4c / 5 are handler-level; 1 / 3 / 6 are at the world level.

## Earlier probes (measured, ZTS.md)

| probe | verdict |
|---|---|
| ShareSum re-proof | NO-GO: 364 vs 499 = 1.37x |
| Anchor-style Decl layer | KILL: deposit glue 78 closure_loc |
| VC-gen | not a win: ShareSumD 65 closure_loc |
| Making share-traceD real (withdraw + re-entry + witness) | first surface 279 = 1.20x |
