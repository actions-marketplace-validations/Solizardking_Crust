# Checked wide arithmetic

Ordinary Crust functions can call `muldiv(a,b,d)` to compute
`floor(a*b/d)` from the full 128-bit product. `ceildiv` rounds up.
The interpreter and standalone Python backend trap on a zero denominator
or a result larger than u64. Lean specification helpers reject these
partial built-ins rather than silently interpreting their traps.

```sh
python -m compiler check native/examples/wide_expr.crust
python -m crustcli compile native/examples/wide_expr.crust --target sbpf-wide-expr --out pro-rata.so
python -m unittest tests.test_native_finance_builtins tests.test_native_dot
```

The experimental native target lowers literals, parameter references,
sequential lets, nested `muldiv` and `ceildiv` calls and the checked operators
`+ - * / %` from the checked AST. Each operator rejects exactly where the
interpreter traps (overflow, underflow, a zero divisor). Operands stay in
registers r2-r9, and parameters are read from the instruction where they
are used. See [the dot-product study](../docs/dot-product-cu.md). Nothing
matches a fixed source hash. It does not yet lower control flow,
tuple results, or the shared two-share path. The ABI reads
arguments from an 80-byte instruction, requires one writable 48-byte
output account owned by the program and writes the returned u64 to the
first 8 bytes. Failure leaves the output account unchanged. The original
finance benchmark is still the fixed-profile lowering; its results
do not describe this target.
