# Crust Clean Room

Independent spec-driven reimplementation and reproducible evidence lab, inspired by @toly's clean-room work in the Solana Lean ecosystem. No official affiliation or endorsement.

Project: https://github.com/Solizardking/clawd-clean-room. The rebrand and onboarding landed in [clawd-clean-room#1](https://github.com/Solizardking/clawd-clean-room/pull/1), merged at commit `79debaaaef8d2e4feb952385dcc9650aa77c294b` (tree `cee88676c765b79a7c9dacb893792bbdfd6802cf`). That pin is also recorded in [`research-snapshot-pins.json`](../../research-snapshot-pins.json). Original Run 001 Lean certificate remains intact (354/354 reported sample matches; four concrete known-answer theorems, not full functional equivalence or deployment proof).

Developers: follow the [contributor guide](https://github.com/Solizardking/clawd-clean-room/blob/79debaaaef8d2e4feb952385dcc9650aa77c294b/CONTRIBUTING.md) at that pin, submit original native `.crust` implementations for ordinary fictional tasks, pin the spec, compare independent reference outputs, publish reproducible artifact hashes and scope-labeled receipts. Respect rights and DCO/AI disclosure. Independent re-check before claims. Join the existing fellowship and bounty board; no new funded slot created here. No live targets, exploit research, signing, funds or deployment. A receipt does not prove security or authorship in itself.

The historical frontend remains https://cleanroom.clawdcompute.us; any new Crust-hosted page needs separate deployment approval.

## One-command certificate check

A Clean Room run is re-checked from machine receipts, not from Markdown. Export a `crust/clean-room-certificate/draft-1` file from a `crust/verify-artifact/v1` receipt and Lean `#print axioms` or axiom-gate output, then check it:

Keep the ELF, receipts, and Lean outputs under the repository root, or pass `--root` to the directory that holds them.

```sh
python3 -m crustcli compile native/examples/counter.crust --target sbpf-counter --out counter.so
python3 -m crustcli verify-artifact counter.so --abi counter --json --out counter.receipt.json
python3 -m verify.evidence_set make research/clean-room/certificate.json --preset clean-room \
  --subject "counter smoke" --elf counter.so --abi counter \
  --receipt counter.receipt.json --lean PqShield.lean \
  --theorems requires_pq,requires_scope --axioms-text pqshield.axioms.txt
python3 -m verify.evidence_set check research/clean-room/certificate.json
```

`check` trusts nothing in the file. It re-hashes the pinned inputs, rebuilds the evidence-set rows from the artifact receipt and the Lean axiom output, and lists what differs. Model rows and executable rows stay apart. There is no overall verdict.

When a run includes both a `.crust` sBPF ELF and a reference ELF (Pinocchio, Anchor, or Rust), also emit and pin a `crust/cu-report-compare/v1` receipt next to `crust/replay-vectors/v1`:

Name the ELF `program.so`, not `token.so`: a file named `token.so` in the working directory shadows the Python standard-library `token` module and breaks these commands.

```sh
python3 -m crustcli compile native/examples/counter.crust --target sbpf-counter --out program.so
python3 -m crustcli compile native/examples/hello.crust --target sbpf-hello --out reference.so
python3 -m crustcli cu-report program.so --compare reference.so --json > program.cu-compare.json
python3 -m verify.evidence_set make research/clean-room/certificate.json --preset clean-room \
  --subject "token pair" --elf program.so --abi counter \
  --vectors research/clean-room/replay-vectors.example.json \
  --reference-elf reference.so --cu-compare program.cu-compare.json
python3 -m verify.evidence_set check research/clean-room/certificate.json
```

The static CU compare is not a LiteSVM measurement and is not a proof. Replay vectors check the listed cases only.

## Middleware starter tasks

These are ordinary offline tasks against Crust SVM middleware surfaces. They are not funded slots.

| Task | Surface | Spec |
| --- | --- | --- |
| SPL Token escrow and transfers | `examples/programs/token_escrow.crust`, `stdlib/token.crust` | [tasks/spl-token-escrow.md](tasks/spl-token-escrow.md) |
| x402 payment receipt gating | `chains/demos/x402_release.crust`, `verify/x402_release.py` | [tasks/x402-receipt-gating.md](tasks/x402-receipt-gating.md) |
| PQ signer-state checks | `PqShield.lean`, `examples/pq-registry-gate/` | [tasks/pq-signer-state.md](tasks/pq-signer-state.md) |

## `not_modelled` backlog

`verify/artifact.py` records the proof-scope boundary in `SCOPE["not_modelled"]`. Those gaps are tracked in [`not-modelled.json`](not-modelled.json) so a passing artifact receipt cannot be read as covering them:

- compute units
- syscalls other than the modelled instruction subset
- CPI and sysvar accounts
- duplicate-account aliases
- account realloc above the declared data length
- the Solana runtime loader, fees, and consensus
- source-to-bytecode correspondence

A Clean Room certificate copies that list and `check` refuses a certificate whose list has drifted from `verify/artifact.py`.
