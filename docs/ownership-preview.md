# Experimental lexical ownership checker

This opt-in command checks an isolated resource notation. It is not yet
part of the production Crust function grammar and does not generate code.

```text
{
  own buffer;
  borrow buffer as reader {
    use reader;
  }
  move buffer as final_buffer;
  drop final_buffer;
}
```

Run `./crust ownership example.own`. Loan regions begin and end at
their enclosing borrow blocks; no lifetime names are written by the user.
The checker tracks affine consumption, shared/exclusive lexical loans and
scope cleanup. It emits a deterministic region report, not a proof receipt.

Only straight-line lexical resource operations are admitted. There is no
general lifetime inference across functions, returned references, branching,
loops, reborrowing, generics, heap representation, or native code generation.
A real language integration needs a separately reviewed ownership semantics,
control-flow inference, and a soundness argument before enabling it by default.

## Diagnostics

Every rejection carries a 1-based line and column, printed as `file:line:col: error: ...`.
The position is the name or operation being checked, or the unexpected token for syntax errors.
