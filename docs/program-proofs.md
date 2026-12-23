# Proofs of the deployed programs

The six Crust programs on Solana devnet
are each proved against a written specification. The proof reads the compiled
sBPF instructions, not the Crust source, so a compiler bug would show up here.

```sh
python -m pip install z3-solver==5.5.0.0
python -m verify.programs            # all six, about a minute
python -m verify.programs draft-amm
```

| Program | What is proved, for every possible input |
| --- | --- |
| `hello` | Logs exactly `Hello, world!`, succeeds and changes nothing |
| `counter` | Adds one. Rejects a wrong account, and the value that would overflow |
| `checked-debit` | Succeeds exactly when `after = before - amount` with no underflow |
| `finance` | Operations 9 to 14 give the same result as the integer reference. Every other operation is rejected |
| `token` | Moves the amount and advances the nonce, or rejects. Nothing is created or lost |
| `draft-amm` | Pool creation and both swap directions follow the exact formula. The 0.3% fee and the quote round down, and reserves never wrap |

The specifications are short Python functions in
[`verify/programs.py`](../verify/programs.py). They also fix which accounts are
accepted, which error code each rejection returns, and that no other account
data changes. The [receipt](../verify/receipts/program-proofs.json) ties each proof
to the SHA-256 of the program on devnet.

## How it works

[`verify/exact.py`](../verify/exact.py) runs a program on unknown inputs and
follows every branch that could be taken. Values are exact integers, so 64-bit
wrapping is explicit and 128-bit products do not overwhelm the solver. Z3 is used
only to show that a wrong outcome is impossible. A timeout or anything outside the
model means "not proved".

The AMM divides a 128-bit product by a 64-bit number using long division. That
code is proved separately, for all operands, and the swap proof uses the result.

## How the prover is tested

[`tests/test_program_proofs.py`](../tests/test_program_proofs.py) checks that:

- programs with one changed instruction lose their proof, including a change in a
  division step that random tests would rarely reach
- the explored branches cover concrete inputs, so no case was silently dropped
- the model, the specifications and a real Solana VM agree on sampled inputs

## What this does not show

- Compute limits, the program loader and the Solana runtime are not modelled.
  Solana discarding changes after an error is assumed.
- The checker and Z3 must be trusted. This is not a Lean proof. The 880-byte
  token program also has a separate [Lean certificate](crust-token-native.md).
- A proof says the program does what the specification says, not that this is what
  you want. For example, `draft-amm` is a benchmark program with no signer check:
  anyone can swap against a pool or set up an empty one.
- The devnet programs can still be upgraded by their deployer. Compare the bytes
  before relying on a proof.

This is an automated check, not a security audit.

## One difference found

When a swap's input reserve plus the amount after the fee exceeds 64 bits, the
program returns error 6002. The Python reference can return 6000 (slippage)
instead. Both reject the swap. The specification records what the program does.
