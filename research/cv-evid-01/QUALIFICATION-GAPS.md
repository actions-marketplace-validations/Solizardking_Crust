# CV-EVID-01 qualification gaps and decision

This file consolidates the unresolved gates visible in the pinned CV-15/CV-16 records. It is not a proposal to expand the CV-EVID-01 bounty into implementation work; the assigned deliverable is the documentation/evidence review.

## Blocking gaps

| Gate | Current evidence | Still required before a stronger claim | Current disposition |
|---|---|---|---|
| Complete runtime instruction coverage | CV-16 implements 111/113 forms accepted by solana-sbpf 0.27.0 for one-segment SBPF v3. | Implement/review the two call forms, syscall handling, cross-program calls, supported loaders and other file versions; qualify stack, heap and read-only data. | **Open / not qualified.** |
| Runtime behavior and fault semantics | Bounded ordinary arithmetic/branch/byte-order comparisons; selected failure paths return Unsupported. | Qualify division-by-zero behavior, memory faults, compute exhaustion, full VM memory semantics and ordinary syscall/CPI behavior against pinned reference behavior. | **Open / partially unsupported.** |
| Transaction ingress and signatures | CV-15 has bounded signed legacy fixtures; CV-16 ordinary receipt explicitly says signatures_checked=false. | Independently qualify signature verification, versioned transactions, address lookup tables, compute-budget, nonce, precompile, fee/rent and replay semantics. | **Open / incomplete.** |
| Independent runtime-owned state | CV-15 uses a supplied initial reference snapshot and independently derives selected subsequent fixture state/records. | Build complete runtime-owned state independently from a fixed starting state; compare all runtime accounts/fields, sysvars, builtin accounts, epochs, rewards and state transitions. | **Open / incomplete.** |
| Complete bank-hash parity | CV-15 includes reference-input outer hashes and snapshot-derived hashes; independent_full_bank_hash_parity=false. | Independently initialize and execute complete state, derive complete reference-equivalent commitments from candidate state, and compare at each checkpoint under pinned features/config. | **Open / not established.** |
| Storage and recovery | Clean-process checkpoint continuation is reported; atomic publication is reported on Linux ARM64 only. | Independently test durable ledger/account storage, abrupt process termination, interrupted writes, restart and consistency on each claimed platform. | **Open / incomplete.** |
| Platform coverage | CV-15 aggregate fixtures are owner-reported on macOS and Linux ARM64. The final CV-16 receipt is Linux x86-64; prior macOS/Linux ARM64 data covers only narrower bitwise/shift slices. | Independently reproduce the exact final CV-16 head and receipt on the additional claimed platforms, with matching pins, toolchains and retained outputs. | **Open / final cross-platform parity absent.** |
| Consensus protocol and fork choice | The pinned files say consensus is not implemented/qualified. | Document reference safety/liveness requirements; obtain independent protocol review; test agreement, fork choice and recovery in an isolated private cluster with disposable identities. | **Not started / not qualified.** |
| Public devnet/mainnet operation and voting | Observer research is read-only; receipts explicitly set voting false. | Separate operational/security review, owner go/no-go, non-voting devnet synchronization and a separate explicit authorization for any vote/mainnet decision. | **NO-GO.** |
| Independent review, DCO and CI | Owner reviewed receipt arithmetic on #1100; no GitHub review submission was found on the three stacked research PRs. Their heads are drafts; upstream stack has no Signed-off-by trailers; hosted checks are unqualified. | Obtain independent reviewer sign-off, provide DCO-signed commits for the implementation PRs, and resolve CI with recorded steps/logs. | **Open.** |

## Important interpretation limits

- **111/113 is not 98.23% of Solana.** It is the fraction of opcode forms accepted by one pinned SBPF v3 verifier release that the local interpreter says it can execute. Runtime facilities beyond those instructions remain unsupported.
- **51/51 CV-15 bank-hash matches are bounded.** They are aggregated across three fixtures that start from a reference-supplied snapshot; this is not independent genesis or complete validator bank-hash qualification.
- **Checkpoint continuation is not crash recovery.** Clean-process restoration and atomic file publication do not prove power-loss safety, database durability or recovery under abrupt interruption.
- **Verifier parity is not execution parity.** The 163,718-program verifier check compares accept/refuse decisions, not execution outcomes or call resolution.
- **Receipt arithmetic is not an experiment rerun.** This CV-EVID-01 review independently recomputed counts from source and JSON but did not run Agave or the SBPF verifier.

## Overall decision

The current state remains **NO-GO for validator qualification, devnet voting and mainnet**. The evidence can be accurately described as bounded local research with explicit unsupported areas and author/owner-reported results. Any future readiness claim must be gated on the missing runtime, bank state, storage/recovery, protocol, platform and independent-review evidence above.
