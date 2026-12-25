# SVMN-0335: Can a claim index keep model, compiled-program, fixture and author-reported evidence from borrowing each other's strength?

Status: author checks passed, independent review pending. [SVMN-B04, issue #335](https://github.com/Solizardking/Crust/issues/335) · [activation comment](https://github.com/Solizardking/Crust/issues/335#issuecomment-8042577286).

## Claim and scope

Yes, structurally, for a pinned index of repository artifacts: a strict stdlib validator can reject missing classes, empty scopes, missing revision pins, swapped citations, mislabelled fixtures and author-reported entries marked as replayed.

The index ([claims.json](claims.json)) classifies eight claims pinned to upstream commit `a0ecf4fda1b37382504ae13fb55ff97ba78a13d7` into four distinct evidence classes so that weaker or un-replayed items cannot borrow assurance from stronger ones.

### Evidence taxonomy

| Evidence class | Required `source.kind` | What it establishes | What it does **not** establish |
| --- | --- | --- | --- |
| `model` | `model-checker-result` | A mathematical or logical model obligation checked by a named checker (`checker` and `checker_result` non-null) | Correspondence to compiled bytecode, fixed-width runtime behavior, VM execution, or independent replay unless rerun |
| `compiled-program` | `compiled-program-receipt` | A receipt binds a named program, `status`, and 64-hex `elf_sha256` against a stated specification | Compute limits, loader behavior, runtime rollback correctness, specification suitability, security audit status, or independent replay unless rerun |
| `fixture` | `fixture-result` | Executable test or oracle output over enumerated synthetic inputs; `replayed_pass` requires an exact `replay_command` | General proof over unenumerated inputs, compiled-program equivalence, or independent third-party review |
| `author-reported` | `author-report` | What an author or prior report recorded about a host build or observation (`replay_status` cannot be `replayed_pass`; `replay_command` must be `null`) | Independent replay, cross-host byte equality, compiler correctness, or missing toolchain details |

### Citation validation vs. independent replay

> **Citation validation is not independent replay.**
>
> - **Citation validation** (`citation_status`): confirms that the committed file bytes at `pinned_revision` match the recorded `sha256` and that the located JSON pointer or line range contains the claim's exact `expected` values.
> - **Independent replay** (`replay_status`): records whether the underlying checker, test suite, or build was actually rerun (`replayed_pass`, `not_run`, or `failed`). Even `replayed_pass` on C05 and C06 here is an **author replay** on this host, not third-party independent review.

Passing `validator.py` establishes citation integrity and class-rule compliance only. It never reruns Z3, Lean, the compiled-program checker, or host C compilers, and it executes no command listed in the index.

## Model and assumptions

- **Authoritative implementation**: [validator.py](validator.py) (Python standard library only, no network, no command execution from JSON).
- **Schema documentation**: [claim-index.schema.json](claim-index.schema.json) documents `crust/svm-claim-index/v1` for external tools. It is **not** executed or loaded by `validator.py`.
- **Strict parsing and closed schemas**: UTF-8 JSON parsed with duplicate-key rejection at every depth (including Unicode-escaped duplicates), non-finite number rejection, closed field sets at every object level, and strict type checks (`bool` is rejected where `int` or `str` is required, including inside `expected` comparisons).
- **Source binding and swap detection**: Every `source.path` must be repo-relative without `.`/`..` segments, symlink loops, or symlink escape outside `--repo-root` (rejected with `invalid_source_path`, exit `1`; an unresolvable `--repo-root` exits `2`). SHA-256 digests are checked against raw file bytes. JSON pointers follow RFC 6901 (`~1` -> `/`, `~0` -> `~`, strict array indices). Line ranges are 1-indexed, split strictly on CRLF/LF/CR (so U+2028 is not treated as a line break), and bounded by file length. Swapping two citations is caught because each claim retains its own `expected` binding.
- **Cross-references**: All 40-hex lowercase `source.pinned_revision` values must equal the top-level `pinned_revision`. A valid index requires `citation_status` to be `supports`; `mismatch` and `unverifiable` are rejected with `citation_not_supports` and must also reference an entry in `unresolved[]` (missing entry additionally reports `unresolved_missing`). Any `replay_status` of `not_run` or `failed` must carry a reason in `limitations` or `unresolved[]`.
- **Local synthetic only**: All files and checks are local and synthetic/benign. No signing, deployment, transactions, wallets, private keys, live targets, or network access are used.

## Reproduction

- **Source commit**: `a0ecf4fda1b37382504ae13fb55ff97ba78a13d7` (`upstream/main`)
- **Toolchain**: `CPython 3.12.3` (standard library only; `z3`, `lean`, and `lake` are not installed on this host)
- **Seed**: none (deterministic)
- **Evidence record**: [EVIDENCE.json](EVIDENCE.json) and deterministic validator output [results.json](results.json)

From `svm-notes/notes/svmn-0335-evidence-taxonomy`:

```sh
python3 -I validator.py
python3 -I test_claim_index.py -v
python3 -I ../svmn-0333-exact-fee-rounding/fixtures.py | cmp - ../svmn-0333-exact-fee-rounding/fixture-results.json
(cd ../svmn-0332-host-provenance && python3 -B -m unittest test_replay)
```

(On CPython 3.12, `python3 -I -m unittest -v test_claim_index` omits the working directory from `sys.path`; use `python3 -I test_claim_index.py -v` for isolated mode or `python3 -B -m unittest -v test_claim_index` for module discovery. The subshell parentheses around `cd ../svmn-0332-host-provenance && python3 -B -m unittest test_replay` preserve the caller's working directory and run the same command recorded in `claims.json` C06 `replay_command`.)

To verify `results.json` byte-for-byte:

```sh
python3 -I validator.py | cmp - results.json
```

From the repository root:

```sh
python3 -m unittest tests.test_svm_notes
```

Exit codes for `validator.py`: `0` valid, `1` validation error (including strict JSON errors), `2` usage/IO error.

## Results

### Claim index summary (`claims.json`)

All eight citations resolve cleanly at `a0ecf4fda1b37382504ae13fb55ff97ba78a13d7` (`valid: true`, `errors: []`, two claims per class).

| ID | Class | Citation | `citation_status` | `replay_status` |
| --- | --- | --- | --- | --- |
| `SVMN-0335-C01` | `model` | `svm-notes/notes/svmn-0333-exact-fee-rounding/proof-results.json#/counterexamples` | `supports` | `not_run` |
| `SVMN-0335-C02` | `model` | `svm-notes/notes/svmn-0002-pq-signature-sizes/results/receipt.json#/claims/0` | `supports` | `not_run` |
| `SVMN-0335-C03` | `compiled-program` | `verify/receipts/program-proofs.json#/programs/1` | `supports` | `not_run` |
| `SVMN-0335-C04` | `compiled-program` | `verify/receipts/program-proofs.json#/programs/2` | `supports` | `not_run` |
| `SVMN-0335-C05` | `fixture` | `svm-notes/notes/svmn-0333-exact-fee-rounding/fixture-results.json#` | `supports` | `replayed_pass` (author replay) |
| `SVMN-0335-C06` | `fixture` | `svm-notes/notes/svmn-0332-host-provenance/EVIDENCE.json#/reproduction` | `supports` | `replayed_pass` (author replay) |
| `SVMN-0335-C07` | `author-reported` | `svm-notes/notes/svmn-0332-host-provenance/receipt.json#/builds/comment` | `supports` | `not_run` |
| `SVMN-0335-C08` | `author-reported` | `svm-notes/notes/svmn-0332-host-provenance/README.md:136-142` | `supports` | `not_run` |

- **C05 fixture replay**: `python3 -I ../svmn-0333-exact-fee-rounding/fixtures.py | cmp - ../svmn-0333-exact-fee-rounding/fixture-results.json` exited `0`, matching `fixture-results.json` byte-for-byte (`6` named fixtures, `50733` generated cases, `11` invalid inputs rejected, `2` conserving errors rejected, `status: "pass"`).
- **C06 reader replay**: `cd ../svmn-0332-host-provenance && python3 -B -m unittest test_replay` passed `9/9` tests on CPython 3.12.3.

### Broken-example rejections (`broken/`)

Each file in `broken/` isolates a single taxonomy or citation failure and exits with status `1`:

| File | Fault injected | Claim ID(s) reported | Error code(s) |
| --- | --- | --- | --- |
| `broken/missing-class.json` | C05 omits `evidence_class` | `SVMN-0335-C05` | `missing_field` |
| `broken/missing-scope.json` | C03 has empty `scope.does_not_establish` | `SVMN-0335-C03` | `invalid_value` |
| `broken/missing-pin.json` | C01 omits `source.pinned_revision` | `SVMN-0335-C01` | `missing_field` |
| `broken/swapped-citations.json` | C03 and C04 locators swapped while retaining each claim's `expected` | `SVMN-0335-C03`, `SVMN-0335-C04` | `expected_mismatch` |
| `broken/mislabelled-fixture.json` | C05 relabelled `compiled-program` with `source.kind` kept as `fixture-result` | `SVMN-0335-C05` | `kind_class_mismatch`, `compiled_program_elf_missing`, `compiled_program_expected_missing` |
| `broken/author-reported-as-replayed.json` | C07 sets `replay_status` to `replayed_pass` with a non-null `replay_command` | `SVMN-0335-C07` | `author_reported_replayed`, `author_reported_replay_command` |

### Limitations, failed checks, and unproved items

No failed checks were observed in the author runs. The following remain un-replayed, unproved, or constrained:

- **C01 (`SVMN-0335-U01`)**: Z3 is not installed on this host, so `proof.py` was not rerun. Also note `proof-results.json` records `"z3": "4.13.4"` while sibling `EVIDENCE.json` records `"z3-solver 4.13.4.0"`.
- **C02 (`SVMN-0335-U02`)**: Lean 4.36.0 / `lake` and the Crust spec prover were not rerun on this host.
- **C03 and C04 (`SVMN-0335-U03`, `SVMN-0335-U04`)**: The `verify/` compiled-program checker was not rerun (Z3 absent). The cited receipt itself excludes compute limits, loader behavior, runtime rollback correctness, specification suitability, and audit claims.
- **C07 (`SVMN-0335-U05`)**: Exact replay of Apple clang 21.0.0 on `arm64-apple-darwin25.4.0` is pending per SVMN-0332 and cannot run on this Linux host. The `/builds/comment` pointer binds only the comment build's source/object sizes and digests; equality with `/builds/first.object.sha256` (`af25c23b...`) is verified from the same `receipt.json` rather than by a single JSON pointer.
- **C08 (`SVMN-0335-U06`)**: The cited Linux/GCC report provides no exact compiler version, target triple, object byte count, or object digest, so those toolchain details are unverifiable from the report.
- **Validator scope**: `validator.py` checks declared `evidence_class`, `source.kind`, structural rules, SHA-256 digests, and `expected` field/substring bindings. It does **not** prove semantic truth of a claim statement.
- **Schema file**: `claim-index.schema.json` is documentation only and is not executed by `validator.py`.
- **Hashes**: SHA-256 digests identify raw file bytes, not correctness, provenance, or independent reproduction.
- **Author replays**: C05 and C06 were replayed by the author on CPython 3.12.3 (SVMN-0332 recorded CPython 3.13.18); author replays do not constitute independent review.

## Independent review

Pending (`reviewer: null` in [EVIDENCE.json](EVIDENCE.json)).

An independent reviewer should:
1. Confirm the checkout is at `a0ecf4fda1b37382504ae13fb55ff97ba78a13d7` (or verify cited files match that commit).
2. Run `python3 -I validator.py | cmp - results.json`, `python3 -I test_claim_index.py -v` (or `python3 -B -m unittest -v test_claim_index`), and `python3 -m unittest tests.test_svm_notes` (from repo root).
3. Run each `broken/*.json` file through `validator.py` and verify exit code `1` and expected `claim_id` values.
4. Rerun the C05 fixture command and C06 unit tests independently.
5. Optionally, on hosts with the required toolchains, replay Z3 (C01, C03, C04), Lean/Crust spec prover (C02), and Apple clang 21.0.0 on arm64 macOS (C07), recording exact versions and results.
6. Verify the SHA-256 artifact digests in [EVIDENCE.json](EVIDENCE.json).

**AI disclosure**: AI tools assisted with the design, implementation, testing, and documentation of this note. All recorded counts, validator outputs, replay results, and SHA-256 digests come from local runs on this host. All data are synthetic and local.
