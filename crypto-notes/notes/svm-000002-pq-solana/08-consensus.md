# 8. Votes and certificates

Alpenglow validators vote with BLS signatures. A certificate, the evidence that a quorum voted, is a single 192-byte aggregate signature plus a bitmap with one bit per validator ([Quantumglow post](https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing)). The aggregate is what curves buy here: signatures that add, so evidence of a thousand votes is as short as one.

No post-quantum signature aggregates like that. Candidates "grow with the number of signers (10s to 100s of KB) and involve slow (seconds!) aggregation". Anza's April post lists two research lines, hash-based signatures aggregated by a hash-based SNARK (Ethereum's leanXMSS) and Falcon aggregated with LaBRADOR, whose post-quantum security analysis relies on rewinding and is "not fully resolved".

Solana's two answers both avoid aggregation.

## SIMD-0772: a post-quantum finality signal

[SIMD-0772](https://github.com/solana-foundation/solana-improvement-documents/blob/355a4619131b03f0960883db713b839f103fca63/proposals/0772-post-quantum-consensus-safety.md), a draft created on 16 October 2026, keeps Alpenglow as it is and adds a second vote. After a block is finalized and replayed, each admitted validator signs `(version, slot, block ID, vote account)` with ML-DSA-44 and broadcasts it in three QUIC datagrams of 1,156, 1,156 and 336 bytes. A block is post-quantum finalized when signers holding at least 60% of admitted stake in both its epoch and the next have voted for it, and every earlier epoch since activation has such a proof.

The safety argument is the usual quorum overlap: two 60% quorums share 20%, and if Byzantine stake is under 20%, an honest validator signed both, so both blocks lie on one chain. The SIMD assumes "unforgeable ML-DSA-44 signatures", a common trusted starting state, and that the adversary "may forge Ed25519 and BLS signatures".

Costs and limits, from the SIMD and [code/network.out](code/network.out):

- Each vote is 2,648 bytes. For an illustrative N validators, a node receives N × 2,648 bytes per finalized slot: 2.65 MB for N = 1,000, or 53 Mbit/s at one slot per 400 ms. A BLS certificate for the same N is 317 bytes.
- Keys are registered with the vote account's Ed25519 withdrawer, so "registrations must occur before a break in elliptical curves".
- It "addresses finality safety only". It does not guarantee liveness, or that the scheduled leader produced the block.
- If an epoch has no direct post-quantum proof, verifiers stop reporting post-quantum finality for all later epochs.

## Quantumglow: replace the cryptography, keep the speed

[Quantumglow](https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing) replaces BLS votes with Ax, an XMSS-style hash-based signature tailored to Alpenglow. Validators exchange and cache each other's one-time public keys in advance, so signatures omit Merkle paths, and votes with no payload shrink to "revealing a single secret value". Certificates stop being network messages and become local events, backed by a new single-signer *approval* message. The authors report the same latency as Alpenglow on the normal path, finalizing when 80% of stake votes to notarize. The roadmap expects it by the end of 2027.

Ax is a stateful signature: each one-time key signs once, and validators must never reuse one. That is acceptable for a validator, a single long-running process with durable state, in a way that it is not for a wallet restored from a seed ([Chapter 5](05-one-time-vaults.md)). SIMD-0772 already asks the same discipline of its ML-DSA-44 voters: "validators must keep track of their latest vote durably across restarts".

## What we did not do

We state no rule about consensus and prove nothing about it. Both proposals carry their own safety arguments. We note one dependency for [Chapter 13](13-open-problems.md): every post-quantum consensus key on Solana today would be registered under an Ed25519 authority, so the registration must precede any break, just as for wallets.

---

[Contents](README.md#contents) · Next: [Confidential transfers](09-confidential.md)
