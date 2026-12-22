# PQ stack: questions for an independent reviewer

Status: **no independent review has been done.** The reviewer must be someone who did not
write the code or its evidence. Records stay `local_checked` until then; only the reviewer's
own signed-off result can make one `independently_reviewed`.

Start from [`evidence/records/pq-registry-gate.json`](../evidence/records/pq-registry-gate.json)
(svm-000003, the gate that reads the registry), then
[`evidence/records/pq-stack-link.json`](../evidence/records/pq-stack-link.json) and the older note's [`SOUNDNESS.md`](../examples/crypto-notes/svm-hybrid-pq-authorization/SOUNDNESS.md).

## Assumptions

1. Is [`verifier/src/lib.rs`](../examples/pq-registry-gate/verifier/src/lib.rs) right about the digest, the key, the opening proof and who may write a verdict? Is `solana-ml-dsa` 0.1.0 a sound FIPS 204 verifier in sBPF?
2. Do A1 and A2 hold for the exact message bytes, and for one FIPS 204 parameter set and context string?
3. Is the sBPF and Clock model behind the Z3 result faithful for this program?

## Authorization boundaries

4. After the cutover the gate accepts a PQ verdict without an Ed25519 signature. Is that right for every consumer? The svm-000003 cutover is a constant in the program: who may deploy another gate, and how would callers notice?
5. svm-000003 enforces the intent's last slot but not its nonce. Which layer must consume the nonce, and what breaks if it does not?
6. svm-000003 checks the record's owner, tag, version and authority but not its PDA, because only the registry can write accounts it owns. Is that argument complete?
7. The registry can be changed by its Ed25519 authority, so the gate ignores keys set at or after the cutover. What if Ed25519 falls before it? Is losing key rotation, and lockout by removal, acceptable?
8. Upgradeable programs: which claims survive an upgrade of the registry or the verifier?

## Key isolation

9. Are all keys and program ids in the fixtures unusable outside tests, and can a build with them be deployed by accident?
10. Does any script, workflow or agent path reach a real key, or sign, send or deploy?

## Rules

Read-only on every public network. Synthetic keys only. No one will ask for a key or seed
phrase. Report a vulnerability privately to the owner first. Say what was not covered.
