# Proof index

Every obligation of this note, by design. Each is a Lean 4.36.0 theorem about the Lean model that `crust prove` generates from the spec, checked by Lean's kernel. The receipt records the hashes of the source, the model, each statement and each proof, and the axioms each theorem uses. None uses an axiom beyond `propext`, `Quot.sound` and `Classical.choice`; none uses `sorry`, `admit` or `native_decide`.

Every theorem is about a *model*: short functions over `Nat` and `Bool` that state an authorization rule. Cryptographic checks are inputs (booleans and digests). See [Chapter 12](12-proofs.md) and [SOUNDNESS.md](SOUNDNESS.md) for what that leaves out.

## A. Committed-key accounts

Spec [`spec/registry_cutover.crust`](spec/registry_cutover.crust), receipt [`receipts/registry_cutover.receipt.json`](receipts/registry_cutover.receipt.json): 5 of 5 proved, verdict `proved`, source sha256 `cd547d5d27dd045a…`.

| Obligation | Statement | Axioms |
|-|-|-|
| `no_classical_only_spend_after_cutover` | `∀ (s c : Nat) (e r h : Bool) (t : Nat), c ≤ s → spend_ok s c e false r h t = false` | propext |
| `key_outside_root_rejected` | `∀ (s c : Nat) (e p h : Bool) (t : Nat), c ≤ s → spend_ok s c e p false h t = false` | propext |
| `root_set_after_cutover_rejected` | `∀ (s c : Nat) (e p r h : Bool) (t : Nat), c ≤ s → c ≤ t → spend_ok s c e p r h t = false` | propext |
| `registered_key_spends_without_ed25519` | `∀ (s c t : Nat), c ≤ s → t < c → spend_ok s c false true true true t = true` | propext |
| `forged_ed25519_updates_never_move_root` | `∀ (ups : List (Nat × Bool)) (root : Nat), ups.foldl (fun (r : Nat) (u : Nat × Bool) => apply_update r u.1 u.2 false) root = root` | propext, Quot.sound |

## B. One-time hash vaults

Spec [`spec/wots_vault.crust`](spec/wots_vault.crust), receipt [`receipts/wots_vault.receipt.json`](receipts/wots_vault.receipt.json): 4 of 4 proved, verdict `proved`, source sha256 `ee587f52e00c7f50…`.

| Obligation | Statement | Axioms |
|-|-|-|
| `forward_hashing_lowers_checksum` | `∀ (d0 d1 e0 e1 : Nat), d0 ≤ e0 → e0 ≤ 15 → d1 ≤ e1 → e1 ≤ 15 → (d0 < e0 ∨ d1 < e1) → csum2 e0 e1 < csum2 d0 d1` | propext, Quot.sound |
| `spent_vault_rejects` | `∀ (s b : Bool), vault_accept true s b = false` | propext |
| `unbound_message_rejected` | `∀ (sp s : Bool), vault_accept sp s false = false` | propext |
| `one_key_authorizes_at_most_once` | `∀ (sigs : List (Bool × Bool)), (sigs.foldl (fun (st : Bool × Nat) (x : Bool × Bool) => (next_spent st.1 (vault_accept st.1 x.1 x.2), st.2 + (if vault_accept st.1 x.1 x.2 = true then 1 else 0))) (false, 0)).2 ≤ 1` | propext, Quot.sound |

## C. Typed-signer accounts

Spec [`spec/typed_fee_payer.crust`](spec/typed_fee_payer.crust), receipt [`receipts/typed_fee_payer.receipt.json`](receipts/typed_fee_payer.receipt.json): 6 of 6 proved, verdict `proved`, source sha256 `8cf25dcc8c71a582…`.

| Obligation | Statement | Axioms |
|-|-|-|
| `ed25519_cannot_sign_for_pq_address` | `∀ (v k c : Bool), signer_ok 1 0 v k c = false` | propext, Classical.choice, Quot.sound |
| `key_must_hash_to_address` | `∀ (s : Nat) (v c : Bool), signer_ok 1 s v false c = false` | propext, Classical.choice, Quot.sound |
| `no_cross_address_replay` | `∀ (s : Nat) (v k : Bool), signer_ok 1 s v k false = false` | propext, Classical.choice, Quot.sound |
| `unknown_kind_rejected` | `∀ (kd s : Nat) (v k c : Bool), 2 ≤ kd → signer_ok kd s v k c = false` | propext, Classical.choice, Quot.sound |
| `no_fee_without_authorization` | `∀ (b f : Nat), payer_after b f false = b ∧ collected b f false = 0` | propext |
| `fee_conserves_lamports` | `∀ (b f : Nat) (ok : Bool), payer_after b f ok + collected b f ok = b` | propext |

## D. Staged verification

Spec [`spec/staged_verify.crust`](spec/staged_verify.crust), receipt [`receipts/staged_verify.receipt.json`](receipts/staged_verify.receipt.json): 5 of 5 proved, verdict `proved`, source sha256 `3f176b3d17c1156d…`.

| Obligation | Statement | Axioms |
|-|-|-|
| `mismatched_digest_never_executes` | `∀ (d m k n : Nat) (v u : Bool), d ≠ m → execute_ok d m k n v u = false` | propext, Classical.choice, Quot.sound |
| `incomplete_stage_never_executes` | `∀ (d m k n : Nat) (v u : Bool), k < n → execute_ok d m k n v u = false` | propext, Classical.choice, Quot.sound |
| `executed_message_is_the_signed_one` | `∀ (sd d m k n : Nat) (s : Bool), execute_ok d m k n (verify_step sd d s k n) false = true → m = sd` | propext, Classical.choice, Quot.sound |
| `write_after_verify_blocks_execution` | `∀ (d m k n : Nat) (v u : Bool), execute_ok d m k n (after_write v) u = false` | propext |
| `stage_executes_at_most_once` | `∀ (runs : List (Nat × Bool)) (d k n : Nat), (runs.foldl (fun (st : Bool × Nat) (x : Nat × Bool) => (next_consumed st.1 (execute_ok d x.1 k n x.2 st.1), st.2 + (if execute_ok d x.1 k n x.2 st.1 = true then 1 else 0))) (false, 0)).2 ≤ 1` | propext, Classical.choice, Quot.sound |
