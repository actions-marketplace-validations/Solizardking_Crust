# swap_quote: wrapping uint64 quote and the widened fix

This fixture is the Crust-C MVP demo. `swap_quote` computes a
constant-product output after a 0.3% input fee, rounded down:

```c
net_in = amount_in - amount_in * 3 / 1000;  // pragma: allowlist secret
return (net_in * reserve_out) / (reserve_in + net_in);
```

`swap_quote_buggy.c` does that multiply and add in `uint64_t`.
`swap_quote_fixed.c` widens both to `unsigned __int128` and casts the
quotient back to `uint64_t`.

## Witness

The separating input is

```
amount_in = 10000000000  <!-- pragma: allowlist secret -->
reserve_in = 1000000000  <!-- pragma: allowlist secret -->
reserve_out = 10000000000  <!-- pragma: allowlist secret -->
```

On that input the fee product fits in `uint64_t`, but
`net_in * reserve_out` does not. The mathematical quote is
`9088422971`. The wrapping `uint64_t` kernel returns `680608899`.

`gcc -fsanitize=undefined` exits 0 on the buggy kernel for this
witness. Unsigned wraparound is defined in C, so UBSan does not report
it. The bug is a wrong quote, not a sanitizer trap.

The nearby input `(1000000000, 10000000000, 10000000000)` does not  <!-- pragma: allowlist secret -->
wrap: both kernels and the mathematical spec return `906610893`.

## Commands

From the repository root, with Lean 4.36.0 and gcc on the machine:

```bash
python3 -m crustcli check-c fixtures/crust-c/swap_quote/swap_quote_buggy.c \
  --spec fixtures/crust-c/swap_quote/spec.json
python3 -m crustcli prove-c fixtures/crust-c/swap_quote/swap_quote_buggy.c \
  --spec fixtures/crust-c/swap_quote/spec.json \
  --out /tmp/swap_quote_buggy.receipt.json \
  --obligations-out /tmp/swap_quote_buggy.obligations.json
python3 -m crustcli prove-c fixtures/crust-c/swap_quote/swap_quote_fixed.c \
  --spec fixtures/crust-c/swap_quote/spec.json \
  --out /tmp/swap_quote_fixed.receipt.json \
  --obligations-out /tmp/swap_quote_fixed.obligations.json
python3 -m crustcli verify-c /tmp/swap_quote_fixed.receipt.json
lean -DwarningAsError=true native/CIntModel.lean
```

`prove-c` on the buggy file exits 3: the spec claim is refuted, and
Lean proves the counterexample with no `sorry`. `prove-c` on the fixed
file exits 0 when Lean proves division definedness, equality with the
mathematical spec on the stated domain, and equality with the buggy
kernel on the non-wrapping safe region. `verify-c` re-checks the fixed
receipt offline.

The obligations manifest is `crust/c-obligations/v1`. Each obligation
carries the Lean context, the theorem statement, and the statement,
source, and IR hashes.

## Scope

Proofs are about Crust's C11 fixed-width subset model in
`native/CIntModel.lean`, not about GCC's compiled machine code. The
gcc run is a concrete replay of the listed witness. It is not a proof
that every input behaves the same way as the model.

The domain requires each argument to be a `uint64_t` value, the fee
product `amount_in * 3` to fit in 64 bits, and
`reserve_in + net_in` to be nonzero. The safe region additionally
requires the product and the sum to fit in 64 bits.

The subset rejects constructs it does not model, including heap
allocation, function pointers, varargs, floating point, recursion, and
macros. A successful proof is not a deployment, an audit of a live
pool, or a statement about sBPF.
