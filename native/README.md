# Crust native checked-debit canary

This is a deliberately narrow sBPF v3 compiler target. The Crust parser and
type checker admit one specific guarded unsigned-subtraction predicate.
The lowering takes operand positions from the typed function, so reordering
its parameters changes the ELF. Other function bodies are rejected. The
Solana no-account ABI and ELF layout are adapted from the Rattle316
checked-debit baseline, not from a Rattle or Lean compiler. The original
argument order produces the same 232 bytes as that baseline.

Run from the repository root in the UTM guest, or another local Linux host:

```sh
dir=$(mktemp -d)
python3 -m crustcli compile native/examples/checked_debit.crust --target sbpf-canary --out "$dir/checked-debit.so"
lean native/CheckedDebit.lean
python3 -m unittest tests.test_native_canary -v
```

For the independent replay, use a Python installation with a compatible
wheel for the pinned Solders dependency. The compiler and Lean model do
not need Solders. Install in a local virtual environment:

```sh
python3 -m venv "$dir/replay-venv"
"$dir/replay-venv/bin/python" -m pip install --only-binary=:all: -r native/requirements-replay.txt
"$dir/replay-venv/bin/python" -m native.replay "$dir/checked-debit.so"
```

If no wheel resolves on the guest's Python 3.14, use an available supported
Python environment rather than changing the pin. The runtime in this test
is in-process LiteSVM; its fixture payer is created locally, has no real
funds, and no transaction is sent to an RPC endpoint.

The Lean theorems prove the model's guarded arithmetic for natural numbers,
including all u64 inputs, under the axioms printed by Lean. The independent
runtime checks finite vectors against the exact emitted bytes. Neither is
a proof of correspondence between the machine code and the model. There
are no account mutations, tokens, custody, signing with user keys, or
network deployment. Do not use this experimental binary in production.
