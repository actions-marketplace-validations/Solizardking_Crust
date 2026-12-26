# SPL Token escrow and transfers

Ordinary fictional task. Offline only. No live mints, wallets, or deployed programs.

## Spec to pin

- Escrow rules: [`examples/programs/token_escrow.crust`](../../../examples/programs/token_escrow.crust)
- Checked transfer arithmetic: [`stdlib/token.crust`](../../../stdlib/token.crust)
- Buyer opens a vault, then releases to the seller or the seller refunds the buyer
- Amounts are `u64`. A transfer is allowed only when the debit and credit stay in range

## What to produce

1. Original `.crust` source written from the pinned spec, not from a reference implementation.
2. Compile the token lowering and a reference ELF (Pinocchio, Anchor, or Rust) for the same ordinary fixture.
3. `crust/replay-vectors/v1` cases for open, release, and refund, including a zero-amount reject.
4. `crust/verify-artifact/v1` receipt for the compiled ELF.
5. `crust/cu-report-compare/v1` receipt pairing the Crust ELF with the reference ELF.
6. A Clean Room certificate checked with `python3 -m verify.evidence_set check`.

## Commands

```sh
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
python3 -m crustcli verify-artifact /tmp/token.so --abi counter --json --out /tmp/token.receipt.json
python3 -m crustcli cu-report /tmp/token.so --compare /tmp/reference.so --json > /tmp/token.cu-compare.json
```

`--abi counter` is a smoke layout for a first receipt. A token or escrow claim needs a declared ABI that matches the program, plus replay vectors for that layout.

## `not_modelled` gaps this task must keep open

From `verify/artifact.py` `SCOPE["not_modelled"]`:

- compute units: pair a `crust/cu-report-compare/v1` receipt; do not treat it as a proof
- CPI and sysvar accounts: SPL Token `send` is outside the artifact model
- duplicate-account aliases
- account realloc above the declared data length
- the Solana runtime loader, fees, and consensus
- source-to-bytecode correspondence

See [`../not-modelled.json`](../not-modelled.json).
