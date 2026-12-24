# Four different things: commitment, possession, signature, finality

Milestone 2. These four notions are easy to blur together in post-quantum discussions. This note keeps them separate. Each one answers a different question, and none of the first three is a consensus finality assertion.

| # | Notion | Question it answers | Where it appears in SIMD 0772 (pinned `22a89cb`) | What it does **not** establish |
|-|-|-|-|-|
| 1 | **Key commitment** | "Has some record stored this public key, or a hash of it?" | The registration PDA stores the ML-DSA-44 public key (`PQF1` + key). Separately, the CLAWD PQ key registry stores a commitment (a Merkle root) to PQ public keys. | That anyone holds the matching signing key; that any signature is valid; anything about consensus. |
| 2 | **Proof of possession** | "Did the holder of the signing key sign a binding message for this record?" | Registration and rotation require an ML-DSA-44 signature with context `ALPENGLOW_PQ_POP` over `vote_account_pubkey \|\| ml_dsa_44_pubkey`. | That the key later signed any vote; that the account is admitted; anything about finality. |
| 3 | **Valid signature** | "Does this signature verify under the recorded key for this exact message and context?" | A post-quantum finalization vote is a pure ML-DSA-44 signature with context `ALPENGLOW_PQF` over `slot \|\| block_id`. | That enough weighted signers voted; that the signers are admitted in both epochs; that earlier epochs had direct proofs. |
| 4 | **Consensus finality assertion** | "Do the protocol's weighted rules, including epoch continuity, support reporting this block as post-quantum finalized?" | A direct post-quantum proof needs `S` to reach 60% of admitted stake in both `E` and `E + 1`; a directly post-quantum finalized block also needs a verified direct proof in every earlier epoch since activation. | Liveness, transaction authorization on the finalized chain, or any property of a live network. The proposal itself says it addresses finality safety only. |

The dependency runs one way: a finality assertion in the proposal's sense relies on valid signatures, which rely on recorded keys, which in SIMD 0772 are registered with a proof of possession. None of the earlier steps implies the later ones.

## The CLAWD PQ key registry

The CLAWD PQ key registry stores commitments: an Ed25519 authority records a root over its post-quantum public keys ([svm-000005](../../notes/svm-000005-registry-scope/README.md) proves, for its model, that mutation is authorized by the owner's Ed25519 key alone). **The registry stores commitments and is not a consensus validator or a finality implementation.** A registry record is a notion-1 item. It does not check SIMD 0772 proofs of possession, does not verify finalization votes, does not weigh stake, and does not track epochs. This draft makes no claim that the registry is connected to SIMD 0772 in any deployed system.

## In the model

`finality_assertion_supported(commitmentRecorded, popVerified, signatureValid, thresholdsMet)` in [model/pq_finality_evidence.crust](model/pq_finality_evidence.crust) takes all four inputs as **given booleans** and returns true only when all four are true. It is a bookkeeping predicate that keeps the four inputs apart. It verifies nothing.

| Case | Inputs (commitment, possession, signature, thresholds) | Result |
|-|-|-|
| FN-01 | commitment only | false |
| FN-02 | commitment + possession | false |
| FN-03 | commitment + possession + valid signatures, thresholds not met | false |
| FN-04 | thresholds met as arithmetic only | false |
| FN-05 | all four | true (a model predicate, not a consensus result) |

Proved in [spec/pq_finality_model.crust](spec/pq_finality_model.crust): `commitment_alone_is_not_finality`, `signatures_without_thresholds_are_not_finality`, `all_four_conditions_support_assertion`.
