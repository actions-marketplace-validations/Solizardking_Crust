# Crust and Monty: fixed arithmetic comparison

A first local run on Linux x86-64, AMD EPYC 9V74, Python 3.12.16,
Monty 1.7.0 (client and runtime both 1.7.0; typing-extensions 4.16.0).
Crust source baseline: 25f02546300d405876c0b48291d16ff486cf4ee1.

Both engines returned the expected outcome on each of 98 fixed inputs
(49 input pairs, credit and debit), in 11 alternating warmed rounds
following one validation pass. See monty-arithmetic-receipt.json for
raw recorded timings. Median corpus times: 0.222 ms for existing Crust
interpreter, 13.350 ms for Monty's session interface. This intentionally
includes the host-to-worker request overhead per Monty input; Crust
is an ordinary in-process interpreter. These timings are not an
isolation-equivalent benchmark or evidence that Crust replaces Monty.
The setup fields measure different setup scopes and cannot support a
cold-start superiority claim.

The test uses only fixed arithmetic expressions and synthetic integers;
it does not accept user source, connect external functions, access
wallets or make network requests. This is executable testing, not
a formal proof. Results from one host and one workload are not general
performance claims.

## Reproduction

From the repository root, in an isolated Python virtual environment,
install the official PyPI releases pinned above, then run:

```sh
python sdk/crust-native/monty-arithmetic-comparison.py
```

Timings vary; exact expected outcomes should not. No timing threshold
is used as a correctness gate. Monty: https://github.com/pydantic/monty
