# PQ signer-state checks

Ordinary fictional task. Offline only. Fixture mode. No live keys or wallets.

## Spec to pin

- Abstract policy: [`PqShield.lean`](../../../PqShield.lean) (`requires_pq`, `requires_scope`, `hybrid_requires_both`, `live_rejected`, `unsupported_rejected`)
- Registry gate example: [`examples/pq-registry-gate/README.md`](../../../examples/pq-registry-gate/README.md)
- Gate checker: [`verify/pq_gate.py`](../../../verify/pq_gate.py)
- Accept only in fixture mode, with matching enrolled and expected scope, a PQ signature, and either ML-DSA-44 alone or hybrid with a valid classical signature

Live mode is rejected by the model. That is a theorem about `PqShield.lean`, not a proof of a deployed verifier.

## What to produce

1. Original `.crust` or Lean statements written from the pinned spec.
2. `#print axioms` output, or `python3 tools/lean_axioms_gate.py PqShield.lean --report-file ...`.
3. If a gate ELF is compiled, a `crust/verify-artifact/v1` receipt and replay vectors for fixture accept and live reject.
4. Optional `crust/cu-report-compare/v1` against a reference ELF.
5. A Clean Room certificate whose model row lists the named theorems and whose executable row stays about the bytes.

## Commands

```sh
python3 tools/lean_axioms_gate.py PqShield.lean --report-file /tmp/pqshield.axioms.json
# After lean prints axioms for the named theorems:
python3 -m verify.evidence_set make /tmp/pq.certificate.json --preset clean-room \
  --subject "PQ signer-state fixture" --elf /tmp/gate.so --abi /tmp/gate.abi.json \
  --lean PqShield.lean --theorems requires_pq,requires_scope,hybrid_requires_both,live_rejected,unsupported_rejected \
  --axioms-text /tmp/pqshield.axioms.txt
python3 -m verify.evidence_set check /tmp/pq.certificate.json
```

The gate example uses a real registry format. Keep fixtures synthetic. Do not point the task at a live cluster.

## `not_modelled` gaps this task must keep open

- compute units: the registry verifier's measured CU is a separate receipt
- syscalls other than the modelled instruction subset, including the clock
- CPI and sysvar accounts
- the Solana runtime loader, fees, and consensus
- source-to-bytecode correspondence: `PqShield.lean` is a model a person wrote

See [`../not-modelled.json`](../not-modelled.json).
