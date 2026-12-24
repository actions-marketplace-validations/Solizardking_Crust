# Independent-review checklist (draft)

Milestone 5. For a reviewer with no author-side access. Record reviewer identity (with consent), date, exact revision, artifact digests, and one decision per item: **reproduced**, **not reproduced**, or **not assessed**. Keep disagreements. A matching hash shows the bytes are the same; it does not make a proof or an audit pass.

## Statement scope
- [ ] The draft says it is an independent research draft, not a SIMD submission and not a funded bounty.
- [ ] No sentence claims a security proof of Alpenglow, network-wide post-quantum security, liveness, activation on a live network, or Solana Foundation endorsement.
- [ ] Every model result is described as being about the abstract model only.
- [ ] The four notions (key commitment, proof of possession, valid signature, consensus finality assertion) are kept distinct, and the CLAWD PQ key registry is described only as storing commitments.

## Assumptions
- [ ] Trusted epoch records and given signature-validity inputs are stated as assumptions.
- [ ] The consistency condition `wA + wB <= total + overlap` in the intersection lemmas is acceptable and clearly stated.
- [ ] The step from "overlap exceeds a part below 20%" to "an honest signer is in the overlap" is correctly marked as needing the proposal's ancestry assumption, which is not modeled.
- [ ] The mapping from the proposal's S (distinct accounts admitted in both epochs with a valid vote) to the fixture's signer sets is faithful.

## Source fidelity
- [ ] SIMD 0772 is quoted from merge commit `22a89cbdb526db9f08ec05e5cc3f813ade5e5568` (file SHA-256 `956b6c83…5bbf`), and the threshold rules, S definition and continuity rule match that text.
- [ ] Dependency statuses are recorded as front-matter statuses at the pinned commit, not as activation claims.
- [ ] The note about the earlier svm-000002 description of the signed message is correct.

## Artifact provenance and rerun
- [ ] Crust is checked out at `78c48dfa9612232755bfd5c9d8ab7ab1c8e88c96`, and Lean 4.36.0 is used.
- [ ] `CRUST=... ./check.sh` passes: source checks, shared-body comparison, 16/16 obligations proved and verified, 38/38 fixture cases, identical repeat run, committed receipts match.
- [ ] The shared function bodies in `model/` and `spec/` really are the same arithmetic (the comparison script is itself reviewed).
- [ ] Receipt digests match those listed in EVIDENCE.md, or differences are explained.
- [ ] Fixtures contain only invented identities and weights.

## Promotion
- [ ] Nothing is promoted from "pending" until the items above are reproduced by an independent reviewer.
- [ ] Any public summary is approved separately by the owner.
