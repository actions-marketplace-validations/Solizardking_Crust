# CV-EVID-01 receipt and arithmetic audit

## Method

The audit used the immutable GitHub PR heads listed in SOURCE-PINS.json. JSON receipts were parsed read-only; sums were recomputed from the checked-in family rows and source-generation definitions. Source commit objects and Git blob IDs were checked locally. No Agave binary, verifier binary, test suite, or validator was executed.

Consequently, **arithmetic consistency is independently checked here; experiment outcomes remain owner/author-reported unless explicitly stated otherwise.**

## CV-15 frozen baseline

Source: #1095 head f5a06ba4368aa49a00d510089b070dbb221f71d5, research/cv15/frozen-baseline.json.

| Fixture group | macOS | Linux ARM64 | Correct reading |
|---|---:|---:|---|
| Consolidated bounded qualification | 51 hash matches; 16,776 represented-account comparisons; 160 signed local transactions | Same | Counts reported per platform. The 51 matches aggregate three bounded initial-reference-snapshot fixture groups. |
| Checkpoint continuation | 6 roundtrips; 34 hash matches; 11,235 account comparisons | Same | Counts reported per platform; clean-process checkpoint continuation, not abrupt crash/power-loss recovery. |
| Atomic checkpoint publication | Pending | 6 roundtrips retained; 34 hashes; 11,235 account comparisons | Only Linux ARM64 is recorded as verified; macOS is pending. |

The five frozen commit pins—CV-14 M4 base 8bc55642890678b0e7038a4e8664a797564813d4, macOS aggregate 390a170a2c16175aea30bd5ada79d994cccc4cda, Linux ARM64 aggregate fb7cbcb56e6ded7d1a40d40e03022f06bff4dd35, checkpoint continuation bca8e4ba3b0d89dcfbede3fc31cff66bdb54ab6f, and atomic publication 7016e2330f9a55cb85ca39fb845c4db209dec144—all resolve as Git commit objects in the fetched source history.

The source's own scope flags remain decisive: initial snapshot supplied; no full runtime execution; no independent full-bank-hash parity; no abrupt crash recovery; no consensus qualification; no voting. The aggregate 51/51 result must not be presented as complete validator bank-hash qualification.

## CV-16 instruction-family arithmetic

Source: #1100 head 27bd773fd7e5c0a59acfe9a7e8160765686114cd, research/cv16/receipt.json and research/cv16/README.md.

| Family | Reference accepted | CV-14 | CV-16 | Remaining |
|---|---:|---:|---:|---:|
| Loads | 4 | 4 | 4 | 0 |
| Stores | 8 | 8 | 8 | 0 |
| 64-bit constant | 1 | 1 | 1 | 0 |
| 32-bit ALU | 25 | 0 | 25 | 0 |
| 64-bit ALU | 25 | 5 | 25 | 0 |
| Byte order | 2 | 0 | 2 | 0 |
| 32-bit branches | 22 | 0 | 22 | 0 |
| 64-bit branches | 22 | 12 | 22 | 0 |
| Jump | 1 | 1 | 1 | 0 |
| Exit | 1 | 1 | 1 | 0 |
| Calls | 2 | 0 | 0 | 2 |
| **Total** | **113** | **32** | **111** | **2** |

Independent sums:

- Reference accepted forms: 4 + 8 + 1 + 25 + 25 + 2 + 22 + 22 + 1 + 1 + 2 = 113.
- CV-14 forms: 4 + 8 + 1 + 0 + 5 + 0 + 0 + 12 + 1 + 1 + 0 = 32.
- CV-16 forms: 4 + 8 + 1 + 25 + 25 + 2 + 22 + 22 + 1 + 1 + 0 = 111.
- 111 / 113 × 100 = 98.230088…%, rounded to **98.23%** of the pinned verifier's SBPF v3 accepted instruction forms only.

This denominator is not a Solana runtime denominator. The two missing call forms are exactly 0x85 (call to syscall/function) and 0x8d (call through a register). The runtime is further constrained by the explicit unsupported list.

## CV-16 verifier receipt arithmetic

The pinned generator in research/cv16/verifier_reference.py enumerates:

- 256 opcodes × 7 register pairs × 7 offsets × 13 immediate values = 163,072 short programs;
- one additional constant-continuation case per register/offset/immediate combination: 7 × 7 × 13 = 637;
- eight jump/constant-boundary variants;
- one truncated 64-bit constant case.

Total: 163,072 + 637 + 8 + 1 = 163,718, matching the receipt.

The receipt's outcomes also reconcile: 16,463 accepted + 147,255 refused = 163,718; reported differences = 0. The compared property is verifier accept/refuse parity. The receipt explicitly does not compare which function/syscall a call resolves to. This is not program execution or runtime coverage.

## CV-16 ordinary receipt arithmetic

The source generator in research/cv16/ordinary_reference.py defines 96 ordinary forms: 50 ALU forms, 44 branch forms and 2 byte-order forms. The left-operand fixture contains 12 values. Re-evaluating the source's rights() selection over the 96 forms gives 1,934 right-operand values; 1,934 × 12 = 23,208 operand pairs, matching the receipt.

The ordinary case generator then produces:

- 96 forms × 12 left values = 1,152 single-instruction cases;
- 200 random mixed programs × 3 runs = 600 cases;
- 1,152 + 600 = 1,752 transactions/cases, matching the receipt;
- ceil(1,752 / 100) = 18 blocks at the source's PER_BLOCK=100; one payer account is included in each block's compared state, giving 1,752 + 18 = 1,770 account comparisons, matching the receipt.

The receipt's own differences=0 is an author-run outcome, not independently established by this arithmetic. The final receipt specifies platform=linux-x86_64, signatures_checked=false, full_runtime_execution=false, voting=false, and evidence=author, not independently reviewed.

## Test-mechanism observations

- verifier_reference.py requires a separately built verifier executable to perform the reference accept/refuse comparison. That executable's build manifest is pinned to solana-sbpf = 0.27.0 and the lockfile contains the same exact package version/checksum.
- ordinary_reference.py --agave PATH requires the Agave diagnostic executable and performs the reference-bank comparison. Its result is not generated by the ordinary unit-test command alone.
- test_instructions.py::test_the_cv14_blocks_still_agree_with_agave invokes m4.report() without an Agave executable and compares the local facts digest with the previously stored Agave receipt digest. This is a regression to a stored reference receipt, not a fresh 340-block Agave run during that test.
- The 14 mutation cases are present in test source. Their execution was not performed in this review.

## Artifact and review availability

The pinned receipts record executable SHA-256 values:

- CV-15 macOS diagnostic: 171e29b4c9efc8e58358efd973c38e01494139ae500471f2fe43e31e3fc6f271.
- CV-15 Linux ARM64 diagnostic: a41fd06d20ea314d6f07ecb22aeef058f7b675edca6ac11d304c2b5bd384b789.
- CV-16 final Agave diagnostic: 25ef3e36670d820b3e027ecccad6827df4ee66b6fcc4f14696732e6058921030.
- CV-16 final SBPF verifier: 946950992faeafc8ef5e5698b36f986e422625de59d98db12abded9fcf63711c.

The corresponding target/release binaries were not found in the tracked tree, so these binary digests cannot be rehashed from the reviewed Git objects. The source Cargo manifests/lockfiles and the JSON receipt are pinned; the executable bytes and raw run logs are not attached in the reviewed PR tree.

At the review snapshot, #1095, #1098 and #1100 were open drafts with no submitted GitHub review state or combined commit status entries returned for their heads. The maintainer comment on [PR #1100](https://github.com/Solizardking/Crust/pull/1100#issuecomment-8175719052) states that receipt arithmetic was reviewed, but the new execution counts remain author-reported, DCO was missing, and hosted checks were unqualified. The upstream stack had zero Signed-off-by trailers in the inspected commits. This CV-EVID-01 report is submitted separately with its own DCO sign-off and AI disclosure.
