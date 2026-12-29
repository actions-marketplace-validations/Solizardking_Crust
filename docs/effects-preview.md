# Typed scalar effects preview

Inspect the effects of ordinary Crust function modules:

```sh
./crust effects stdlib/amounts.crust
./crust effects stdlib/amounts.crust --allow checked-arithmetic
```

The opt-in command parses and type-checks scalar functions, reports possible
checked-arithmetic traps, explicit traps, assertions, and recursive calls, and
propagates effects through the call graph until a fixed point. An empty
`--allow` budget rejects any reported effect; without the option the command
only reports. It is conservative about branches, even unreachable ones.

This is a working static analysis preview, not a complete language-level effect
system. It explicitly refuses fixed-byte arrays until their effects are modeled.
It does not analyze policy, contract, or program source forms, FFI,
allocation, borrowing, network or storage capabilities, or prove termination
or memory safety. Empty effects mean only that the listed syntactic effects
were not found. No runtime or proof receipt semantics are changed.

Next: add explicit effect annotations and check them at the type-checker
boundary; introduce non-copyable resource values, move semantics and lexical
borrow regions in a separate opt-in language subset. Review the type-system
rules and verify their soundness before enabling them by default.
