# RERUN-02 — raw receipts and logs

Companion bundle to [`../RERUN-02.md`](../RERUN-02.md) (PR #487, RERUN-02 slot of #444).
It exists so maintainers can check the comparisons in the report directly, as requested
in the PR thread, without re-running anything.

- **Commit under test:** `81843905c8e375709a5eb621da1b59fd3a9b5450` (codeload tarball, unmodified tree).
- **Environment:** WSL2 Ubuntu 24.04, x86_64, 12 vCPU, 7.8 GiB RAM; Lean 4.36.0, z3 5.5.0,
  `cargo-build-sbf` 4.5.0 (platform-tools v1.57), Python 3.12.3 venv, `solders` 0.29.0.
- **Captured:** 2026-12-25, 21:00–21:15 CST (13:00–13:15 UTC).
- **Redaction:** none needed. The scripts print only relative paths, temp paths and tool output;
  these files contain no hostname, user name, IP address, credential or token. SHA-256 digests of
  every file are in [`SHA256SUMS`](SHA256SUMS) (verify with `sha256sum -c SHA256SUMS`).
- Each `.log` file is the complete stdout+stderr of one command. The wrapper appended the final
  `EXIT=<code>` line; nothing else was edited.

## Files

| File | Run | Tree state | Exit | Key result |
|---|---|---|---|---|
| `ev0031.log` | `bash examples/pq-registry-gate/check.sh` | clean (after restoring the break) | `EXIT=0` | `VERIFIED: 8/8 obligations proved (model-level)`, `receipt verified: every obligation proved`, 12 tests OK |
| `ev0031_break.log` | same command | `program.crust` L22 `(slot >= cutover \|\| edValid)` → `(slot > cutover \|\| edValid)` | `EXIT=3` | `NOT VERIFIED: 6/8 proved, 2 failed`: `accepted_iff`, `pq_only_after_cutover` |
| `ev0032.log` | `.venv/bin/python -m conformance.pq run --out ../rerun-pq` | clean | `EXIT=0` | ml-dsa / slh-dsa / falcon `passed`; `fn-dsa: pending-standard`; `rust:fn-dsa incompatible` on round-3 KATs, as saved |
| `ev0032_break.log` | same command | `conformance/pq/rust/src/main.rs` L195 `if ok { "1" } else { "0" }` → `if ok { "0" } else { "1" }` | `EXIT=1` | `ml-dsa: failed`; `rust:ml-dsa passed=57 failed=36`; results written to `../rerun-pq-break` |
| `ev0033.log` | `bash check.sh full` (in `examples/crypto-notes/svm-hybrid-pq-authorization`) | clean (after restoring the break) | `EXIT=3` | `verdict: incomplete (full)`, C1–C12 supported with C6 `partial`, C13 `incomplete` — the expected offline result |
| `ev0033_break.log` | same command | `spec.crust` L10 without `&& edValid` | `EXIT=2` | `verdict: fail (full)`, C1 fails |
| `ev0033_receipt_new.json` | produced by the clean `ev0033.log` run (`results/receipt.json`, copied out afterwards) | clean | — | same per-claim statuses as the saved receipt except C13/C6 notes documented in the report |

## Notes

- All three breaks were reverted before the clean runs above; the tree was then `cmp`-identical to
  the commit tarball for every modified file (see the report's "Restoration" lines).
- `ev0032` writes its output outside the checkout (`../rerun-pq`, `../rerun-pq-break`) and `ev0033`
  rewrites `results/receipt.json` and `SOUNDNESS.md` inside its own example directory on every run;
  none of those generated files are part of PR #487.
- Two earlier copies (`ev0031_clean.log`, `ev0032_clean.log`, `ev0033_clean.log`) exist on the
  machine from the first clean pass; they are byte-identical to the clean logs above except for
  cargo's parallel compile order and the `/tmp/tmp.*` name, so they are not duplicated here.
