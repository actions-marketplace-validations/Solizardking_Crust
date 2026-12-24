# 11. Four ledgers

A replacement for one job can spoil another. A one-time hash key protects a vault, but a vault cannot pay its own fees. A typed signer pays fees, but leaves 362 bytes for the transaction. A staged signature fits any size, but turns one transaction into four. Effects like these show only when the parts are put together.

So we assembled four experimental *SVM ledgers*. Each is a set of account rules on top of the SVM as it is, not a new chain. For each we give a cost table, one transaction per row, and say which numbers are measured, which are computed by our model and which are assumed. All tables come from [code/designs.out](code/designs.out). Byte counts use one model of a v1 transaction: 56 fixed bytes, plus 64 per Ed25519 signature, 32 per account key and the instruction data. That model reproduces the registry's stated 4,056-byte `Update` exactly and its two `Close` sizes to within one byte ([code/tx_sizes.out](code/tx_sizes.out)).

Each design also has one rule, stated in Crust and proved in Lean. [Chapter 12](12-proofs.md) says what those proofs cover.

## Design A: committed-key accounts

*Idea.* An ordinary Ed25519 wallet keeps its address. Before a cutover slot, it registers a Merkle root of post-quantum keys derived from its seed, as the [PQ key registry](https://github.com/solana-program/pq-key-registry) does. From the cutover on, the runtime ignores Ed25519 for this wallet and accepts instead a signature by any key under a root that was set before the cutover, with its Merkle proof.

| Transaction | Bytes | Limit | Compute | Sources |
|-|-:|-|-|-|
| register (Transfer + Create), Ed25519 | 300 | legacy | 2,026 to 4,018 CU | bytes model; CU measured by the registry's authors (Mollusk) |
| update root, Ed25519 + ML-DSA-44 in program | 4,056 | v1 | ~1,338,000 CU | bytes stated by PROTOCOL.md, model agrees; CU measured by its authors |
| after cutover: transfer by an FN-DSA-512 key | 1,982 | v1 | in the runtime | bytes model; verification assumed native |
| after cutover: transfer by an ML-DSA-44 key | 4,065 | v1 | in the runtime | bytes model; verification assumed native |

*What is assumed.* A patched runtime that checks the Merkle proof and signature and treats the wallet as a signer; the PROTOCOL.md sketches it and leaves it out of scope. A cutover slot chosen and agreed. A post-cutover root counts only if it was set before the cutover, which handles the attacker who forges Ed25519 to register a root for an unregistered wallet; the registry's own plan handles it with a snapshot rollback instead.

*What it keeps.* The address, and every reference to it in token accounts, stake accounts and upgrade authorities. One backup: the PQ keys come from the same seed.

*What breaks.* Wallets that never register before the cutover lose the ability to spend. The root is 1-of-n over its schemes, so it is as strong as its weakest one. And the `Update` path costs nearly a whole transaction's compute.

*Rule proved* ([spec/registry_cutover.crust](spec/registry_cutover.crust), 5 obligations). From the cutover on, Ed25519 without a PQ signature never authorizes; a key outside the root never does; a root set at or after the cutover never does; a registered key authorizes without Ed25519; and along any run of updates authorized by Ed25519 alone, the root never changes.

## Design B: one-time hash vaults

*Idea.* Funds sit in a PDA whose seed is the hash of a Winternitz public key. A spend reveals the signature, pays out, closes the vault, and moves the remainder to a fresh vault under the next key, as [Blueshift's vault](https://github.com/blueshift-gg/solana-winternitz-vault) does. We use `n = 28` bytes.

| Transaction | Bytes | Limit | Compute | Sources |
|-|-:|-|-|-|
| open vault, Ed25519 fee payer | 261 | legacy | ~3,000 CU | bytes model; CU assumed (one PDA derivation and a transfer) |
| split, w = 256, Ed25519 fee payer | 1,129 | legacy | 389,803 CU mean | bytes model; CU model, hash syscalls only |
| split, w = 16, Ed25519 fee payer | 1,941 | v1 | 45,086 CU mean | bytes model; CU model, hash syscalls only |
| split, w = 16, ML-DSA-44 typed fee payer | 5,611 | 8 KB | 45,086 CU mean | bytes model; fee payer per SIMD-0759 |

*What is assumed.* That the truncated hash resists preimages at about 2^112 against Grover; that the program around the hash calls adds little; that the vault program's upgrade authority is itself not an Ed25519 key.

*What it keeps.* The most conservative assumption in this note: only hashes.

*What breaks.* Stateless keys: the wallet must track an index. Lasting addresses: each spend moves the funds. And, with an Ed25519 fee payer, the ability to spend; the fully post-quantum row needs 8 KB transactions.

*Rule proved* ([spec/wots_vault.crust](spec/wots_vault.crust), 4 obligations). Along any run of attempts a vault accepts at most one spend; a spent vault accepts none; a message that does not name the vault and its recipients is refused; and raising any digit of a two-digit message lowers its checksum.

## Design C: typed-signer accounts

*Idea.* The account's address is a PDA of the System Program derived from the SHA-256 of an ML-DSA-44 public key. The key and its signature travel in the transaction as a typed signer, and the signer can pay fees. This is our model of [SIMD-0759](https://solana.com/upgrades/post-quantum-transaction-signing), not a new proposal.

| Transaction | Bytes | Limit | Compute | Sources |
|-|-:|-|-|-|
| SOL transfer, one ML-DSA-44 signer | 3,904 | v1 | one signature's price | bytes model; SIMD-0759 states 362 bytes of message room |
| token transfer | 3,999 | v1 | one signature's price | bytes model; account count assumed |
| two ML-DSA-44 signers | 7,672 | 8 KB | two signatures' price | bytes model |
| plus an FN-DSA-512 check by CPI | 5,547 | 8 KB | 532,841 CU | bytes model; CU measured (lean-svm PR #37) |

*What is assumed.* ML-DSA-44 is unforgeable; SHA-256 resists collisions in the address derivation; the runtime verifies before execution.

*What it keeps.* Everything programs see: a signer is a signer. Stateless verification on any fork. A seed that restores to the same address.

*What breaks.* Room in the transaction, until 8 KB. The address: funds must move to it. Lookup tables, and tools that treat the first signature as the id.

*Rule proved* ([spec/typed_fee_payer.crust](spec/typed_fee_payer.crust), 6 obligations). Ed25519 never signs for an ML-DSA-44 address; the key must hash to the address; a signature whose context is another address is refused; unknown kinds are refused; no fee moves without authorization; and the payer's balance plus the fee collected equals the balance before.

## Design D: staged verification

*Idea.* A large signature, such as SLH-DSA-128s, is written to a staging account over several transactions. A final transaction verifies it over the staged digest and executes that message once. SLH-DSA because it is the only FIPS-final family that rests on hashes alone, and because Solana prices hashing well.

| Transaction | Bytes | Limit | Compute | Sources |
|-|-:|-|-|-|
| stage SLH-DSA-128s: each of 3 writes | 4,096 | v1 | ~5,000 CU | bytes model (staging.py); CU assumed |
| stage SLH-DSA-128s: 1 write, once 8 KB is live | 8,065 | 8 KB | ~5,000 CU | bytes model; CU assumed |
| verify SLH-DSA-128s and execute | 345 | legacy | 296,291 CU mean, 334,435 max | bytes model; CU model, hash syscalls only |
| the same, ML-DSA-44 typed fee payer | 4,015 | v1 | as above | bytes model |
| verify SLH-DSA-128f and execute, after 2 to 5 writes | 345 | legacy | 863,790 CU mean | bytes model; CU model |
| stage ML-DSA-65, then verify | 345 | legacy | unmeasured | ML-DSA-44 alone is ~1,338,000 CU, measured by others |

*What is assumed.* That an SLH-DSA verifier built on `sol_sha256` costs close to its syscalls; no such verifier is measured here, and one author-reported simulation took 377,146 CU. That writes are restricted to the stage's owner.

*What it keeps.* Any signature size, and the conservative hash-only assumption with SLH-DSA.

*What breaks.* Atomicity: one action becomes four transactions and four fees. Latency. And the fee payer of each write, unless typed signers are used, which shrinks each write to 217 bytes until 8 KB arrives.

*Rule proved* ([spec/staged_verify.crust](spec/staged_verify.crust), 5 obligations). A stage never executes a message other than the one whose signature was checked, never with a mismatched digest, never before all chunks arrive, never after a write that follows verification, and at most once along any run.

## Which parts fit together

| Goal ([goals.md](goals.md)) | A | B | C | D |
|-|-|-|-|-|
| G1 address survives | yes | no | no | yes, if combined with A |
| G2 post-quantum fee payer | after cutover | with C | yes | with C |
| G3 fits 4,096 bytes | yes | yes, Ed25519 payer | yes, one signer | each transaction yes |
| G4 one transaction per action | yes | yes | yes | no |
| G5 stateless keys | yes | no | yes | yes |
| G6 only hash assumptions possible | with SLH-DSA key, 8 KB | yes | no | yes |
| G7 needs no runtime change | no | yes | no (SIMD-0759) | yes |

Two combinations stand out. **C + D** gives a fully post-quantum path today, at a price: an ML-DSA-44 typed signer pays, and an SLH-DSA signature staged beside it adds a hash-only factor. **A + C** is the migration: commit a root now with the old key, and move to a typed address when wallets support it; the registry keeps the old address controllable meanwhile.

---

[Contents](README.md#contents) · Next: [What the proofs say](12-proofs.md)
