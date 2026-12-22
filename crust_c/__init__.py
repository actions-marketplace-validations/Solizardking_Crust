"""Crust C11 fixed-width subset analyzer.

The package lowers a documented fragment of C11 to `crust/c-ir/v1`,
evaluates that IR with wrapping unsigned arithmetic and explicit
undefined behavior, and (for the straight-line quote pattern) emits
Lean 4 obligations against `native/CIntModel.lean`.

Proofs are about this model. A GCC replay checks concrete witnesses.
Neither one is a proof about compiled machine code.
"""

SCHEMA_IR = "crust/c-ir/v1"
SCHEMA_SPEC = "crust/c-spec/v1"
SCHEMA_OBLIGATIONS = "crust/c-obligations/v1"
SCHEMA_RECEIPT = "crust/c-verification-receipt/v1"

FIDELITY = "c11-subset-model"
SCOPE = (
    "Proofs concern Crust's C11 fixed-width subset model and, where a "
    "witness is recorded, a concrete gcc replay of that witness. They "
    "are not proofs about compiled machine code."
)

ALLOWED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")
