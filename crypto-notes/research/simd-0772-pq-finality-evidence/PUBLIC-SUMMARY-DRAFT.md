# Public-facing summary — DRAFT FOR OWNER REVIEW, NOT FOR PUBLICATION

> Draft prepared 2026-12-24 with AI assistance. Do not post, share or publish until the owner approves and an independent reviewer has checked the draft.

We are preparing an independent research note on the evidence behind SIMD 0772, the draft Solana proposal for an opt-in post-quantum finalization signal in Alpenglow based on ML-DSA-44. The note is a research plan with a small offline mathematical model. It is not a SIMD submission, and it is not a security proof.

The draft does three things:

1. It pins the proposal at its merge commit and separates what the specification requires from what has been observed in implementations. So far, nothing has been observed in implementations.
2. It keeps four ideas apart: a stored key commitment, a proof of possession, a valid signature, and a consensus finality assertion. The CLAWD PQ key registry stores commitments. It is not a consensus validator or a finality implementation.
3. It uses invented identities and weights to illustrate two pieces of arithmetic from the proposal. First, two groups that each hold at least 60% of the weight overlap in at least 20%. Second, evidence that reaches 60% in one epoch is different from evidence that meets the rule in both epochs and continues across every epoch. Lean checked 16 model statements, and 38 synthetic examples ran offline in Crust with matching expected results.

Limits: the model uses abstract arithmetic only. It does not verify signatures, run consensus, or measure performance, and it makes no claim about any live network. Independent review is pending.

