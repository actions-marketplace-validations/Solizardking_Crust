# 3. Transaction signatures and fee payers

A Solana signature is 64 bytes, verified before the transaction runs, by every validator, in parallel, with no account state. The first signer pays the fee. Programs see only which accounts signed. Each property is worth keeping. A post-quantum signer can keep all of them except the size.

## Why the fee payer matters most

Suppose Alice moves her savings into a vault program that checks FN-DSA-512 signatures. The vault is safe from a quantum attacker. But the transaction that withdraws from it still needs a fee payer, and only an ordinary signer can pay: "Vaults are user defined programs and therefore cannot pay fees in the Solana protocol as it exists today. Any fee payer account will be drainable" ([Anza](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary)).

So a program-level fix protects balances, but not the ability to act on them. An attacker who drains or front-runs every Ed25519 fee payer can stop Alice reaching her vault, though not take what is in it. SIMD-0759's page puts the same point the other way: Vector and Squads verify post-quantum signatures on chain, "but every transaction that reaches them still needs an Ed25519 signature from its fee payer".

## Typed signers

[SIMD-0759](https://solana.com/upgrades/post-quantum-transaction-signing) adds a v2 transaction format, version byte `0x82`. It is v1 with one change: each signature begins with a scheme byte that fixes its length.

| Scheme | Bump | Public key | Signature | Total |
|-|-:|-:|-:|-:|
| `0x00` Ed25519 | | | 64 | 65 |
| `0x01` ML-DSA-44 | 1 | 1,312 | 2,420 | 3,734 |

"Once verified, an ML-DSA-44 signer is an ordinary signer. It can be the fee payer". The program ABI, CPI, PDAs and account locking do not change. Each typed signature counts as one signature for the fee and the cost model. The SIMD argues that ML-DSA-44 verifies about as fast as Ed25519; [a benchmark on the proposal](https://github.com/solana-foundation/solana-improvement-documents/pull/759#issuecomment-7785083044) found that true of an optimized verifier and 2.2 times slower for the one in the reference SDK branch. Bandwidth is not charged extra.

It ships in Solana 3.0 (Agave v5.0, Firedancer v27.01), runs on the post-quantum test cluster edgenet, and has no mainnet feature gate yet. The roadmap targets February 2027.

## The room that is left

One ML-DSA-44 signer leaves little of a 4,096-byte transaction ([code/tx_sizes.out](code/tx_sizes.out)):

| Limit | Room after one ML-DSA-44 signer |
|-|-:|
| 4,096 (v1, live) | 362 bytes |
| 8,192 (SIMD-0742, targeted January 2027) | 4,458 bytes |
| 12 KB (roadmap, February 2027; we take 12,288) | 8,554 bytes |

At 4,096 bytes a plain SOL transfer fits, at 3,904 bytes by our model, and so does a token transfer at about 3,999 ([code/designs.out](code/designs.out)). Two ML-DSA-44 signers do not: 7,672 bytes. A transaction that adds an FN-DSA-512 check by CPI, for a second factor, needs 5,547 bytes. Until 8 KB is live, a post-quantum fee payer leaves room for very little else.

Why ML-DSA-44 and not FN-DSA-512, which is smaller (1,563 bytes with its key)? The page answers: FIPS 206 is not final, "which makes it risky to build into the protocol". SLH-DSA "leaves little or no room for a message". Stateful XMSS and LMS would make signature checks depend on on-chain state, which the stateless verification pipeline avoids. Other schemes can come later, each behind its own feature gate.

## What breaks

- **The first signature as an id.** Many tools key a transaction by its first signature. Under v2 that "may no longer uniquely identify" it; a draft [sRFC](https://github.com/solana-foundation/SRFCs/discussions/19) proposes `BLAKE3("solana-tx-message-v1" || message_bytes)`.
- **Lookup tables.** v2 keeps v1's inline addresses, up to 64. Applications that rely on v0 lookup tables must change.
- **Off-curve signer checks.** A program that refuses off-curve signers refuses ML-DSA-44 signers.
- **Existing accounts.** Nothing moves by itself. "Recovering accounts whose Ed25519 keys are already compromised is left to future proposals."
- **Hybrid signatures.** Not covered by the SIMD. A program can still require two signers of different schemes, in 3,734 + 65 bytes, or verify a second scheme itself.

## Our model

[Design C](11-designs.md#design-c-typed-signer-accounts) restates SIMD-0759's signer rule as a short function and proves in Lean that an Ed25519 signature can never satisfy it for an ML-DSA-44 address, that a signature whose context is another address is refused, that an unknown scheme is refused, and that the fee is debited only after authorization, with lamports conserved ([spec/typed_fee_payer.crust](spec/typed_fee_payer.crust)). The model says nothing about the verifier, which is assumed unforgeable, or about the SHA-256 in the address, which is assumed collision-resistant.

---

[Contents](README.md#contents) · Next: [Signature checks inside programs](04-program-verifiers.md)
