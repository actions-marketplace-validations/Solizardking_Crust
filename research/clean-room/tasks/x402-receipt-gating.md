# x402 payment receipt gating

Ordinary fictional task. Offline only. No payment intents, keys, or settlement.

## Spec to pin

- Release rules: [`chains/demos/x402_release.crust`](../../../chains/demos/x402_release.crust)
- Byte checker: [`verify/x402_release.py`](../../../verify/x402_release.py)
- Settlement ABI notes: [`sdk/x402-settlement/README.md`](../../../sdk/x402-settlement/README.md)
- `releaseError` admits a release only when status is pending, the nonce is unused, the caller is signed and is the sender or arbiter, recipient and mint match, the clock is before expiry, the amount is positive, and the fee fits

Create, refund, and `record_payment` are not implemented in that demo and are not proved there.

## What to produce

1. Original `.crust` source for the release predicate, written from the pinned spec.
2. Compile `--target sbpf-x402-release` and keep a reference ELF if one is supplied for the same ABI.
3. Replay vectors for an admitted release, an unused-nonce reject, and an expired reject.
4. `crust/verify-artifact/v1` receipt. Expect `unknown` if the ELF uses CPI or syscalls the artifact model does not cover; record that, do not rewrite it as a proof.
5. Optional `crust/cu-report-compare/v1` when a reference ELF is present.
6. Lean `#print axioms` or axiom-gate output for the named obligations, kept as a model row.

## Commands

```sh
python3 -m crustcli compile chains/demos/x402_release.crust --target sbpf-x402-release --out /tmp/x402.so
python3 -m crustcli verify-artifact /tmp/x402.so --abi /tmp/x402.abi.json --json --out /tmp/x402.receipt.json
python3 tools/lean_axioms_gate.py --report-file /tmp/x402.axioms.json
```

Supply a `crust/abi-profile/v1` layout that matches the compiled program. A built-in `counter` profile is not an x402 ABI.

## `not_modelled` gaps this task must keep open

- compute units
- syscalls other than the modelled instruction subset
- CPI and sysvar accounts: the release path calls SPL Token
- duplicate-account aliases
- the Solana runtime loader, fees, and consensus
- source-to-bytecode correspondence

`verify/x402_release.py` has its own stated assumptions. Those assumptions are not closed by an artifact receipt. See [`../not-modelled.json`](../not-modelled.json).
