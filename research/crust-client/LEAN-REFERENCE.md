# Lean → Crust client research transfer

Reference: [lean-solana-client at 01de75c4e38da754983e1436c971552eda28b238](https://github.com/Solizardking/lean-solana-client/tree/01de75c4e38da754983e1436c971552eda28b238).
The historical Lean project stays intact. Its measurements and proof receipts do
not transfer to the Crust implementation.

| Lean research lane | Crust adaptation |
|---|---|
| P0/P0.5 native host compiler and IPC | Separate host-target feasibility study; benchmark bounded synthetic numerical routines, not network messaging. Crust P0 currently emits sBPF; there is no standalone x86 client ELF. |
| P1 standard cryptography | Reuse published test-vector strategy; use independently reviewed libraries and keep any future implementation evidence separate. |
| P2 local transport | Future isolated compatibility research, not implemented. |
| P3 gossip/shred fixture work | Future read-only, pinned offline fixture interpretation; no live peer interaction. |
| P4 replay | Adapt the evidence comparison pattern first: two separately produced transcripts, explicit SHA-256 pins, matching ordered state outcomes and negative tests. |
| P5 voting | Out of scope. No authority, signing, consensus or production readiness. |

## Implemented adaptation: synthetic transcript comparison

The Lean client's [replay parity document](https://github.com/Solizardking/lean-solana-client/blob/01de75c4e38da754983e1436c971552eda28b238/docs/REPLAY-PARITY.md)
compares pinned transcripts, not live execution. Crust now uses that method on the
local piggy-bank fixture: candidate from Crust/LiteSVM, reference from an integer
model, both separately generated. These are account-state values, not Solana bank
hashes. They establish neither ledger parity nor independent third-party review.

From the repository root, run the two producers:

```sh
crust python research/crust-client/transcripts.py candidate > /tmp/crust-candidate.json
crust python research/crust-client/transcripts.py reference > /tmp/crust-reference.json
crust python research/crust-client/transcripts.py compare /tmp/crust-candidate.json /tmp/crust-reference.json \
  --candidate-sha256 d81ac2aa6b23fa81c2394298ec7cef5944534a24ec221cf602afad801cd8adc3 \
  --reference-sha256 993bbf0f298a37f15f3d3ec53c0fdc059ec648053b61154ac62f7ffddff818b4
crust python research/crust-client/test_transcripts.py
```

The exact checked-in transcripts have these SHA-256 pins. Four tests cover the
matching case, an incorrect digest, a divergent state with a fresh digest and
missing transitions. The comparator verifies the declared data, not producer
authenticity. Checkout/toolchain provenance and independently observed execution
remain separate obligations. The client has no network or signing functions.
