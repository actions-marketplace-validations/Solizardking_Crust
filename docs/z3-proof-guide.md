# Crust proofs with Z3 — a beginner's guide

**Write code. Write the rules. Check the compiled program.**

Z3 is an automated mathematical solver. Think of a rule as a question about every
input allowed by a model, rather than just the few inputs in a test suite.
For example, a fictional inventory system should never count more items than
its capacity. A test might check five accepted examples. A solver can decide
whether the modeled rules and arithmetic permit any contrary outcome.

## How Crust uses Z3

In the supported `crust program` workflow, the developer writes rules alongside
the program. An `always` rule describes an invariant that must hold before
and after successful steps; an `ensure` rule describes an expected result.
Crust checks compiled sBPF against an independently defined source meaning and
checks the written rules. These are separate obligations. A proof covers only
the specified inputs, semantics, execution model and assumptions.

| Result | What to tell the developer |
| --- | --- |
| Proved | The checker established the scoped rule; no contrary modeled outcome exists. |
| Refuted or broken | The checker found a contrary modeled outcome. |
| Unknown or unresolved | The checker could not establish the result. This is not a pass. |
| Not run | A check did not run. This is not a pass. |

A passing example test is not a proof. A receipt records evidence; a matching
hash establishes byte identity, not authorship, authenticity or safety.

## Try the existing workflow offline

Follow the [first-program guide](FIRST-PROGRAM.md) or [write-a-program guide](write-a-program.md).
The latter documents a Z3-only program workflow:

```sh
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

If the build produces a proof receipt, another reviewer can use the same
source and pinned toolchain to rerun the documented receipt check:
```sh
./crust program my_program.crust --receipt build/agent_budget.proof.json
```

The filename is the existing starter's receipt name; use the actual emitted
receipt for a different program. This reruns the checks, not merely the hash
comparison. It does not deploy or use a wallet. If Z3 is unavailable, report
that the proof was not run. Do not treat compilation alone as proof.

The [artifact guide](verify-artifact.md) documents a separate offline route for
supported compiled artifacts with a declared ABI and specification. Its
model coverage is not the same as the whole-program route.

## Does this replace Lean?

For this supported program-verification workflow, developers don't need to
write separate Lean proof scripts or install Lean. Z3 automatically solves
the encoded obligations. Lean is a different tool: its kernel checks proof
terms, and it can express broader mathematical statements. Neither tool
automatically proves that a specification is adequate.

Crust's Z3 result depends on the checker, solver, semantics and assumptions.
Lean remains an optional research and assurance lane; the two rows must stay
distinct in an [evidence set](evidence-set.md).

## What to look for in a proof receipt

- The exact source and executable identity, toolchain, and rule being checked.
- Which results are proved, broken, unknown or not run.
- The assumptions and unsupported semantics.
- Whether a separate reviewer actually reran the check.

These four questions matter more than any headline count of proofs. A
proof receipt is not a full security audit or a claim of mainnet readiness.

## Next steps

Follow [Proof Studio and Proof Passport #875](https://github.com/Solizardking/Crust/issues/875)
for proposed accessible receipt views, independent replay, solver-neutral
evidence and matched solver-performance measurements. These are proposals,
not implemented features.

Further reading: [Microsoft Z3 guide](https://microsoft.github.io/z3guide/programming/Z3%20Python/Introduction/),
[Lean language reference](https://lean-lang.org/doc/reference/latest/),
and [how Crust's program proofs work](program-proofs.md).
