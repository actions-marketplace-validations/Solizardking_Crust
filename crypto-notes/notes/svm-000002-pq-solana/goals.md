# The goals

Suppose that we replace Alice's Ed25519 key with ML-DSA-44. She can still sign, and the runtime can still verify, but now her transaction has 362 bytes left, her address has changed, and every tool that read her first signature as the transaction's id is wrong. Each change did the obvious job and lost a less obvious one. To notice such losses, we need a list of what Solana's curves give.

Goals S1 to S12 are our reading of what Solana gets from elliptic curves today, from the sources in [Chapter 1](01-solana.md). They are not a specification by Solana's developers. G1 to G7 are the short forms used in [Chapter 11](11-designs.md)'s comparison.

## What curves give Solana

<a id="s1"></a>**An address is a key** (S1). 32 bytes; the runtime needs no table to find the key, and a payee needs no lookup to check a signature.

<a id="s2"></a>**Any key can pay** (S2). The fee payer is just the first signer. No program, registry or prior setup is needed.

<a id="s3"></a>**Signatures are small** (S3). 64 bytes, so a legacy 1,232-byte transaction can carry several signers and about 30 accounts.

<a id="s4"></a>**Verification is stateless and parallel** (S4). Signatures are checked before execution, against no account state, on any fork, by GPU or CPU in batches. Historical transactions can be re-verified by anyone.

<a id="s5"></a>**Keys never run out** (S5). An Ed25519 key signs any number of messages with no counter, and a wallet restored from its seed behaves exactly as before.

<a id="s6"></a>**Programs can own addresses with no key** (S6). PDAs are off the curve, so no secret key exists.

<a id="s7"></a>**Programs check foreign signatures cheaply** (S7). Ed25519, secp256k1 and secp256r1 precompiles verify natively; a program reads the verdict.

<a id="s8"></a>**Every shred is checkable alone** (S8). One 64-byte signature per packet lets a validator drop forged shreds on arrival.

<a id="s9"></a>**Votes aggregate** (S9). A certificate for any number of validators is a 192-byte BLS signature and a bitmap.

<a id="s10"></a>**Encrypted balances add** (S10). Twisted ElGamal ciphertexts and Pedersen commitments update without decryption.

<a id="s11"></a>**Short proofs verify cheaply** (S11). Groth16 over BN254: 256 bytes and about 100,000 CU.

<a id="s12"></a>**One seed backs up everything** (S12). The Ed25519 seed is the only secret; everything else is derived.

## The comparison goals

| Goal | Meaning | From |
|-|-|-|
| G1 | The existing address keeps working and keeps its funds | S1 |
| G2 | A post-quantum key can pay the fee | S2 |
| G3 | The authorizing transaction fits in 4,096 bytes, the limit live today | S3 |
| G4 | One action is one transaction | S3, S4 |
| G5 | Keys keep no state and never run out | S5, S12 |
| G6 | The design can rest on hash assumptions alone | ours |
| G7 | No change to the runtime is needed | ours |

G6 and G7 are our additions. G6 because hash-based signatures rest on the most studied assumption, as Anza's Quantumglow post puts it, "about as conservative of an assumption as possible". G7 because a design that needs no runtime change can be deployed by anyone, now.

## What the replacements lose, in brief

| Goal | What a post-quantum replacement loses | Chapter |
|-|-|-|
| S1 | The address becomes a hash; old addresses need a commitment or a move | [2](02-addresses.md) |
| S2 | Needs typed signers (SIMD-0759); program vaults cannot pay | [3](03-transaction-signatures.md) |
| S3 | 2,420 to 7,856 bytes per signature | [3](03-transaction-signatures.md), [6](06-staging.md) |
| S4 | Kept by SIMD-0759 (key inline); lost by stateful schemes | [3](03-transaction-signatures.md) |
| S5 | Kept by ML-DSA, FN-DSA, SLH-DSA; lost by Winternitz and XMSS | [5](05-one-time-vaults.md), [8](08-consensus.md) |
| S6 | Kept: membership off the curve is not a hardness assumption | [2](02-addresses.md) |
| S7 | No PQ precompile; sBPF verifiers cost 0.13M to 1.34M CU | [4](04-program-verifiers.md) |
| S8 | Lost; Quantumglow signs the block instead | [7](07-shreds.md) |
| S9 | Lost; SIMD-0772 sends raw votes, Quantumglow records certificates locally | [8](08-consensus.md) |
| S10 | No post-quantum twin; checks move into proofs | [9](09-confidential.md) |
| S11 | Hash-based proofs are tens to hundreds of kB, with no syscall | [10](10-zk-apps.md) |
| S12 | Kept, if PQ keys derive from the Ed25519 seed (the registry, SIMD-0759) | [2](02-addresses.md) |
