# Lexical resource invariant model

Lean 4.36.0 checks six abstract state lemmas: initial validity, shared and
exclusive loan creation, loan termination, and resource consumption preserve
an invariant of no simultaneous writer/readers and no loan on a consumed owner.
Each lemma declares its premises. This is a single abstract resource model,
not a soundness theorem for the parser, checker, native backend, or all Crust.
The link between these transitions and the implementation is not yet proved.
Run `lean -DwarningAsError=true research/ownership-model/Lexical.lean`.
All six declarations depend only on Lean's standard `propext` axiom.

## Executable abstract transition correspondence
`Correspondence.lean` defines a computable transition function and a separate
declarative transition relation for one resource. The kernel-checked
`accepted_step` theorem establishes that a successful transition of the
computable model belongs to the relation. This moves toward implementation
correspondence, but the Python checker/parser has not been formally linked
to this transition function. It is not a claim of full compiler soundness.
Run `lean -DwarningAsError=true research/ownership-model/Correspondence.lean`.
The theorem uses only the three standard Lean axioms.

## Python checker integration
The lexical checker now delegates single-owner state changes to
`crustcli/ownership_model.py`: loan creation, loan termination, explicit
consumption and implicit scope cleanup. The Python function mirrors
`next` in Lean. `check_correspondence.py --lean /path/to/lean` compares
the two implementations across 95 bounded single-resource transitions.
The checker end-to-end regression tests also pass. This is executable
differential correspondence, not a proof of the Python interpreter or
parser, nor an unbounded proof that Python equals Lean.

## Unbounded single-resource trace refinement

The executable Lean model now has bidirectional correspondence with the
declarative transition relation and preserves the invariant on **every finite
trace**, by induction on the operation list, starting from any valid state.
There is no bounded enumeration premise in these theorems. The seven checked
correspondence declarations are accepted_step, step_complete, step_preserves,
run_refines, trace_preserves, run_preserves, trace_complete, all depending only
on the standard Lean axioms. This does not lift the bounded Python comparison
to a proof of the Python parser/interpreter, lexical name environments,
multi-resource moves, general lifetime inference, or generated native code.

## Multi-resource environment and abstract lowering
Six additional environment lemmas establish preservation for any finite
sequence of indexed-resource operations on an initially valid environment,
noninterference for different keys, and stack-based lexical lookup/restoration.
One additional lowering theorem proves scalar value preservation for an
abstract literal, conditional, owned-read, and moved-read fragment.
These are **abstract models**: they do not cover all actual Python name/loan
bindings, alias identity, reallocations, full resource transfer, Rust execution
semantics, or generated machine bytes. Full implementation refinement and
native lowering proof remain open. The source and target value semantics of
the lowering theorem are deliberately minimal, and should not be overstated.
