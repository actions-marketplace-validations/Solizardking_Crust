# Corrections to the December 22, 2026 baseline

The baseline files stay as they were published. Corrections go here, with their date.

## 2026-12-22

**svm-000001 is pinned at an outdated version.** The manifest pins its README at crypto-notes
`ab05d6365`, before [crypto-notes #6](https://github.com/Solizardking/crypto-notes/pull/6) corrected it.
Use [the version at `ac7967401`](https://github.com/Solizardking/crypto-notes/blob/ac79674015c97e0bd99c8f47e5ab2f3f5c5dc190/notes/svm-000001-solana-pq-authorization/README.md),
git blob `40ec0c4ca7c6463b1ef7457c45fcc4d9b29862f4`. Two things differ:

- The old version says that one FN-DSA signature checked by another program does not fit a 1,232-byte
  transaction. It does, if the key is already in an account. The svm-000003 vault, in this same
  baseline, does it in 992 bytes.
- The old version does not say that Falcon round-3 and `fn-dsa` 0.4.0 are incompatible formats with
  keys of the same length.

The four proofs of svm-000001 are the same in both versions.

**One pinned file cannot be opened by the public.** `receipts/mainnet/index.json` is in
`solana-os-pq`, which is a private repository today. Until that changes, compare the program itself:
`./crust lab verify --online` reads the mainnet registry `4Qsunqiug2kSojoMWPPtnfShe7U3M3KiWmnBWPBrDkig`
from a public RPC and checks it against SHA-256
`b0808be9a05a93c75ba270f90b47245cacabec06a1d10edfdf101de00fe7855d`. That shows which bytes are deployed.
It does not show which source they came from.

## Replay

The [Research Lab report](../../lab/REPORT.md) replays the Lean proofs behind this baseline with the
hardened checker and checks the pinned files. The project ran it itself, so it is not an independent review.
