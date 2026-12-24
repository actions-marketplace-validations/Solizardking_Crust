# 7. Signed shreds

A Solana block leaves its leader as shreds, each one UDP packet. A chained Merkle data shred is 1,203 bytes. Its first 64 bytes are the leader's Ed25519 signature over the Merkle root of its erasure set of 32 data and 32 coding shreds; then come headers, a chained root of 32 bytes, a Merkle proof of six 20-byte entries, and the block data ([Solana protocol specification, ch. 9](https://bw-solana.github.io/solana-protocol-spec/09-shreds-erasure-coding-and-block-reconstruction.html); [shred format](https://github.com/solana-foundation/specs/blob/main/p2p/shred.md)). The capacity for block data is `1203 − 88 − 32 − 20 × 6 = 963` bytes.

The signature lets a validator reject a forged shred on arrival, before it forwards it down the Turbine tree. The Merkle scheme already amortizes the signing: one signature covers 64 shreds. But every shred still carries it, because every shred must be checkable alone.

## A post-quantum signature in every shred

If the 64 bytes become a post-quantum signature, the block data shrinks ([code/network.out](code/network.out)):

| Signature in each shred | Bytes | Block data per shred |
|-|-:|-|
| Ed25519 | 64 | 963 bytes |
| FN-DSA-512 | 666 | 361 bytes, 37% of today's |
| ML-DSA-44 | 2,420 | does not fit |
| SLH-DSA-128s | 7,856 | does not fit |

So a direct swap would nearly triple the packets per block with Falcon, and is impossible with the FIPS-final schemes. Anza's checklist proposes sending shreds "over a networking protocol that allows for larger units of data" and leaning on XDP for throughput.

## Quantumglow's answer: sign the block, not the shred

[Quantumglow](https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing) drops the per-shred signature. The leader signs one short *block commitment* to the whole payload, disseminated through Rotor, and shreds travel over authenticated channels with symmetric authentication. "A validator accepts a block only after receiving the matching block commitment." The authors state that leader equivocation stays as hard as before; the proofs are in Section 5 of the Alpenglow whitepaper v1.2.

What this gives up: a validator can no longer check a single shred against the leader alone. It must trust the channel it came from until the commitment arrives. Symmetric authentication is post-quantum (a MAC under a shared key needs only Grover-sized keys), but the keys of those channels must themselves be agreed. In our reading, validators agree them today over QUIC with TLS 1.3, whose certificates carry Ed25519 node identities ([Chapter 1](01-solana.md)) and whose usual key exchange is elliptic-curve Diffie–Hellman. A post-quantum handshake, such as ML-KEM in TLS, is a dependency that the post does not spell out and that we have not found specified.

## Node identities

The same Ed25519 identities authenticate gossip and stake-weighted QoS. Anza lists moving stake-weighted QoS to a post-quantum scheme as a separate item. A forged identity costs availability rather than funds, but in a network that prices access by stake, availability is the attack surface.

## What we did not do

We prove nothing about shreds. The question that a proof would answer, whether block commitments plus authenticated channels give the same equivocation resistance as signed shreds, is Quantumglow's, and its authors give their own proofs.

---

[Contents](README.md#contents) · Next: [Votes and certificates](08-consensus.md)
