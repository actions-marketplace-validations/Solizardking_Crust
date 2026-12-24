# 13. Lessons and open problems

## The address was the job that mattered

Note 000012 found that the hard part of Zcash was the algebra: commitments that add, keys that shift, proofs that fold. On Solana the hard part is simpler and larger. The address is the key. Every other job in [Chapter 1](01-solana.md) can be replaced in place, at a price in bytes or compute; this one cannot, because a public key that has been on chain stays there. So a post-quantum Solana is mostly a migration, and the cryptography is the smaller part of it.

The three routes of [Chapter 2](02-addresses.md) differ in who must act and when. A new address needs the user to move funds. A registered root needs the user to act before Q-day, and the runtime to honour roots afterwards. A seed-knowledge proof needs nothing in advance, but is 400 kB and not yet sound. A cutover that strands no one needs the third route or something like it.

## Who pays the fee decides who is protected

A program can verify anything, but cannot pay. Until typed signers are live, every post-quantum design on Solana has a classical step in it, and that step is the fee payer. [Design B](11-designs.md#design-b-one-time-hash-vaults) protects balances and leaves the act of spending exposed. The lesson generalizes: in any account model, find the authorization that the system itself requires (fees, rent, upgrade authority, stake authority) before hardening the ones applications choose.

## Bytes, not compute, are the constraint

For lattice signatures, compute is tight: FN-DSA takes a third of a transaction, ML-DSA-44 nearly all of it. For hash-based ones, Solana's hash syscalls make compute cheap, and bytes dominate: SLH-DSA-128s by our model costs about 300,000 CU but 7,856 bytes. The step from 4,096 to 8,192 bytes, planned for January 2027, changes more designs in [Chapter 11](11-designs.md) than any verifier optimization we can see.

## Hash-based signatures need state, and Solana has accounts

A one-time key is dangerous in a wallet that can be restored from an old backup. It is natural for an account that closes when it is used, and for a validator, which already keeps durable state for its votes. Solana's account model is a good home for stateful hash-based keys, as long as the state lives on chain and not in the wallet.

## Open problems

These block a claim that Solana is quantum-ready, or that any of our designs is safe to use. The first three are the ones we would most like to see solved.

**Refinement from rule to program.** Our twenty obligations are about functions that state the rules. No program is proved to implement them. A vault, a staging program or a registry written in Lean and compiled with a certified compiler, as lean-svm's FN-DSA verifier is, could be proved to refine these functions. Until then the proofs are specifications, not guarantees.

**A cutover that strands no one.** Design A refuses Ed25519 after a cutover and so strands every wallet that did not register. The registry's plan uses a snapshot rollback instead. A seed-knowledge proof would let late wallets recover, but [the merged prototype](https://github.com/anza-xyz/cryptography/pull/10) enforces the seed-to-key link with Ed25519, not inside the proof, and its 400 kB need 103 v1 transactions. A sound, smaller proof, and a rule for when Ed25519 stops counting, are both open.

**Measured verifiers.** We have a model for SLH-DSA verification on hash syscalls, and no measurement. We have measurements for ML-DSA-44 and FN-DSA-512 in sBPF from others, and no ML-DSA-65 or -87 figure at all. A verifier built on the Keccak-p syscall of SIMD-0579, once it is activated, should be measured against the in-program Keccak the current verifiers carry.

The rest, in the order of the table in the [README](README.md#is-solana-quantum-ready):

- **Typed signers on mainnet.** SIMD-0759 has no mainnet feature gate. Wallets, SDKs and indexers need v2 support. Hybrid (Ed25519 and ML-DSA together) and SLH-DSA signers are not specified.
- **Room in transactions.** 362 bytes after one ML-DSA-44 signer. SIMD-0742's 8 KB is a proposal; the 12 KB step is a roadmap line.
- **Accounts that never act.** Dormant accounts, lost keys and keys already exposed. SIMD-0759 leaves them "to future proposals".
- **System authorities.** Program upgrade authorities, stake and vote withdraw authorities, token mint and freeze authorities. Each is an Ed25519 key unless moved. SIMD-0772 registers ML-DSA-44 vote keys under the Ed25519 withdrawer, so registration must precede any break.
- **Finality and liveness.** SIMD-0772 is a draft and covers safety only. Quantumglow, which covers liveness, is expected at the end of 2027. Its Ax signatures and certificates are specified in the Alpenglow whitepaper v1.2, not yet as a SIMD.
- **Shreds and node identities.** Quantumglow's block commitment and authenticated channels need a post-quantum handshake between validators, which we have not found specified. Stake-weighted QoS still proves stake with Ed25519.
- **Confidential balances.** No post-quantum replacement for twisted ElGamal on Solana. Ciphertexts on chain today can be read by a later quantum attacker.
- **Pairing-based applications.** No post-quantum proof verifier with a measured Solana cost. Groth16 pools and bridges need one before Q-day, because a broken setup lets anyone withdraw.
- **Standards and audits.** FIPS 206 is not final. The registry is a demo with no program ID. Blueshift's vault, lean-svm's verifiers and every design here are unaudited.

## What would change our view

A measurement of an SLH-DSA verifier far above our model would weaken Design D. A cryptanalytic result against ML-DSA-44 would weaken Design C, and every registry root that relies on its leaf-0 key. A sound seed-knowledge proof under 50 kB would make Design A's cutover much less harsh. And a decision about dormant accounts, either way, would settle the largest open question in this note.

---

[Contents](README.md#contents)
