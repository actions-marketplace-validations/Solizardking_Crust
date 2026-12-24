# 1. What curves do on Solana

Anza's [post of 27 April 2026](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary) names four places where the Solana protocol uses elliptic curves: the account model, block propagation, consensus, and user programs. Looked at job by job, there are more. This chapter lists each job, the curve that does it, and the primary source. Later chapters take the jobs one at a time.

We follow one transaction. Alice sends 5 SOL to Bob, a program checks a passkey signature on the way, and the block that holds it is shredded, voted on and finalized.

## Alice's address is her key

An ordinary Solana address is a 32-byte Ed25519 public key. SIMD-0759's [upgrade page](https://solana.com/upgrades/post-quantum-transaction-signing) states it plainly: "An Ed25519 signer's address is still its public key." There is no hash between them. Every key that has ever received funds is public.

On Ed25519, a secret key is derived from a 32-byte seed by SHA-512 and clamping (RFC 8032). The seed matters later: a quantum attacker who solves the discrete logarithm gets the scalar, not the seed, and both the [PQ key registry](https://github.com/solana-program/pq-key-registry/blob/main/docs/PROTOCOL.md#key-derivation) and Anza's [seed-knowledge migration](https://github.com/anza-xyz/cryptography/pull/10) build on that gap.

## Alice signs, and pays the fee

"Every signature on a Solana transaction today is an Ed25519 signature, including the fee payer's" ([SIMD-0759 page](https://solana.com/upgrades/post-quantum-transaction-signing)). The first signer pays the fee. Validators check every signature before execution, statelessly and in parallel, and a program sees only the result: which accounts signed.

The signature is 64 bytes, and that fixes much of the format. A legacy transaction holds 1,232 bytes, so a few signers and a few dozen accounts fit. The v1 format of [SIMD-0385](https://github.com/solana-foundation/solana-improvement-documents/blob/main/proposals/0385-transaction-v1.md) raised the limit to 4,096 bytes; it has been [live on mainnet since epoch 1035](https://solana.com/upgrades/larger-transaction-sizes), 15 September 2026.

## Programs own addresses that have no key

A program-derived address (PDA) is a hash of seeds and a program id that is [guaranteed to be off the Ed25519 curve](https://solana.com/docs/core/pda). If the hash lands on the curve, derivation tries the next bump. Off the curve, no secret key exists, so only the program can sign for the address, through `invoke_signed`.

This job uses the curve only as a test of membership. A point that is not on the curve has no discrete logarithm, for a quantum attacker or anyone else, so PDAs need no replacement. SIMD-0759 reuses the trick: its ML-DSA-44 addresses are PDAs of the System Program, so no Ed25519 key can sign for them ([Chapter 2](02-addresses.md)).

## A program checks another signature

Three [precompiles](https://solana.com/docs/core/programs/precompiles) verify signatures natively, outside the sBPF virtual machine: Ed25519 (`Ed25519SigVerify111…`), secp256k1 public-key recovery in Ethereum's style (`KeccakSecp256k1…`) and secp256r1, the passkey curve, up to eight signatures per instruction (`Secp256r1SigVerify1…`). A program reads their results through the instructions sysvar. There are also [syscalls](https://solana.com/developers/docs/core/programs/syscall-reference) for secp256k1 recovery (25,000 CU), Curve25519 group operations and multi-scalar multiplication, and BN254.

Any program that authorizes with these, such as a multisig, a passkey wallet or a bridge, is exposed exactly as the account model is.

## The block is shredded and signed

The leader cuts the block into *shreds* of about 1.2 kB, each one UDP packet, and groups them into sets of 32 data and 32 coding shreds. It signs the Merkle root of each set with its Ed25519 identity key, and every shred carries that 64-byte signature and a Merkle proof ([shred specification](https://github.com/solana-foundation/specs/blob/main/p2p/shred.md); [agave `merkle.rs`](https://github.com/anza-xyz/agave/blob/master/ledger/src/shred/merkle.rs)). A forger could flood Turbine with invalid shreds; Anza calls the result "loss of availability".

Validator identities are Ed25519 keys elsewhere in the network too. Stake-weighted quality of service, which decides whose packets a leader accepts, "relies on Ed25519 signatures to prove stake ownership" ([Anza](https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary)).

## Validators vote, and the votes add up

Alpenglow has been live on mainnet [since October 2026](https://solana.com/news/solana-accelerates-post-quantum-roadmap-to-february-including-consensus). Its votes are BLS signatures over pairing-friendly curves, and a certificate is one 192-byte aggregate signature plus a bitmap of who signed ([Quantumglow post](https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing)). Vote and stake accounts are controlled by Ed25519 authorities ([SIMD-0772](https://github.com/solana-foundation/solana-improvement-documents/blob/355a4619131b03f0960883db713b839f103fca63/proposals/0772-post-quantum-consensus-safety.md)). Forged votes could finalize conflicting forks.

## Balances can be hidden

Token-2022's confidential transfer extension keeps balances as twisted ElGamal ciphertexts over Curve25519 and amounts as Pedersen commitments. The native [ZK ElGamal Proof program](https://docs.anza.xyz/runtime/zk-elgamal-proof) verifies the proofs that go with them: that a ciphertext encrypts zero, that a ciphertext and a commitment hold the same amount, that a commitment holds a 64-, 128- or 256-bit number, that a public key is well formed. All of these rest on the discrete logarithm in Curve25519.

## Applications prove things with pairings

The `sol_alt_bn128_group_op` syscall does BN254 addition, scalar multiplication and pairing checks, and `sol_poseidon` hashes over BN254's scalar field ([syscall reference](https://solana.com/developers/docs/core/programs/syscall-reference)). Together they make Groth16 verification cheap: [Light Protocol's verifier](https://github.com/Lightprotocol/groth16-solana) takes 78,293 to 108,762 CU. [Dark Protocol](https://github.com/Solizardking/Dark-Protocol)'s shielded SOL pool on devnet verifies a Groth16 proof in 106,393 CU per withdrawal. Pairing-based proofs are not post-quantum sound.

## Eleven jobs

| What curves provide | What Solana gets from it | Chapter |
|-|-|-|
| An address that is the key | Accounts need no lookup or registration | [2](02-addresses.md) |
| A test of curve membership | Program-owned addresses with no key | [2](02-addresses.md) |
| 64-byte, stateless signatures | Any key signs and pays fees; many signers fit in 1,232 bytes | [3](03-transaction-signatures.md) |
| Fast native verifiers (precompiles, syscalls) | Programs check Ed25519, secp256k1 and passkey signatures cheaply | [4](04-program-verifiers.md) |
| Unlimited signatures from one seed | Keys never run out and keep no state | [5](05-one-time-vaults.md) |
| Small witnesses | Authorization fits in the transaction that uses it | [6](06-staging.md) |
| A per-packet signature | Each shred is authenticated on arrival | [7](07-shreds.md) |
| Signed node identities | Stake-weighted QoS and gossip | [7](07-shreds.md) |
| Signatures that aggregate | Constant-size certificates | [8](08-consensus.md) |
| Ciphertexts and commitments that add | Encrypted balances update without decryption | [9](09-confidential.md) |
| Pairings | Short proofs, verified for about 100,000 CU | [10](10-zk-apps.md) |

Hashes already do several jobs on Solana: PDAs, the Merkle trees in shreds, proof-of-history and the bank hash. Those need larger outputs at most (Grover), not replacement.

## The scope of this note

We try hashes and lattices at each job, then put parts together in [four experimental designs](11-designs.md). Unlike 000012's twelve ledgers, which start from an empty chain, these start from Solana as it is: its account model, its runtime limits and its accepted proposals. We prefer what can be measured on Solana today, and we label every number ([EVIDENCE.md](EVIDENCE.md)).

We use the NIST standards ML-DSA (FIPS 204), SLH-DSA (FIPS 205) and ML-KEM (FIPS 203), FN-DSA (Falcon; FIPS 206 is still a draft), and plain Winternitz one-time signatures. Like 000012, we leave out isogenies; Anza's post mentions SQIsign as smaller and less mature.

---

[Contents](README.md#contents) · Next: [Addresses that are keys](02-addresses.md)
