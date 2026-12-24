# 2. Addresses that are keys

On Solana, Alice's address is her Ed25519 public key. That is convenient: the runtime needs no table to find whose account it is, and a wallet can show the key as the address. It also means that every funded key is public. A quantum attacker needs nothing else.

There are three ways out. Alice can move to an address that is a hash of a post-quantum key. She can commit, while Ed25519 still holds, to post-quantum keys that will replace it. Or she can prove, later, that she knows the seed behind her Ed25519 key. Solana has work under way on all three.

## A hash in place of the key

A post-quantum public key is too large to be an address: 897 bytes for FN-DSA-512, 1,312 for ML-DSA-44. So the address becomes a hash of the key, and the key travels with the signature. Anza's [checklist](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary) proposes "address versioning" that indexes new accounts by public-key hash, and suggests hashing "to the off curve portion of address space".

[SIMD-0759](https://solana.com/upgrades/post-quantum-transaction-signing), merged on 17 December 2026, does this. An ML-DSA-44 signer's address is a PDA of the System Program, from the seeds `"typed-signer"`, the scheme byte, the SHA-256 of the public key, and a bump. Three details matter.

- **Off curve.** A PDA has no Ed25519 secret key, for anyone. So an attacker who breaks Ed25519 still cannot sign for an ML-DSA-44 address. This is the curve's one job that survives a quantum computer, because it is only a membership test.
- **Key and bump inline.** The 1,312-byte key and the bump travel in the transaction, so validators verify without reading account state, on any fork. The SIMD rejected storing keys in accounts for that reason.
- **Context is the address.** Each signature uses the signer's address as its ML-DSA context string. A signature for one address is never valid for another derived from the same key.

The cost is bytes. The signer takes 3,734 bytes in the transaction ([Chapter 3](03-transaction-signatures.md)). And a program that rejects off-curve signers would reject these signers; the SIMD names that as the one exception to "programs need no changes".

What a hash gives up: an address no longer reveals the key, so a payee cannot check a signature without the transaction, and a wallet must keep the key or recompute it. SIMD-0759 has wallets derive ML-DSA-44 keys from a 32-byte seed as `ML-DSA.KeyGen_internal(sha256("solana-ml-dsa-44-key-derive-v1" || seed))`, so a seed restores to the same address anywhere.

## Commit now, use later

Alice may not want a new address. Her address may be written into token accounts, stake accounts, program upgrade authorities and other people's records. The [PQ key registry](https://github.com/solana-program/pq-key-registry) lets her keep it.

Her wallet derives post-quantum keys from her Ed25519 *seed* by HKDF, one each of ML-DSA-44, FN-DSA-512 (round-3 Falcon) and SLH-DSA-SHA2-128s by default. It puts their hashes at the leaves of a Merkle tree of height 5, and registers a 32-byte root, bound to her address and the list of schemes, in a 74-byte PDA. The deposit was 520,150 lamports on 11 December 2026, refunded on close ([PROTOCOL.md](https://github.com/solana-program/pq-key-registry/blob/main/docs/PROTOCOL.md)).

Derivation from the seed is the point. A quantum attacker recovers the scalar from the address, but the scalar is `SHA-512(seed)[..32]`, clamped. The seed, and everything derived from it, stays secret.

Registration uses Ed25519, so it must happen before Ed25519 falls. Changing or deleting a root needs Ed25519 *and* an ML-DSA-44 signature by the key at leaf 0, which the program verifies in about 1,338,000 CU, in a v1 transaction of 4,056 bytes. So an attacker who forges Ed25519 alone cannot move a registered root. Our [Design A](11-designs.md#design-a-committed-key-accounts) proves this for any run of such updates.

The registry does not authorize spends. Its README says what happens at Q-day: "the cluster halts and restores registry state from a snapshot", and patched validators then "accept a PQ signature from any key in the wallet's registered root". That patch is out of the registry's scope, and so is the choice of snapshot slot. The program has no fixed program ID yet, and its status is "demo".

The 1-of-n tree has a cost to keep in mind. "Any committed key can spend alone", so the root is only as strong as its weakest scheme. A break of ML-DSA-44 together with a forged Ed25519 signature is enough to replace the root, "even if the root also commits to a hash-based key".

## Prove the seed, later

Anza's [migration prototype](https://github.com/anza-xyz/cryptography/pull/10) takes the third route. Alice proves in zero knowledge that she knows the seed behind her address, and binds a new post-quantum key to it, without changing the address. The proof is about 400 kB and takes about 55 ms to make ([Anza](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary)). It needs no step before Q-day, which is its great advantage: users who never act can still recover.

Two caveats. As the Dark Protocol research notes record from the PR, the merged prototype enforces the seed-to-key link with an ordinary Ed25519 signature rather than inside the proof, so it is not yet sound after Q-day. And 400 kB is 103 v1 transactions to stage, or 51 at 8 KB ([code/zk.out](code/zk.out)).

## What we take from this

| Route | Address changes | Needs action before Q-day | Spend size, ML-DSA-44 | State |
|-|-|-|-|-|
| Key-hash address (SIMD-0759) | yes | move funds | 3,734 bytes per signer | merged; edgenet |
| Registry commitment | no | register | 3,901 bytes (PROTOCOL.md) | demo; runtime patch unspecified |
| Seed-knowledge proof | no | none | ~400 kB, once | prototype |

PDAs of all kinds, including vaults, need no migration of their own. What they need is that the program that owns them, and its upgrade authority, are not controlled by an Ed25519 key.

---

[Contents](README.md#contents) · Next: [Transaction signatures and fee payers](03-transaction-signatures.md)
