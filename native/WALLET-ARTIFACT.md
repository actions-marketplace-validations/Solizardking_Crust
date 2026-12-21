# Wallet cap: scoped exact-byte refinement

The 10,184 B finance image's Wallet cap block (sBPF PCs 803–810) is decoded
and checked against Lean 4.36.0. Starting at that block with r3 equal to
the maximum of the floor and raised amounts (a u64) and r4 the basis-point
rate at most 10,000, the modeled result in r0 is exactly
`floor(r3 * r4 / 10000)` using the full product. The proof accounts for
the word-sized multiplication and addition and shows their intermediates
fit. It is not a proof of program dispatch, guard reachability, the
account ABI, rejection, output writes, loader behavior, or the other
finance operations.

```sh
out=$(mktemp -d)
python3 -m crustcli compile native/examples/finance_amm.crust --target sbpf-finance-full --out "$out/finance.so"
bash native/check_wallet_artifact.sh "$out/finance.so"
```

The wrapper hash-pins the whole ELF. Lean reads the exact 64-byte slice,
checks the expected instruction decode, and checks the arithmetic
refinement theorem. The stated opcode semantics and the pre-state remain
assumptions, not claims about a running validator. Axiom reports are
checked; no admitted proof or native decision oracle is accepted.
