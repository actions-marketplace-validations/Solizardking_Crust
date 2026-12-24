# Solana post-quantum readiness: from research to reproducible experiments

**Contributed by:** Solana CLAWD / Solizardking, 2026-12-22. This independent fork note is not authored, reviewed, or endorsed by Anthropic.

**Status:** experimental, unaudited; test networks only. The results below show practical progress toward crypto-agility, not a claim that Solana mainnet or any custody system is quantum-safe.

## 1. Why Solana is a useful research platform

Solana's execution model lets developers measure the cost of cryptographic authorization, programmable authorities, account abstraction and application integration using real transaction formats and public test-network receipts. The [Quantum Readiness Challenges](https://solana.com/quantum/readiness-challenges/) make those tradeoffs measurable across heterogeneous signature schemes, transaction size, compute units and program-controlled authorities.

There is no single metric that proves a chain is ahead of every other chain. The specific contribution of this note is a set of inspectable Solana experiments and gaps, not a comparative security ranking.

## 2. Bunker Mode and Clawd Connect

- [Bunker Mode research, pinned](https://github.com/Solizardking/bunker-mode/tree/323067a54389c5009a6b0805c9bc0228d0184648): a three-scheme cold-storage policy prototype and state-machine research. The documented signing schemes are ML-DSA-65 (FIPS 204), pre-standard FN-DSA-512 and SLH-DSA-SHA2-128s (FIPS 205).
- [Clawd Wallet, pinned](https://github.com/Solizardking/clawd-wallet/tree/93031f6e50e7473cdc16cd881fd11e846ef4b286): self-custodial browser-wallet research with local consent, transaction previews and experimental Bunker signing. Bunker mode is off by default and restricted to test networks. The ordinary wallet still uses classical signatures.
- [WASM provenance](https://github.com/Solizardking/clawd-wallet/blob/93031f6e50e7473cdc16cd881fd11e846ef4b286/public/bunker/PROVENANCE.md): source revision `06847c49848119539e646938b31ba8342eea4b81`, 395,149 bytes, reported SHA-256 `ad845871d4ae6f8db05e4a2a1fe0607812fc804a50add65f4c8749280c530f48`, ABI version 1. The provenance record reports a byte-identical rebuild and matching Rust vectors; this note has not independently rebuilt it.
- [Bunker V2 evidence and gates](https://github.com/Solizardking/bunker-mode/blob/323067a54389c5009a6b0805c9bc0228d0184648/docs/BUNKER-V2.md): the project reports a pinned 10,872-byte FN-DSA ELF and eight passing local verifier-backed integration tests. Independent HADES replay, full formal coverage, all-three on-chain enforcement and release authorization remain pending.

The existing Bunker vault design does not implement trustless three-scheme on-chain custody: the configured FN-DSA path is optional, other scheme checks depend on off-chain verification and classical attesters, and a single browser profile is not independent key isolation. Do not use it for real funds.

## 3. Community challenge experiments

On December 22, the CLAWD participant worked through the Solana Quantum Readiness challenge series using a dedicated devnet builder and the official starter kits. The following results are reported from the builder's terminal and leaderboard screenshot; links permit independent inspection. These are distinct workloads, not directly comparable benchmark rows.

| Experiment | Reported result | Evidence scope |
| --- | --- | --- |
| First Vector (challenge 2) | 177,702 CU; rank 6 at 15:37 ET, within top 10 | Leaderboard screenshot at that time; placement can change |
| Quantum Swap (6) | 1,579-byte Falcon-512-authorized swap | [Devnet transaction](https://explorer.solana.com/tx/3dC1WfvVpgZvh236pV3pSLNDAZeXJb16NcFYKrF7TeDUWh9bnxwyfNJYLJHD1meVrbbq3sdHiJxnzWvo4rf6GuVs?cluster=devnet) |
| Airlock (7) | 2,428-byte Falcon-512 + XMSS Smart Account transaction | [Devnet transaction](https://explorer.solana.com/tx/4mcQy7qsZnu3rWuArnKNkfHgc7fNYxcNLhKcBmRiPJBBa8ScwCwuaoffdRGd5DcAQZDaQxai5GHEnFPKvSkTPjZt?cluster=devnet) |
| Crypto Agility (8) | XMSS to ML-DSA-44 rotation: 1,158,233 CU, 2,823 bytes; 3,766-byte proof; vault address unchanged | [Rotation](https://explorer.solana.com/tx/21pbXE8LHmAJSk6ag3YTEqFPCVWwyfLyABmhBsDaosqPxfEdw3LQM95A9SVh84qrC6inTZdN9J86ioyT2zeNR675?cluster=devnet), [proof](https://explorer.solana.com/tx/2BthzkkzTjSTP9Ls1EGQevPvo5BKCoa79rr4nQF4WtUYmFGXDuc5UavSVUVph8TGYmCdeZPwwtr4FyN5Bb27hzB8?cluster=devnet) |
| SPHINCS+ (9) | Six local known-answer stages passed; 7,856-byte SLH-DSA signature; 377,146 CU in simulation | [Verification transaction submitted](https://explorer.solana.com/tx/27KXQ7AxxFFDyAK3NBwBHfWxkzw6R7fZwEemg4EdRXtvfqMwgwjzYNdfVdHsdqF42raA27WohXwoUFDj9ADLNVki?cluster=devnet); CU is simulation, not the official normalized score |
| Q-Day Audit (10) | Nine local authority checks green; one test token minted by the Falcon wallet; 1,149-byte proof | [Mint proof](https://explorer.solana.com/tx/5LXmu9neXLprXtMfm5vhGGvguX5RKLx6qp3a5EmEjVhm25ZT3PgdbY7ZQsCQ3A5ze3goiWZczD4QEQaVWrH1Hb5L?cluster=devnet), [test authority transition](https://explorer.solana.com/tx/4sMYY7wNpzTTfSVwnCLLh6d148xdfuKqkh7DKRgz9zuSkA6ECZEzjLJWWnK51dUwkSiCiiqtQxYBRuFfJbnrksvW?cluster=devnet) |

Official judging and current placements for every board are not independently established in this note. No record here establishes a secure mainnet deployment, a cryptographic certification or production readiness. We avoid comparing simulated verification CU to normalized leaderboard CU without confirming the scoring methodology.

## 4. Privacy and proof scope: Dark Protocol

[Dark Protocol's pinned project documentation](https://github.com/Solizardking/Dark-Protocol/blob/3538189308429e3d39e19aa1378d7d8a6eeba004/README.md) reports a shielded-note pool devnet rehearsal and a source-level deposit-binding result with explicitly stated contracts and target semantics. It is an alpha research project, not a production private bank. The source proof does not certify the deployed SBF artifact or the cryptographic proof system; broader verification and release gates remain open.

This work complements the PQ authority experiments by documenting privacy and accounting as separate research questions. A classical zero-knowledge proof is not evidence of post-quantum confidentiality or signature authorization. No privacy/custody code or transaction workflow is imported here. See also the proposed [Crust SVM research profile](https://github.com/Solizardking/Crust/pull/164).

## 5. Suggested next research milestones

- Build a standards-grounded, offline conformance matrix for each distinct signature parameter set, documenting exact source and evidence scope.
- Separate key commitments, signature validity, authorization decisions and runtime behavior; independently verify each boundary.
- Record reproducible source and artifact provenance, normal workload resource budgets, and independent review results. Compare like-for-like workloads only.
- Study wallet consent, recoverability, independence of key storage, and crypto-agility as explicit design requirements rather than treating a signature primitive as complete custody security.

Related projects: [PQai](https://github.com/Solizardking/pqai), [Solana PQ registry](https://github.com/Solizardking/solana-os-pq), [Crust](https://github.com/Solizardking/Crust), [CLAWD research integration](https://github.com/Solizardking/solana-clawd/pull/87).

## Attribution and license

This contribution summarizes public project documentation and the author's reported test-network results. It does not vendor code, cryptographic test material or private data. Upstream Anthropic material remains under its original MIT/CC0 licensing terms and third-party exceptions. The linked CLAWD projects keep their own applicable licenses; no relicensing is implied. This original note is offered under MIT in the fork, subject to the copyright notices of any referenced material.
