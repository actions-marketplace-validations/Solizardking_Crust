# 12. What the proofs say

Note 000012 has a chapter on proofs against quantum attackers. Ours is more modest. Each design in [Chapter 11](11-designs.md) has an authorization rule, and we prove that the rule does what it should, for every input. We do not prove that any scheme is secure, and the proofs say nothing about any program that runs on Solana.

## How the rules are stated

Each rule is a handful of Crust functions over `u64` and `bool` ([spec/](spec/)). The Crust toolchain translates them to Lean definitions over `Nat` and `Bool`, and each obligation is a Lean statement about those definitions with a proof script. `crust prove` asks Lean 4.36.0 to check each proof and writes a receipt with the hashes of the source, the model, each statement and each proof, and the axioms each theorem uses ([receipts/](receipts/)). `crust verify` re-checks a receipt.

Cryptography enters only as inputs. "The signature verifies" is a boolean `sig_ok`. "The key hashes to the address" is a boolean. A message digest is a number, and "the signed digest is the staged digest" is equality of numbers. So every theorem has the form: *if* the cryptography does its job, *then* the rule allows only what it should. That is the part a program's logic gets wrong most often, and the part no amount of cryptography fixes.

## What is proved

Twenty obligations, all proved; Lean reports that they use only `propext`, `Quot.sound` and `Classical.choice`. The [proof index](lean-index.md) lists each one with its statement.

Most are one-step facts about one call: a spend under the wrong conditions returns `false`. Four are about runs, and need induction:

- **`one_key_authorizes_at_most_once`** (Design B). For every list of spend attempts, valid or not, the number that a vault accepts, starting unspent, is at most one.
- **`stage_executes_at_most_once`** (Design D). The same for executions of a staged authorization, whatever digests the attempts name.
- **`forged_ed25519_updates_never_move_root`** (Design A). For every list of updates authorized by Ed25519 alone, the registry root after the list equals the root before.
- **`fee_conserves_lamports`** (Design C) is not about runs, but it is the one arithmetic invariant: the payer's balance after, plus the fee collected, equals the balance before.

One more is a small piece of cryptographic reasoning: **`forward_hashing_lowers_checksum`** shows, for two digits with `w = 16`, that raising any digit lowers the Winternitz checksum. That is the step that makes forging a one-time signature by hashing forward impossible without inverting the hash.

## What is not proved

- **That the models match code.** No deployed or compiled program is related to these functions. The registry, Blueshift's vault and SIMD-0759 are described in prose, and we wrote our functions from those descriptions.
- **That the schemes are secure.** Unforgeability of ML-DSA, FN-DSA, SLH-DSA and Winternitz, and collision resistance of SHA-256 and Keccak, are assumed.
- **Anything about quantum attackers as such.** The rules hold whatever an attacker computes, because the attacker's power is only in which booleans become true. Whether a quantum attacker can make `sig_ok` true without the key is exactly the unforgeability assumption.
- **Arithmetic bounds.** Crust's `u64` arithmetic traps on overflow; the Lean model uses unbounded `Nat`, a gap that the Crust documentation names. Our only subtraction (`balance − fee`, `15 − d`) is guarded by the obligation's hypotheses.
- **Liveness.** We prove that bad spends are refused and, for Design A, that a registered key can spend. We do not prove that honest users can always act, for instance that a stage cannot be griefed.

## Why bother, then

Because the hardest failures in the designs are not cryptographic. A migration that forgets to refuse Ed25519 after its cutover, a vault that does not close, a stage that can be rewritten after verification, a fee debited before the signer is checked: each would void any signature scheme. These are the properties a reviewer of a real program should ask for, and now they have exact statements that a refinement proof, for a program written in Lean or verified against these functions, could aim at. That refinement is the first open problem in [Chapter 13](13-open-problems.md).

---

[Contents](README.md#contents) · Next: [Lessons and open problems](13-open-problems.md)
