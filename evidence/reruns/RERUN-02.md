# RERUN-02 — Rerun three Crust results: post-quantum programs

- **Slot:** RERUN-02 (EV-0031, EV-0032, EV-0033), issue #444
- **Commit:** `81843905c8e375709a5eb621da1b59fd3a9b5450` (source archive of that commit from codeload.github.com; no later commits used)
- **Date of runs:** 2026-12-25, ~12:50–13:07 UTC
- **Submitter:** qq378678345-ship-it
- **AI disclosure:** Yes. An AI coding agent (WorkBuddy, Claude-based) installed the toolchains, ran every command below, made and reverted the deliberate breaks, and drafted this report from its logs. The submitter requested the work and is accountable for the submission. Where the instructions were unclear, the choice made is stated in “Notes, fixes and unclear points”; no result below is reported as better than it was.

## Machine and tool versions

- **Host:** Windows 11 x86-64 running WSL2; guest `Linux 6.18.58.1-microsoft-standard-WSL2 x86_64`, Ubuntu 24.04.5 LTS
- **Processor:** 13th Gen Intel(R) Core(TM) i7-1355U, 12 logical CPUs, 7.8 GiB RAM
- **Python:** 3.12.3 in a virtual environment; `cryptography 50.0.0` (requirements-pq.txt), `z3-solver 5.5.0`, `solders 0.29.0`
- **Solana tools:** `cargo-build-sbf 4.5.0`, agave/solana-release v4.4.2, platform-tools v1.57 (Rust 1.95.0); installed from the pinned archives that `scripts/pq_registry_gate_tools.py` names and checked against its SHA-256 values (`165d29fa…` agave, `b0f7af10…` platform-tools)
- **Rust used by the harness:** `rustc 1.95.0-dev (ae660768a 2026-08-17)`, `cargo 1.95.0 (bbbd3a760 2026-07-09)` — the compiler inside platform-tools v1.57, exposed through rustup as a linked toolchain named `1.95.0-sbpf-solana-v1.57` (the name `cargo-build-sbf` itself created)
- **Lean:** 4.36.0, commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` (release tarball)
- **GCC:** 13.3.0 (only used by the toolchain, not by the checks)

Results were written outside the checkout where the scripts allow it (`../rerun-pq`, `../rerun-pq-break`) so that `conformance/pq/results/` and the rest of the tree stayed untouched; `EV-0033` writes `results/receipt.json` and `SOUNDNESS.md` inside its own directory as part of its normal run, and **none of the files such runs touch are part of this commit**.

## Summary

| Result | Command | Exit code | Saved receipt | Verdict |
| --- | --- | --- | --- | --- |
| EV-0031 | `examples/pq-registry-gate/check.sh` | 0 | verified unchanged | reproduced, no differences |
| EV-0032 | `python3 -m conformance.pq run --out ../rerun-pq` | 0 | same pass/fail counts; only environment/compiler metadata differ | reproduced (differences listed below) |
| EV-0033 | `examples/crypto-notes/svm-hybrid-pq-authorization/check.sh full` | 3 | differs only in the expected offline/online item and Python patch version | reproduced as the issue describes (`incomplete`, exit 3) |
| extra | `python3 -m unittest -v tests.test_pq_registry_verifier tests.test_pq_gate_registry_link` | 0 | — | 12 tests OK |

---

## EV-0031 — `examples/pq-registry-gate` (svm-000003, PQ authorization gate)

**Command** (from the checkout, with the venv's `python3` first on PATH):

```
bash examples/pq-registry-gate/check.sh
```

**Exit code:** 0

**Final output** (non-compile lines; the script first ran `cargo-build-sbf --arch v3 --tools-version v1.57 --sbf-out-dir <tmp> -- --locked`, `Finished release profile [optimized] target(s)`):

```
crust_pq_verifier.so: OK
/root/crust_pq/examples/pq-registry-gate/program.crust: ok
classical_alone_denied: proved via lean-local
unregistered_denied: proved via lean-local
accepted_iff: proved via lean-local
hybrid_before_cutover: proved via lean-local
pq_only_after_cutover: proved via lean-local
expired_denied: proved via lean-local
key_set_after_cutover_denied: proved via lean-local
bindings_required: proved via lean-local
receipt -> /tmp/tmp.1pFzvKmo8K/receipt.json
VERIFIED: 8/8 obligations proved (model-level)
obligation classical_alone_denied: kernel re-check accepted, axioms match
… (all eight obligations the same) …
obligation bindings_required: kernel re-check accepted, axioms match
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
…
test_every_scenario (tests.test_pq_registry_gate.EndToEnd.test_every_scenario) ... ok
test_without_the_freeze_the_ed25519_forger_wins (…) ... ok
test_results_are_for_these_files (tests.test_pq_registry_gate.Saved.test_results_are_for_these_files) ... ok
test_cutover_is_in_the_bytes (…) ... ok
test_layout_is_the_registrys (…) ... ok
test_the_rule_is_svm_000001_verbatim (…) ... ok
test_bytes_match_source_and_hand_written_rule (…) ... ok
test_changed_rules_are_caught (…) ... ok
test_cutting_the_record_to_size_does_not_help (…) ... ok
test_the_gate_refuses_a_registry_record (…) ... ok
test_a_registry_commitment_is_not_a_key (…) ... ok
test_length_tag_and_cutover_differ (…) ... ok

Ran 12 tests in 2.684s
OK
```

**Match with the saved receipt:** yes. `./crust verify examples/pq-registry-gate/program.receipt.json` (the saved `program.receipt.json`, checker `lean 4.36.0`, verdict `proved`, summary `proved 8, failed 0, total 8`) printed `receipt verified: every obligation proved …` twice (once for the fresh receipt from `prove --out <tmp>`, once for the saved one). `test_results_are_for_these_files` also passed, so the saved `results/*.json` and the source agree. `crust_pq_verifier.so: OK` is the `sha256sum -c` against `verifier/program.so.sha256`.

**Differences:** none observed. The only recorded checker version, Lean 4.36.0, is the same; the saved receipt does not record machine or CPU.

### Deliberate break (EV-0031)

Change in `examples/pq-registry-gate/program.crust`, line 22, in `authorize`: the cutover boundary rule `slot >= cutover` was changed to `slot > cutover` (one character: `>=` → `>`), i.e. PQ-only authorization is no longer allowed at the exact cutover slot.

```
- registered && pqValid && (slot >= cutover || edValid)
+ registered && pqValid && (slot > cutover || edValid)
```

Re-running `bash examples/pq-registry-gate/check.sh`:

**Exit code:** 3 (instead of 0)

```
crust_pq_verifier.so: OK
/root/crust_pq/examples/pq-registry-gate/program.crust: ok
classical_alone_denied: proved via lean-local
unregistered_denied: proved via lean-local
accepted_iff: failed — local kernel refused every attempt; provided proof: CrustAuditSubject.lean:85:412: error: omega could not prove the goal:
hybrid_before_cutover: proved via lean-local
pq_only_after_cutover: failed — local kernel refused every attempt; provided proof: CrustAuditSubject.lean:85:131: error: unsolved goals
expired_denied: proved via lean-local
key_set_after_cutover_denied: proved via lean-local
bindings_required: proved via lean-local
receipt -> /tmp/tmp.gaqyme10Dr/receipt.json
NOT VERIFIED: 6/8 proved, 2 failed, 0 not attempted (model-level)
```

The break is caught by two obligations (`accepted_iff` and `pq_only_after_cutover`). The file was restored from a copy taken before the edit (`cmp` against the commit's tarball: identical), the source of all three edits was confirmed byte-identical to the tarball afterwards, and `check.sh` re-run on the restored tree gave exit 0 with `VERIFIED: 8/8 obligations proved (model-level)` and `Ran 12 tests … OK` again. The break is not committed.

---

## EV-0032 — `conformance/pq` (signature conformance against NIST ACVP vectors)

**Command** (from the checkout, in the venv; the Rust harness is built by the same command into `conformance/pq/rust/target`):

```
python3 -m conformance.pq run --out ../rerun-pq
```

**Exit code:** 0

**Final output:**

```
ml-dsa: passed  (subset vectors)
  cryptography   passed       passed=93 failed=0 skipped=75
  rust:ml-dsa    passed       passed=93 failed=0 skipped=27
slh-dsa: passed  (subset vectors)
  cryptography   not-run      passed=0 failed=0 skipped=0  -- cryptography (the only PQ provider pinned in requirements-pq.txt) has no SLH-DSA API, and Crust's Python code does not use SLH-DSA
  rust:slh-dsa   passed       passed=144 failed=0 skipped=0
falcon: passed  (subset vectors)
  python:falcon_round3 passed       passed=20 failed=0 skipped=0
  rust:fn-dsa    incompatible passed=0 failed=0 skipped=10 incompatible=30  -- fn-dsa 0.4.0 is Pornin's pre-standard 'best guess' FN-DSA (…)
fn-dsa: pending-standard  (subset vectors)
  rust:fn-dsa    passed       passed=70 failed=0 skipped=0
results written to ../rerun-pq
```

**Match with the saved receipt (`conformance/pq/results/*.json`):** the new documents were compared field by field (JSON tree walk) against the saved ones. **Every count, parameter set, mode breakdown, skip reason, failure list and status is identical.** The only differing fields are recorded environment/tool metadata:

| File | Field | Saved | This run |
| --- | --- | --- | --- |
| `ml-dsa.json` | `environment.machine` | `aarch64` | `x86_64` |
| `ml-dsa.json` | `environment.python` | `3.12.16` | `3.12.3` |
| `ml-dsa.json` | `implementations[1].rustc` (`rust:ml-dsa`) | `rustc 1.100.1 (20ddd0171 2026-11-25)` | `rustc 1.95.0-dev (ae660768a 2026-08-17)` |
| `slh-dsa.json` | `environment.machine` | `aarch64` | `x86_64` |
| `slh-dsa.json` | `environment.python` | `3.12.16` | `3.12.3` |
| `slh-dsa.json` | `implementations[1].rustc` (`rust:slh-dsa`) | `rustc 1.100.1 (20ddd0171 2026-11-25)` | `rustc 1.95.0-dev (ae660768a 2026-08-17)` |
| `falcon.json` | `environment.python` | `3.13.18` | `3.12.3` |
| `falcon.json` | `implementations[1].rustc` (`rust:fn-dsa`) | `rustc 1.100.0 (0ef1bc386 2026-11-09)` | `rustc 1.95.0-dev (ae660768a 2026-08-17)` |
| `fn-dsa.json` | `environment.python` | `3.13.18` | `3.12.3` |

No other field changed. The Rust version difference is the compiler pinned by platform-tools v1.57 (`cargo-build-sbf`'s own toolchain) against whatever newer compiler produced the saved run.

**Extra check from the issue’s command list:**

```
python3 -m unittest -v tests.test_pq_registry_verifier tests.test_pq_gate_registry_link
```

Exit code 0, `Ran 12 tests in 0.068s`, `OK` (all 12: `Formats`, `PolicyMatrix`, `SharedVectors`, `Execution`, `Layout` tests). A second full suite run afterwards (`--out ../rerun-pq`, after all breaks were reverted) printed the identical summary above with exit 0.

### Deliberate break (EV-0032)

Change in `conformance/pq/rust/src/main.rs`, line 195, in `mldsa_verify`: the verdict returned for every ML-DSA verification is inverted (`"1"`/`"0"` swapped), so the Rust implementation reports valid signatures as invalid and invalid ones as valid.

```
- Ok(vec![if ok { "1" } else { "0" }.into()])
+ Ok(vec![if ok { "0" } else { "1" }.into()])
```

Re-running the affected track only:

```
python3 -m conformance.pq run --scheme ml-dsa --out ../rerun-pq-break
```

**Exit code:** 1 (instead of 0)

```
ml-dsa: failed  (subset vectors)
  cryptography   passed       passed=93 failed=0 skipped=75
  rust:ml-dsa    failed       passed=57 failed=36 skipped=27
results written to ../rerun-pq-break
```

The break is caught: the Python implementation is unaffected (93/0) and the tampered Rust harness goes from 93 passed / 0 failed to 57 passed / 36 failed. The source was restored; the following clean full run is the one quoted above.

---

## EV-0033 — `examples/crypto-notes/svm-hybrid-pq-authorization` (svm hybrid authorization note)

**Command** (from the checkout):

```
bash examples/crypto-notes/svm-hybrid-pq-authorization/check.sh full
```

**Exit code:** 3

**Final output** (end of the report; earlier sections list the evidence table):

```
[executable]
  gate-elf (sbpf-build): measured
  gate-matches-source (sbpf-wide-expr-proof): symbolic-checked
  pq-gate-elf (sbpf-build): measured
  pq-gate-matches-source (sbpf-pq-gate-proof): symbolic-checked
  pq-gate-litesvm (sbpf-litesvm-cases): replayed
  pq-gate-correspondence (sbpf-lean-correspondence): symbolic-checked
  hybrid-inline-exceeds-packet (size-budget): computed
  mldsa-key-exceeds-packet (size-budget): computed
  intent-binding-fits (size-budget): computed
  hybrid-pair-fits-v1 (size-budget): computed
  fn-dsa-pair-exceeds-packet (size-budget): computed
  fn-dsa-signature-fits (size-budget): computed
  registry-mainnet (onchain-program): not_run - needs --online (reads a public RPC)
C1 [model_proofs]: supported
C2 [model_proofs]: supported
C3 [model_proofs]: supported
C4 [signature_conformance]: supported
C5 [signature_conformance]: supported
C6 [signature_conformance]: partial
C7 [executable]: supported
C8 [executable]: supported
C9 [model_proofs]: supported
C10 [model_proofs]: supported
C11 [executable]: supported
C12 [executable]: supported
C13 [executable]: incomplete
receipt -> results/receipt.json
verdict: incomplete (full)
```

**Match with the saved receipt (`examples/crypto-notes/svm-hybrid-pq-authorization/results/receipt.json` at commit 8184390):** this is the expected partial match the issue describes (“The EV-0033 script ends with incomplete and exit code 3. That’s expected: claim C13 reads Solana mainnet, and this bounty leaves it out. C6 should say partial, and the other eleven supported.”). A JSON field comparison against the saved receipt shows exactly these differences:

- `C13` evidence `registry-mainnet`: saved `matched` (with `onchain_sha256 b0808be9…`, `elf_bytes 78280`, `slot 484764070`, `upgrade_authority 7Kzv9sd4…`) → this run `not_run`, reason `needs --online (reads a public RPC)`; summary counter `matched: 1` → `not_run: 1`; C13 status `supported` → `incomplete`; overall `verdict` `pass` → `incomplete`.
- `toolchain.python`: `3.13.18` → `3.12.3`.

Reason for the C13 difference: the saved receipt was produced with `--online` (it reads a public RPC); the command in the issue is `check.sh full` without `--online`, and the slot is “Local runs only / Offline synthetic research only”, so the online comparison was deliberately not run. Everything else — the SBF builds (measured), the symbolic matches, LiteSVM replay, the size budgets, C1–C12 statuses including C6 `partial` — is identical. `toolchain.lean` is `4.36.0`, `mldsa_provider` `true`, `z3` `true`, as recorded in both.

### Deliberate break (EV-0033)

Change in `examples/crypto-notes/svm-hybrid-pq-authorization/spec.crust`, line 10, in `accepts`: the `&& edValid` term is dropped, so the policy would accept an Ed25519-present-but-invalid signature.

```
- fixture && scopeMatches && pqValid && edPresent && edValid
+ fixture && scopeMatches && pqValid && edPresent
```

Re-running `bash examples/crypto-notes/svm-hybrid-pq-authorization/check.sh full`:

**Exit code:** 2 (instead of 3)

```
[model_proofs]
  policy-spec (crust-spec): failed - an obligation failed
  policy-lean (lean-file): proved
  pq-shield-lean (lean-file): proved
…
C1 [model_proofs]: failed
C2 [model_proofs]: supported
C3 [model_proofs]: supported
C4 [signature_conformance]: supported
C5 [signature_conformance]: supported
C6 [signature_conformance]: partial
C7 [executable]: supported
C8 [executable]: supported
C9 [model_proofs]: supported
C10 [model_proofs]: supported
C11 [executable]: supported
C12 [executable]: supported
C13 [executable]: incomplete
receipt -> results/receipt.json
verdict: fail (full)
```

The break is caught at the model layer: claim C1 (`acceptance_requires_ed25519`) fails, the verdict flips from `incomplete` to `fail`, and the exit code changes from 3 to 2. `spec.crust` was then restored (line 10 back to `fixture && scopeMatches && pqValid && edPresent && edValid`) and `check.sh full` re-run: exit 3, `verdict: incomplete (full)` with C6 `partial`, C1–C12 supported and C13 `incomplete` — the clean receipt now sitting in `results/receipt.json` is from that restored run. The break is not committed.

---

## Skipped, fixed, and unclear

**Skipped or not run**

- EV-0033 with `--online` (and therefore claim C13 / the `registry-mainnet` evidence): the slot says local/offline only and the issue’s command has no `--online`; C13 stays `incomplete` by design. No wallet, key, transaction, or live program was touched anywhere.
- EV-0032 `fetch` / full vector set: only the vendored subsets shipped in the repository were used (`--full` not passed), exactly as the issue’s command.
- No SBF program was built or run beyond what EV-0031 and EV-0033’s scripts do themselves (SBF build + `sha256sum -c`, Lean proofs, unit tests).

**Setup issues fixed on this machine** (not defects in the repository)

- `python3 -m venv` was missing `ensurepip`; installed `python3-venv`/`python3-pip`, then created `.venv` and installed `requirements-pq.txt` + `z3-solver` + `solders==0.29.0`.
- The pinned archives were fetched separately (GitHub downloads here were slow) and checked against the SHA-256 values in `scripts/pq_registry_gate_tools.py` before unpacking to the same `~/.cache/solana/...` paths the script uses.
- `cargo-build-sbf` needs a working `rustup`: installed `rustup-init` with no default toolchain, then set its default to the linked toolchain `1.95.0-sbpf-solana-v1.57` that `cargo-build-sbf` creates from platform-tools v1.57. Without this the first EV-0031 attempt stopped at `Failed to execute rustup`.
- PATH order mattered: the platform-tools `rust/bin/cargo` must not precede the rustup proxy `cargo`, otherwise `+1.95.0-sbpf-solana-v1.57` fails with “no such command”. After ordering `~/.cargo/bin` first, the script ran clean.

**Unclear / worth noting for the maintainer**

- The saved EV-0032 results were made with `rustc 1.100.1` / Python 3.12.16 (falcon/fn-dsa Python 3.13.18) on `aarch64`, while the pinned platform-tools v1.57 that EV-0031’s script and `cargo-build-sbf` use ships `rustc 1.95.0-dev`. The harness result is unchanged (all counts identical), but the saved JSONs’ `implementations[].rustc` strings are now stale relative to platform-tools v1.57.
- EV-0033’s script rewrites `results/receipt.json` and `SOUNDNESS.md` in the working tree on every run (including the broken run, which briefly left a `fail` receipt there until the restored re-run). Worth a sentence in the README that a break test will overwrite them.
- The saved EV-0033 receipt contains an `--online` result for `registry-mainnet` that a reader cannot reproduce offline; the issue’s note already anticipates this, but the mismatch between `pass` in the saved receipt and `incomplete` for the documented command is the first thing I had to explain to myself.
- `rust:fn-dsa` being `incompatible` on the Falcon round-3 KATs is reported by the tool itself as a format difference in fn-dsa 0.4.0, not a measured failure; the saved receipt shows the same.
- Broken-verdict tests are intentionally not committed; the working tree’s source files match commit 8184390 (all edits were restored from copies taken before each edit).

## Sign-off

- AI assistance used and disclosed above.
- Signed-off-by: qq378678345-ship-it <qq378678345@163.com>
