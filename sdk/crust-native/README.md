# Crust-native SDK research preview

The SDK direction is Crust source first, with no new Cargo workspace and no separate Lean package. This directory contains a standalone arithmetic module and synthetic expected values, not an agent runtime or a package-manager implementation.

## Current toolchain (pinned)

Source documentation and compiler: commit [7bda105a780a136bf654250561c901d65d7c360d](https://github.com/Solizardking/Crust/commit/7bda105a780a136bf654250561c901d65d7c360d). Functions use the checked-u64 subset described in [language.md](../../docs/language.md).

From the repo root, the documented commands for this subset are:

```sh
python3 -m compiler check sdk/crust-native/arithmetic.crust
python3 -m compiler compile sdk/crust-native/arithmetic.crust --target ir-json --out /tmp/crust-sdk-arithmetic.ir.json
```

These commands have not been executed for this preview. The 49 synthetic input pairs record mathematical expectations, including overflow and underflow (null means expected refusal). The expected values were generated with arbitrary precision, not obtained from the compiler. No proof or ABI parity claim is made.

## Evidence format and trust boundary

The proposed evidence format records schema version, source digest, checker version and digest, property identifiers, scope, expected and observed fixture counts, and proof status. A digest is an integrity checksum, not proof authenticity or authorization. Self-declared results and allowlists are never trusted. A reviewer must consult a pinned external policy and independently reproduce the claims. Missing, inconsistent, unsupported, or unproved results remain unverified. No bundle grants access or permits an operation.

The Z3 program prover and the Lean-backed C subset checker are different paths. A Lean axiom allowlist applies only to actual Lean proof evidence; Z3 results have a different trust model. The existing C subset checker still uses Lean for its supported proof profiles. Do not report it as a standalone Crust-native prover.

## Planned capabilities, not implemented here

- Native schema types, byte arrays, canonical serialization and hashing.
- A documented, versioned package manifest and evidence format.
- Offline deterministic arithmetic comparisons and human-readable review reports.
- Separate, pinned receipt adapters for Crust program and Crust-C evidence.

The suggested `crust.toml`, `crust-c bundle`, `crust-c verify`, and `crust-c review` interfaces are proposals, not existing commands. There is no automatic action approval, agent dispatch, signing, custody, network communication, deployment, or trading functionality. Existing SDKs and proof artifacts are unchanged.

See [evidence inspection](evidence-review.md) for review-only design caveats and static negative-case expectations.

[Arithmetic fixture reproducibility](reproducibility.md) describes the fixed corpus, host review and evidence limitations.

[Fixed arithmetic interpreter baseline](sandbox-baseline.md) records the first executable replay and fair comparison plan.

[Arbitrary-source sandbox evaluation](sandbox-next.md) generalizes that baseline: any Crust source evaluated under fuel/depth/memory limits with typed I/O and a reproducible per-run receipt (`sandbox/` package, `sandbox-run.py` CLI, `sandbox-benchmark.py`). Research preview -- in-process limits only, not production sandbox security.

## Related verified reference workload

The existing [matched CTC1 benchmark](https://github.com/Solizardking/Crust/blob/d7ed4936e07c36f603251f294e9bcbeb632f173f/benchmarks/ctc1-pinocchio/README.md) reports a classical transfer replay, not an SDK benchmark. Linux x86-64, Solders 0.29.0 / LiteSVM, sBPF v3, 147 synthetic cases per artifact (65 accepted, 82 rejected):

| Build | Stripped ELF | Successful transfer CU |
| --- | ---: | ---: |
| Crust fixed lowering | 880 B | 95 |
| Pinocchio 0.10.2 (opt-level=3) | 1,688 B | 127 |

That is 47.9% smaller ELF and 25.2% fewer compute units for this particular successful-transfer workload. It does not establish SDK execution, full runtime correctness, PQ verification, SPL compatibility or mainnet readiness. The benchmark reports E1 evidence; the Crust ELF has a separate E3 refinement receipt. Neither is evidence for the proposed SDK modules.

## Release and licensing

This is a research preview under the repository's existing license terms, not a standalone package release. See [LICENSE](../../LICENSE) and [LICENSING.md](../../LICENSING.md). The project does not introduce a new MIT grant or change existing exclusions.
