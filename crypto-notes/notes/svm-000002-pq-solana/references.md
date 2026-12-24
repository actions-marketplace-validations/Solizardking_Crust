# References

Opened on 22 December 2026 unless noted. Solana documents change; where a commit or version is given, it is the one read.

## Solana protocol and proposals

- Anza (M. Resnick, S. Kim), *Securing Solana Against a Powerful Quantum Adversary*, 2026-04-27. https://www.anza.xyz/blog/securing-solana-against-a-powerful-quantum-adversary
- Anza (Q. Kniep, K. Sliwinski, R. Wattenhofer), *Quantumglow: Will Solana's Performance Survive Quantum Computing?*, 2026-07-30. https://www.anza.xyz/blog/quantumglow-will-solana%E2%80%99s-performance-survive-quantum-computing
- Solana Foundation, *Solana Accelerates Post-Quantum to February, Including Consensus*, December 2026. https://solana.com/news/solana-accelerates-post-quantum-roadmap-to-february-including-consensus
- Solana Foundation, *Post-Quantum Transaction Signing* (SIMD-0759), December 2026. https://solana.com/upgrades/post-quantum-transaction-signing
- SIMD-0759, *Typed transaction signers*, merged 2026-12-17. https://github.com/solana-foundation/solana-improvement-documents/blob/main/proposals/0759-typed-transaction-signers.md
- SIMD-0772, *Post-Quantum Consensus Safety*, draft, commit 355a461. https://github.com/solana-foundation/solana-improvement-documents/blob/355a4619131b03f0960883db713b839f103fca63/proposals/0772-post-quantum-consensus-safety.md
- SIMD-0579, *Keccak-p1600 syscall*, merged 2026-11-27, and the draft implementation anza-xyz/agave#17382. https://github.com/solana-foundation/solana-improvement-documents/pull/579
- SIMD-0742, *Increase txv1 size limit*. https://github.com/solana-foundation/solana-improvement-documents/blob/main/proposals/0742-increase-txv1-size-limit.md
- SIMD-0296 and SIMD-0385, larger transactions and the v1 format; *Larger Transaction Sizes*, updated September 2026. https://solana.com/upgrades/larger-transaction-sizes
- Solana docs: *Program-derived addresses*, *Precompiled Programs*, *Syscall Reference*, *Core Programs*. https://solana.com/docs/core/pda, https://solana.com/docs/core/programs/precompiles, https://solana.com/developers/docs/core/programs/syscall-reference
- Agave docs, *ZK ElGamal Proof Program*. https://docs.anza.xyz/runtime/zk-elgamal-proof
- Agave v3.1.8, `program-runtime/src/execution_budget.rs` and `syscalls/src/lib.rs`. https://github.com/anza-xyz/agave/tree/v3.1.8
- Solana Foundation specs, shred format. https://github.com/solana-foundation/specs/blob/main/p2p/shred.md; Solana protocol specification, chapter 9. https://bw-solana.github.io/solana-protocol-spec/09-shreds-erasure-coding-and-block-reconstruction.html

## Programs and libraries

- solana-program/pq-key-registry, README and docs/PROTOCOL.md (status: demo). https://github.com/solana-program/pq-key-registry
- anza-xyz/cryptography PR #10, seed-knowledge migration prototype. https://github.com/anza-xyz/cryptography/pull/10
- blueshift-gg/solana-winternitz-vault. https://github.com/blueshift-gg/solana-winternitz-vault
- blueshift-gg/solana-falcon512. https://github.com/blueshift-gg/solana-falcon512
- Lightprotocol/groth16-solana. https://github.com/Lightprotocol/groth16-solana
- Altitude (Squads), *Introducing the Altitude Asset Defense Framework*, December 2026. https://altitude.xyz/blog/asset-defense-framework

## This author's work

- aeyakovenko/lean-svm PR #37, certified Falcon-512 and FN-DSA-512 verifiers, closed unmerged. https://github.com/aeyakovenko/lean-svm/pull/37
- Solizardking/bunker-mode, MEASUREMENTS.md (2026-12-04). https://github.com/Solizardking/bunker-mode
- Solizardking/Dark-Protocol: dark-protocol/docs/POSEIDON-COST.md, W5-REHEARSAL.md; research/quantum. https://github.com/Solizardking/Dark-Protocol
- Solizardking/solana-os-pq, pqai, clawd-chain-sdk, clawd-wallet, Crust. https://github.com/Solizardking
- svm-000001, *Post-quantum authorization on Solana*. [../svm-000001-solana-pq-authorization/README.md](../svm-000001-solana-pq-authorization/README.md)

## Cryptography

- NIST FIPS 203 (ML-KEM), FIPS 204 (ML-DSA), FIPS 205 (SLH-DSA). https://csrc.nist.gov/pubs/fips/204/final, https://csrc.nist.gov/pubs/fips/205/final
- RFC 8032, Ed25519.
- P. Shor, *Algorithms for quantum computation*, 1994. https://arxiv.org/abs/quant-ph/9508027
- Note 000012, *Exploring post-quantum cryptography through Zcash*. [../000012-pq-zcash/README.md](../000012-pq-zcash/README.md)
