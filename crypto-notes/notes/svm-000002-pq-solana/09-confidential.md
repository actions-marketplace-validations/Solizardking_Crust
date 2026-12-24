# 9. Confidential transfers

Token-2022's confidential transfer extension hides balances and amounts. A balance is a twisted ElGamal ciphertext over Curve25519, and an amount a Pedersen commitment. Because both add, the token program can update an encrypted balance without decrypting it: a deposit adds a ciphertext, a transfer subtracts one. The [ZK ElGamal Proof program](https://docs.anza.xyz/runtime/zk-elgamal-proof) verifies the sigma and range proofs that keep this honest: that a ciphertext and a commitment hold the same amount, that a commitment holds a number of 64, 128 or 256 bits, that a ciphertext encrypts zero, that a public key is well formed.

This is the same algebra that [note 000012](../000012-pq-zcash/02-commitments.md) calls the hard part of Zcash: commitments that add. Its conclusion carries over unchanged.

## There is no drop-in replacement

000012 shows that a commitment that anyone can compute, that adds without limit, and that has short unique encodings, falls to the quantum algorithm for abelian hidden subgroups, whatever it is made of. So no post-quantum twin of a Pedersen commitment exists. Its lattice imitation takes 594 bytes and allows sums of at most seven terms, and showing that a sum hides zero takes 38 kB ([000012, README](../000012-pq-zcash/README.md#lattices-keep-some-of-it)).

Twisted ElGamal has the same shape. A lattice encryption that adds, such as a Regev-style ciphertext, carries noise that grows with each addition. An encrypted balance that has been added to a thousand times would need either large parameters or periodic refreshing by its owner, who would have to decrypt and re-encrypt it with a proof.

## What a Solana version would need

We sketch the two routes 000012 found, and what each costs here. We built neither.

- **Move the check into a proof.** Keep each balance as a hash commitment, and have the owner prove, in a hash-based proof, that the new balance equals the old one minus the amount, that both are in range, and that the owner signed. That is the recursive design of 000012 cut down to one account. The proof would be tens of kilobytes: 000012's smallest hash-based final proof is 60 kB, which is 16 v1 writes or 8 at 8 KB ([code/zk.out](code/zk.out)). We have no measured compute figure for verifying such a proof in sBPF.
- **Keep some addition with lattices.** Bounded-depth additive encryption, refreshed by the owner. Every incoming transfer would grow the noise, so a busy account would need refreshes, and each refresh is a proof.

Either way, the privacy property that ElGamal's hiding gives for free today becomes a property of a proof system. The ZK ElGamal Proof program already has the right shape for one part of this, the context state account, which lets a large proof be verified once and read by later instructions ([Chapter 6](06-staging.md)).

## What is at risk now, and what later

Two risks differ in time. *Forgery*, such as minting by a false range proof, needs a quantum computer at the moment of the attack. *Privacy*, by contrast, is at risk retroactively. Pedersen commitments hide perfectly, so amounts in them stay hidden. But ElGamal ciphertexts hide only computationally: a later reader with a quantum computer can solve for the decryption keys from the public keys on chain and read every balance ever encrypted under them. Confidential balances recorded today should be treated as public to a future quantum reader.

The same holds for any encryption a Solana application does with X25519 or other curve key exchange: the ciphertexts are on chain forever. ML-KEM ([FIPS 203](https://csrc.nist.gov/pubs/fips/203/final)) replaces the key exchange at 768 to 1,568 bytes of ciphertext, against 32 bytes for a Curve25519 point.

---

[Contents](README.md#contents) · Next: [Pairing-based applications](10-zk-apps.md)
