# 5. One-time hash vaults

An Ed25519 key signs forever, and keeps no state. A Winternitz key signs once. That sounds like a step back, but on Solana it fits a pattern the runtime already supports: an account that is closed when it is used.

## The vault

[Blueshift's Winternitz vault](https://github.com/blueshift-gg/solana-winternitz-vault), listed by the Foundation as shipped in January 2025, works like this. Alice makes a Winternitz key pair and uses the hash of the public key as the seed of a PDA. To spend, she signs a message naming the amount, the account that receives it, and the account that receives the rest. The program recomputes the public key from the signature, checks its hash against the PDA seeds, pays out, and closes the vault. The rest goes to a fresh vault under a fresh key.

Each signature reveals about half of the one-time secret, so the key must never sign again. Closing the vault makes that a property of the chain rather than of Alice's discipline. The vault uses Keccak-256 truncated to 224 bits "due to Solana's instruction data limits". Its README is candid: it is unaudited, and a keypair-held upgrade authority would still put funds at risk.

## Why the checksum

Each of a Winternitz signature's chains reveals a value some number of hash steps before a public end. Anyone can hash a revealed value further, and so turn a signature on one digit into a signature on a larger digit. The checksum stops this. It sums `w - 1 - d` over the message digits and signs that sum too, so raising any message digit lowers the checksum, and lowering a checksum digit means inverting the hash.

We prove the step for a pair of digits with `w = 16`: if each new digit is at least the old one, at most 15, and one is strictly larger, the checksum is strictly smaller (`forward_hashing_lowers_checksum` in [spec/wots_vault.crust](spec/wots_vault.crust)). The argument for any number of digits is the same sum; Lean checks the two-digit instance.

## Size against compute

The two parameters trade bytes for hashing. With `n`-byte hash values and `w`-ary digits, a signature has `len1 = ⌈8n / log₂ w⌉` message chains and a few checksum chains, and verification takes on average about `(w − 1)/2` hash calls per chain. We ran a plain Winternitz scheme on the host with SHA-256 truncated to `n` bytes in place of truncated Keccak, verified 1,000 random 72-byte messages per row, and priced each hash as one Solana hash syscall ([code/wots.out](code/wots.out)):

| n | w | Chains | Signature | Hash calls, mean | Syscall CU, mean | Max | Fits |
|-:|-:|-:|-:|-:|-:|-:|-|
| 28 | 16 | 59 | 1,652 | 447 | 45,086 | 60,432 | v1 |
| 28 | 256 | 30 | 840 | 3,933 | 389,803 | 530,771 | legacy and v1 |
| 32 | 16 | 67 | 2,144 | 508 | 52,394 | 63,393 | v1 |

(A row with `n = 16` in the output shows the shape of the trade; at 64 bits against Grover it is too small to use.)

At `n = 28`, only `w = 256` fits a legacy 1,232-byte transaction, and it costs about nine times the compute of `w = 16`. With v1 transactions live, `w = 16` is the better point: 1,652 bytes and about 45,000 CU, a thirtieth of the budget. These are syscall charges only, with the program's own work excluded; we have not measured the Blueshift program and do not know its parameters beyond the 224-bit hashes.

## What it keeps and what it loses

A vault keeps the strongest assumption in this note: only that a hash is hard to invert. It needs no lattice and no new standard.

It loses three things.

- **Stateless keys.** Every spend needs a new key and a new vault. A wallet must derive keys from its seed and an index, and must never reuse an index. A wallet restored from an old backup can pick an index that it has already used; the chain refuses the second spend (the vault is closed), but if the first signature was published and not landed, the leaked half of the secret is out. [Note 000012's chapter on copied seeds](../000012-pq-zcash/13-open-problems.md#a-seed-can-be-copied) treats the same pitfall for hash-based signers.
- **Addresses that last.** A vault's address changes with every spend, so it cannot be published as a deposit address the way an Ed25519 address can.
- **A post-quantum fee payer.** Every split needs one. With an Ed25519 fee payer, the vault's balance is safe but the act of spending is not. With an ML-DSA-44 typed signer as fee payer the split is 5,611 bytes, which needs 8 KB transactions ([code/designs.out](code/designs.out)).

## What we prove

Along any run of spend attempts, a vault accepts at most one, whatever the attempts carry (`one_key_authorizes_at_most_once`). A spent vault accepts nothing, and a signature on a message that does not name this vault and its recipients is refused. The proofs treat "the chains verify" and "the message binds the vault" as booleans: they show that the vault's rule enforces one use, not that Winternitz is unforgeable.

---

[Contents](README.md#contents) · Next: [Witnesses larger than a transaction](06-staging.md)
