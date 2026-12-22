# Crust vs Pinocchio: matched classical CTC1 transfer

One narrow workload, not a comparison of entire frameworks. Both binaries
consume the same canonical 96-byte CTC1 records and 24-byte transfer
instructions. They enforce the same two-account, classical-only,
self-authorized signer, owner, writability, mint, epoch, nonce and checked
arithmetic policy. Synthetic account keys are deterministically derived
only for local replay. Every case checks both exact post-state Account
objects and the expected accept or Custom(1) rejection. Success and rejection
fees are not measured; CU is the program's LiteSVM execution cost.

## Observed on Linux x86-64

Solders 0.29.0 / LiteSVM; sBPF v3; 147 cases for every artifact (65 accepts,
82 rejects, including 128 seeded arithmetic cases). CU triplets are
minimum / median / maximum; nearest-rank p95 was the maximum in each column.

| Build | Stripped ELF | Accept CU | Reject CU |
|---|---:|---:|---:|
| Crust fixed lowering | 880 B | 95 / 95 / 95 | 4 / 90 / 90 |
| Pinocchio 0.10.2, opt-level=3 | 1,688 B | 127 / 127 / 127 | 4 / 120 / 120 |
| Pinocchio 0.10.2, opt-level=z | 2,056 B | 259 / 259 / 259 | 5 / 228 / 228 |

Compared with the faster and smaller of the two Pinocchio builds, Crust is
47.9% smaller by whole-file bytes and uses 25.2% fewer CU on successful
transfers. Not all individual rejection paths have identical early-exit
cost. Crust emits a bespoke minimal ELF; Rust is a fully linked, stripped
ELF. Exact VM instruction counts or sizes cannot be inferred from ELF
size. No cross-platform robustness, SPL compatibility, full runtime proof,
native PQ performance, CPI, or real fee saving follows from this result.

## Reproduce

Pinocchio 0.10.2 plus the checked-in Cargo.lock, fat LTO, one codegen unit,
panic=abort, and Anza platform-tools v1.54 (rustc 1.89.0-dev), target
sbpfv3-solana-solana, with the pinned ld.lld and llvm-objcopy --strip-all.
Linux x86-64 archive SHA-256:
fcc41631c7f77561bf5412218bf297501dccf0305ea280f338f0ace2aab9f31e.
[Official release](https://github.com/anza-xyz/platform-tools/releases/tag/v1.54).
With Python and requirements from native/requirements-replay.txt installed:

    SBF_PLATFORM_TOOLS=/path/to/extracted/platform-tools bash benchmarks/ctc1-pinocchio/reproduce.sh

Run under identical runtime features and keep all per-case receipts. The
source contains no wallet keys or RPC. This is an offline test, not a
program offered for deployment. Publish the source and measurement context
together with the result, and invite independent comparison with other
reviewed compiler settings or implementations.

## Evidence lock (workload-v1)

`workload-v1.json` and `environment-v1.json` pin the inputs, the three exact
ELF digests, the per-case outcome digests, and one CU-free verdict digest
that all three builds must share. On Linux x86-64 with platform-tools v1.54
(archive SHA-256 verified), two clean rebuilds produced byte-identical ELFs
for all three builds, and every summary above matched.

    SBF_PLATFORM_TOOLS=/path/to/platform-tools bash benchmarks/ctc1-pinocchio/ci-replay.sh

`check_lock.py` writes a `report-v1` JSON (see `report-v1.schema.json`) and
exits nonzero on any drift. `tests/test_ctc1_lock.py` runs in ordinary CI without
platform-tools: it fails if a pinned source changes (cut `workload-v2`; do not
edit v1) or if the Crust image or its 147-case replay drifts. Evidence level
for this comparison remains E1. The Crust image separately has a
kernel-checked E3 refinement (`native/check_ctc1_certificate.sh`); the
Pinocchio builds do not.
