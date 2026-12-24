# svm-000005: What the key registry proves, and what it does not

By 8bit ([Solizardking](https://github.com/Solizardking)).

The [svm-000004 roadmap](../../research/svm-000004-evidence-roadmap/README.md) lists six milestone gates for turning the first three notes' claims into independent evidence. Gate 1, the evidence catalog, is the roadmap's own [evidence index](../../research/svm-000004-evidence-roadmap/evidence-index.json). Gate 2, independent reproduction, needs a reviewer with no author-side access, so it cannot be done from inside this project. This note is gate 3, the specification review, for the claim the other notes lean on hardest: the PQ key registry in [svm-000001](../svm-000001-solana-pq-authorization/README.md). It pins the exact statement scope of that claim — what the model proves, what the deployed program does, and what neither of them says — and it adds one new checked obligation set that states the registry's mutation scope formally.

Every figure below carries one of the four evidence labels defined in [EVIDENCE.md](EVIDENCE.md): **model proof**, **signature conformance**, **executable**, or **author-reported**. Nothing here is audited.

## Claim

The registry's guarantee is a commitment, not an authorization. An Ed25519 authority records a 32-byte root over its post-quantum public keys in a PDA, before it needs them. That is all the program checks. Register, Replace and Remove are authorized by the record owner's Ed25519 key alone; no post-quantum signature is verified at any point, so whoever holds — or forges — the owner's Ed25519 key can replace or remove the record, and the post-quantum keys committed in it play no part in that decision. The evidence index already scopes the registry entry this way ("Commitment registry, not signature enforcement or custody"); this note makes the same scope a proved statement about the model, and lists the assumptions the stronger readings would need.

## The scope, proved in Crust

[`spec/registry_scope.crust`](spec/registry_scope.crust) states the registry's mutation rule as a model — mutation is authorized exactly when the signer is the record owner, with post-quantum validity as an input the rule never consults — and Lean proves three obligations:

- `owner_needs_no_pq_proof`: the owner can mutate with no PQ proof at all.
- `pq_proof_alone_never_mutates`: a PQ proof without the owner's key authorizes nothing.
- `pq_validity_is_irrelevant`: the authorization outcome is the same for every value of the PQ-validity input.

```
$ ./crust prove spec/registry_scope.crust --out receipts/registry_scope.receipt.json
owner_needs_no_pq_proof: proved via lean-local
pq_proof_alone_never_mutates: proved via lean-local
pq_validity_is_irrelevant: proved via lean-local
VERIFIED: 3/3 obligations proved (model-level)
$ ./crust verify receipts/registry_scope.receipt.json
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
```

Together these are the formal content of "the registry has no update lock". They are a model proof about the rule. They say nothing about the compiled program; the correspondence between this rule and the deployed program's instruction handlers is a separate claim, listed under *still needs review* below.

## What is established, and what still needs review

| Established | How far it goes |
|-|-|
| The registry stores public-key commitments on mainnet, and mutations use Ed25519 | Executable record in [svm-000001](../svm-000001-solana-pq-authorization/EVIDENCE.md): mainnet program `4Qsunqiug2kSojoMWPPtnfShe7U3M3KiWmnBWPBrDkig`; the index entry's scope is "Commitment registry, not signature enforcement or custody" |
| A Lean model of the registry (register, replace, remove) has 25 theorems: signer and PDA required, only the owner's record changes, lamports conserved, remove refunds exactly the deposit | Model proof, per svm-000001. A model of the registry, not a proof about the deployed ELF |
| The mutation rule's scope — owner key alone, PQ material irrelevant — is the rule the model above assumes | Model proof: this note's spec, three obligations, [`receipts/registry_scope.receipt.json`](receipts/registry_scope.receipt.json); see EVIDENCE.md |
| The registry's scheme table is versioned, and the two "Falcon-512" formats are different schemes | svm-000001, "Two Falcon formats": registry id `0x0201` is `falcon-round3`; bunker-mode and the Clawd registry's `0x0001` are `fn-dsa-draft-0.4.0`. Keys are never converted between them |

| Still needs review | Why it is open |
|-|-|
| That the deployed program implements exactly this mutation rule, with no other path that writes a record | Nothing in the model evidence inspects the ELF. A reviewer starts from the program source and its build provenance (svm-000001 records the mainnet bytes as matching one build), not from these proofs |
| The scheme set the deployed binary accepts | The ML-DSA-65 id `0x0021` exists in the registry's source and in its Lean model ([solana-os-pq PR #37](https://github.com/Solizardking/solana-os-pq/pull/37)) but not in the deployed mainnet program; it arrives only through a Squads-approved program upgrade, which has not happened. A bunker root whose first slot is ML-DSA-65 is therefore refused by the deployed program today |
| Any update-lock property | There is none to review: the scope above is the whole story. A design that wants PQ-gated mutation needs a different program — compare the vault in [svm-000003](../svm-000003-pq-key-vault/README.md), which checks an FN-DSA signature on chain before funds move |
| Independent reproduction of any figure here | Roadmap gate 2. Every entry in the evidence index is still marked pending independent review, this note's included |

Until the second table is empty, treat this as research.

## What is trusted

- Ed25519 itself, and the secrecy of the record owner's key. The registry inherits both, completely: nothing post-quantum stands between an attacker with that key and a replaced record.
- The Lean kernel and the Crust toolchain that produced the receipts, as in svm-000001 and svm-000003.
- The source-to-binary provenance recorded in svm-000001 for the deployed program. This note re-states it; it does not re-verify it.

## What this note is not

- Not a claim that registered keys are usable. Registering a commitment does not give Solana a PQ verifier; fee payers stay Ed25519 until SIMD-0759-class v2 transactions reach mainnet (svm-000001, point 2).
- Not a migration path. It scopes one component's guarantee so that designs built on it — bunker-mode's root anchoring among them — inherit the right assumption: the anchor is exactly as strong as the Ed25519 key that wrote it.
- Not quantum readiness. The roadmap's closing line stands: do not move real funds or claim quantum readiness on the strength of this evidence.

## Check it

```
./check.sh          # crust check + Lean proof of the spec, receipt re-verify, note-structure scan
```

[EVIDENCE.md](EVIDENCE.md) lists every figure with its label and source.
