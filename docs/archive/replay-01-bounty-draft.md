# Crust independent reproduction bounty

**Status: DRAFT · UNFUNDED · CLAIMS NOT OPEN**

A Markdown file cannot hold SOL. This bounty uses a dedicated Solana mainnet
treasury or multisig controlled by the sponsor. The public address and funding
transaction below document the reserve; they do not create an escrow or
guarantee an automatic payout. The sponsor signs the eventual payment.

| Field | Value |
| --- | --- |
| Bounty ID | CRUST-REPLAY-01 |
| Proposed reward | 0.69420 SOL (694,200,000 lamports); funding pending |
| Awards | One |
| Payout network | Solana mainnet-beta |
| Treasury (public address) | TBD — do not send funds |
| Finalized funding transaction | TBD |
| Opens / submission deadline (UTC) | TBD |
| Private submission / review contact | TBD |
| Review window | Proposed: 7 business days per complete submission |
| Sponsor | TBD |

Only open claims once the sponsor approves the amount, contact and dates,
verifies the dedicated treasury has the full reward plus fees, and publishes
the funding transaction and exact scope. Do not send SOL to a claimant or
to a treasury address supplied in an unsolicited reply.

## What earns the reward

Independently reproduce the Crust CTC1 token evidence at
[commit 2345bcd](https://github.com/Solizardking/Crust/tree/2345bcda58620082a3b9cd96cdd43a7cbfd4ac36).
Use your own clean, isolated environment and public synthetic fixtures:

1. Rebuild the 3,312-byte lifecycle ELF and replay the 15 local lifecycle
   cases in the [practice lab](https://github.com/Solizardking/Crust/tree/2345bcda58620082a3b9cd96cdd43a7cbfd4ac36/examples/solana-practice).
2. Separately rebuild the 880-byte CTC1 transfer ELF and run
   `native/check_ctc1_certificate.sh` with pinned Lean 4.36.0. Record what
   the theorem establishes and its assumptions about the loader,
   serialization and modeled instructions. The proof is not for the
   lifecycle ELF.
3. Submit exact commands, platform and toolchain versions, artifact and
   receipt hashes, concise outcomes, and a short account of limitations.
   A well-evidenced reproducibility discrepancy can qualify even if the
   expected result fails. Merely copying existing hashes does not qualify.

No live transactions, private keys, production data, penetration testing,
exploit demonstrations or third-party testing are in scope. The Rootbit
[community replay](https://github.com/SrMessiSOL/rootbit/pull/5) is an optional
cross-check, not required and not evidence of a finance proof.

## Claims and review

Once the bounty is open, submit privately through the published contact.
Include this bounty ID, your write-up and sanitized evidence. Do not post
suspected security findings on a PR or social media; follow
[Crust SECURITY.md](https://github.com/Solizardking/Crust/blob/2345bcda58620082a3b9cd96cdd43a7cbfd4ac36/SECURITY.md).

The sponsor timestamps complete submissions, reviews them in that order and
records a reason for acceptance or rejection. The first submission that
satisfies the criteria earns the single award. Acknowledgment or a reservation
does not guarantee payment. Disclose conflicts of interest. Sponsor agrees
separately with the claimant before publishing their name or findings.

## Sponsor funding and payout checklist

- Choose a dedicated sponsor-controlled multisig or treasury account.
- Independently check its public address and mainnet network in the wallet.
  The sponsor funds the approved reward plus fees and records the finalized
  transaction and public address here. Never put secret keys in this file.
- After review, collect the winner's public SOL receiving address privately.
  Confirm it back to them through the same verified contact. Do not require
  a fee, deposit, seed phrase, or wallet connection to claim.
- Prepare one native SOL transfer for the agreed amount to that address.
  Independently verify cluster, amount, recipient and fee before the sponsor
  signs in the wallet. Do not authorize any automatic or arbitrary payout.
- Verify transaction finality and the recipient balance change. Publish the
  payout transaction ID or disclose it privately if publishing would link
  the claimant's identity and address without consent. Close claims.
