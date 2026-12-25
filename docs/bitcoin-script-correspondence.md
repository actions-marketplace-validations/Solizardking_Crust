# Bitcoin Script correspondence spec: Crust spending policies to Script stack semantics

Status: model-level specification only. **No Bitcoin Script compiler target
exists.** Nothing in this document is implemented as a supported target,
deployed, or verified on any network. This spec states what a future
implementation would have to do, and the regtest gates it would have to pass,
before anyone may call it working. It is the follow-up to the acceptance plan
in [bitcoin-script-target.md](bitcoin-script-target.md) (PR #344): that plan's
gate 2 asks for semantic correspondence from source to script bytes, and this
document is where that correspondence is written down, construct by construct
and opcode by opcode.

Claim ceiling, stated once and applying to every line below:

- This is a specification of a mapping between two models: the Crust
  spending-policy model and a model of the Bitcoin Script stack machine for
  version 0 witness scripts (P2WSH). It is not a proof about any compiler,
  because there is no compiler target to be correct yet.
- A draft PR (#342) contains a research prototype that compiles a policy
  language to P2WSH scripts, models the opcodes it uses in Lean, and compares
  the model against Bitcoin Core on regtest. That prototype is evidence about
  the prototype. It does not discharge the gates in this document: every gate
  below is written against a future supported target, and every gate is
  marked NOT YET RUN until a run is recorded against the gate as written
  here, with toolchain, source and artifact hashes.
- Nothing here is an audit, a wallet-readiness statement, or permission to
  hold real coins. Test identities on regtest only, no value outside the
  sandbox, per the acceptance plan's gate 5.

## Scope

In scope: the spending-policy constructs named by the acceptance plan's R0
scenario (owner plus delayed recovery) and by the policy vocabulary the #342
prototype already uses, since the spec must align with the gates that work
already names instead of contradicting it:

- named role keys (compressed public keys, supplied as public keys only);
- a spend way authorized by one key;
- a spend way authorized by a threshold of keys (`m of n`);
- a spend way gated by a relative delay in blocks;
- a policy as a disjunction of spend ways (any one way is enough);
- fail-closed behaviour for anything outside those constructs.

Out of scope, and therefore not mapped below: hash locks, absolute
locktimes (`OP_CHECKLOCKTIMEVERIFY`), Taproot / Schnorr / key-path and
script-path spends, Miniscript as an intermediate language, covenants,
output-value or destination constraints, fees, and any stateful program
syntax. A Bitcoin script only decides whether a coin may be spent; it has no
storage to update, so stateful Crust programs are not candidates for this
mapping at all. Whether any out-of-scope item enters scope is an open
question for the owner (see Open questions), not a decision of this spec.

## Notation

Stacks are written bottom-to-top, left to right, with the top of the stack
rightmost: `[a, b]` means `b` is on top. `sig` is a DER signature plus its
one-byte sighash flag, as `OP_CHECKSIG` consumes it. `pubkey` is a 33-byte
compressed public key. `⟨x⟩` is the canonical Script encoding of the small
integer or byte string `x` as a stack item. A script "accepts" when execution
finishes without failure and leaves exactly one stack item, and that item is
truthy under Bitcoin's rule (not all zero bytes, and not negative zero).

The witness for a P2WSH spend is the stack the script starts with, in the
same bottom-to-top order, followed during evaluation by the witness script
itself being pushed by the interpreter mechanics; the rows below describe the
stack at the point the witness script's own opcodes begin, i.e. the witness
items with the script not counted.

## Correspondence table

Eight constructs. Each row gives the Script fragment the construct would
require and the stack state before and after that fragment executes, assuming
the enclosing fragments have run as their own rows describe.

| # | Crust policy construct | Script fragment (opcodes in execution order) | Stack before | Stack after |
| --- | --- | --- | --- | --- |
| C1 | `key k;` — a named role key, bound to a compressed public key supplied out of band | Data push of the 33-byte key at the point of use: `0x21 <33-byte pubkey>` (a direct push, length byte 33). No opcode exists at declaration time; the binding is a compile-time substitution and the key only ever appears as this push. | `[..., ]` (unchanged context) | `[..., pubkey_k]` when the push executes |
| C2 | `signed by k;` — one named key authorizes this way | `<pubkey_k> OP_CHECKSIG` | `[..., sig_k]` | `[..., 1]` if `sig_k` is a valid signature by `k` for this spend, else `[..., ⟨⟩]` (empty item, false). Execution continues either way; falsity is only decided by the final-stack rule. |
| C3 | `signed by m of (k1, ..., kn);` — threshold authorization, `1 ≤ m ≤ n ≤ 15`, signatures supplied in the order the keys are listed | `⟨m⟩ <pubkey_k1> ... <pubkey_kn> ⟨n⟩ OP_CHECKMULTISIG` | `[..., ⟨⟩, sig_1, ..., sig_m]` — note the leading empty item: `OP_CHECKMULTISIG` pops one more item than it uses (the historical off-by-one), and since BIP 147 that extra item must be empty or the spend fails. | `[..., 1]` if at least `m` of the listed keys signed, matched in list order, else `[..., ⟨⟩]`. |
| C4 | `after N blocks;` — this way requires the coin to be at least `N` blocks old, `1 ≤ N ≤ 65535`, measured from confirmation of the coin being spent (BIP 68 relative locktime, enforced via BIP 112; age in block-height units, not the BIP 68 time-based unit) | `⟨N⟩ OP_CHECKSEQUENCEVERIFY OP_DROP`, placed before the authorization fragment of the same way | `[..., x]` for whatever `x` the enclosing context holds (often the empty stack or a branch selector; see C5) | `[..., x]` — `OP_CHECKSEQUENCEVERIFY` leaves its operand on the stack, so `OP_DROP` restores the prior state. Execution fails (whole spend invalid) unless: the spending transaction's version is at least 2, its input sequence does not disable relative locktime (bit 31 clear), the sequence's unit bit (bit 22) matches the operand's (both block-height), and the sequence value is at least `N`. |
| C5 | A policy with ways `w1 ... wk` (`1 ≤ k ≤ 8`): any one way authorizes the spend | For `k = 1`: just the fragment(s) of the single way. For `k > 1`: `OP_IF <way w1 fragment> OP_ELSE <remainder for w2 ... wk> OP_ENDIF`, nested so each `OP_ELSE` level holds the next remainder and the innermost level is the last way's fragment with no surrounding conditional. The witness carries one selector item per conditional level: a truthy item selects that level's way, an empty item defers to the next. | `[..., witness items of the selected way, sel_1, ..., sel_{k-1}]`, selectors on top in nesting order | `[..., 1]` if the selected way's fragment ends in a true result, else `[..., ⟨⟩]`. Non-selected branches are stepped over, not executed: their opcodes must still parse, and push data in them is not interpreted as signatures or keys. A witness with too few items, or selectors left over, fails the final-stack rule. |
| C6 | A way combining a delay and an authorization (`after N blocks;` together with `signed by ...;` in the same way) | Concatenation, delay first: `⟨N⟩ OP_CHECKSEQUENCEVERIFY OP_DROP <authorization fragment from C2 or C3>` | `[..., witness items of the authorization]` | `[..., 1]` only if both the delay condition of C4 holds and the authorization result is true; the delay fragment is stack-neutral, so the authorization fragment sees exactly its own row's "stack before". |
| C7 | Fail closed: any condition, key, or construct not in C1–C6 | No fragment. There is no default branch, no catch-all `OP_1`, and no way whose fragment is empty or constant-true. A policy that cannot be expressed with C1–C6 in full must be rejected at specification time, not approximated. | n/a | n/a — an unmapped construct produces no script, never a weaker script. |
| C8 | Policy-level bounds: at most 8 ways, at most 15 keys per way, delay at most 65535 blocks, compiled witness script at most 3,600 bytes and at most 201 opcodes counted the way consensus counts them (opcodes above `OP_16`, plus each key of an `OP_CHECKMULTISIG`) | No single fragment; these are acceptance conditions on the whole compiled artifact, checked before any gate run. A policy outside the bounds is rejected, as in C7. | n/a | n/a |

Two consequences of the table worth stating explicitly, because they are the
points where a naive mapping would silently change the policy's meaning:

- **Delays restart.** A relative delay (C4) is measured from the confirmation
  of the coin actually being spent. Moving a coin to the same script starts
  the wait again. The source semantics must say this, per the acceptance
  plan's gate 1; a policy author who reads `after N blocks` as "N blocks
  after the policy was created" is reading a different policy.
- **Block delays are not wall-clock promises.** BIP 68 block-height units
  count blocks, and block arrival is not a clock. Any policy written in days
  (the acceptance plan's 90-day example) needs its own explicit review of
  that conversion; this spec maps block counts only.

## Per-opcode regtest acceptance gates

One gate per opcode the table uses, plus one for the P2WSH wrapper itself.
Each gate is a concrete transaction shape on an isolated Bitcoin Core regtest
(disposable keys, no peers, no value outside the sandbox) that a future
implementation must produce and record. "Must validate" means Bitcoin Core
accepts the spending transaction into the regtest chain; "must fail" means
Core rejects the spend (consensus or standardness failure of the script
execution, not a mere mempool policy difference — the recording must say
which). **Every gate below is NOT YET RUN** against a supported Crust Bitcoin
target, because no such target exists. The #342 prototype's Core comparisons
are prior evidence that these shapes are testable; they are not recordings
against these gates.

| Gate | Opcode / mechanism | Regtest shape that must validate | Regtest shape that must fail | Status |
| --- | --- | --- | --- | --- |
| G-PUSH | Data pushes, including `OP_1`–`OP_16` small-integer encodings and direct pushes of 33-byte keys and of the delay operand | A C2 spend whose witness script is exactly the table's fragment, spent with a valid signature | The same script with the pushed key replaced by a different valid key's bytes, spent with the original key's signature | NOT YET RUN |
| G-IF | `OP_IF` (0x63) | A two-way (C5) spend selecting the first way with a truthy selector and that way's valid witness items | The same spend with the selector present but the selected way's witness items missing (stack underflow / false result), and a spend whose witness omits the selector entirely | NOT YET RUN |
| G-ELSE | `OP_ELSE` (0x67) | A two-way spend selecting the second way with an empty selector and the second way's valid witness items | A spend with a truthy selector but the second way's witness items (the first way must not accept them), and a spend with an empty selector but the first way's items | NOT YET RUN |
| G-ENDIF | `OP_ENDIF` (0x68) | Any multi-way spend from C5 validating end-to-end, with balanced conditionals at every nesting level up to 8 ways | A compiled artifact with an unbalanced conditional must be impossible to produce; a hand-mutated script with one `OP_ENDIF` removed must fail to execute | NOT YET RUN |
| G-DROP | `OP_DROP` (0x75) | A C6 spend (delay plus authorization) validating, which is only possible if the delay operand left by `OP_CHECKSEQUENCEVERIFY` is removed before the authorization fragment runs | The same script hand-mutated to omit `OP_DROP` must fail the final-stack rule (two items left, or the authorization fragment consuming the wrong item) | NOT YET RUN |
| G-CHECKSIG | `OP_CHECKSIG` (0xAC) | A C2 spend with a valid signature by the named key for that exact transaction | The same spend with (a) a signature by a different key, (b) a signature over a modified transaction (any sighash-relevant change), and (c) an empty signature item: all three must leave a false result and fail the spend | NOT YET RUN |
| G-CHECKMULTISIG | `OP_CHECKMULTISIG` (0xAE) | A C3 spend, `m of n` with `1 < m < n`, carrying exactly `m` valid signatures in key-list order plus the leading empty dummy item | Each of: (a) `m − 1` signatures, (b) `m` signatures in the wrong order, (c) a non-empty dummy item (BIP 147), (d) `m` signatures of which one is by a key not in the list — all must fail | NOT YET RUN |
| G-CSV | `OP_CHECKSEQUENCEVERIFY` (0xB2), with BIP 68 / BIP 113 semantics | A C4/C6 spend where the input sequence claims exactly `N` blocks and the coin has at least `N` confirmations: must validate at `N` | Each of: (a) the same spend attempted at `N − 1` confirmations, (b) a sequence claiming fewer than `N` blocks, (c) a sequence with the disable bit (bit 31) set, (d) a sequence using the time-based unit (bit 22 set) against this block-height operand, (e) transaction version 1 — all must fail | NOT YET RUN |
| G-P2WSH | The version 0 witness program wrapper: `OP_0 <32-byte SHA-256 of the witness script>` as the locking script (BIP 141 / BIP 173) | Funding a C1–C6 policy's compiled script at its bech32 regtest address and spending it per the applicable gates above | A spend presenting a witness script whose SHA-256 does not match the funded program, and a spend of the same script under a legacy (non-witness) locking script: both must fail | NOT YET RUN |

A gate is recorded as passed only with: the Bitcoin Core version, the exact
policy source, the compiled script bytes and their hash, the funding and
spending transaction ids on regtest, and the observed outcome for both the
validate and the fail shapes. A gate with only the validate shape recorded is
not passed.

## Gating rule

This section is the requirement the acceptance plan asked this spec to carry.
It binds future work, including future versions of the #342 prototype if it
is proposed as a supported target.

1. **No Bitcoin Script support claim before full gate coverage.** No PR,
   release note, README, or site copy may state or imply that Crust compiles
   to, targets, or supports Bitcoin Script until every gate in this document
   for every opcode the implementation uses has been run and recorded as
   above, and the acceptance plan's remaining gates (independent review and
   reproducibility) have also been met.
2. **Partial coverage must be declared, in the claim itself.** An
   implementation that uses only some constructs (for example C2 only, no
   delays, no multisig) must name the constructs it covers and the ones it
   does not, wherever the coverage is described. "Supports the constructs
   C2 and C5 with gates G-PUSH, G-CHECKSIG, G-IF, G-ELSE, G-ENDIF recorded"
   is an honest shape; "supports Bitcoin" is not.
3. **New opcodes reopen the gate set.** Any future construct whose mapping
   needs an opcode not in the table above (for example
   `OP_CHECKLOCKTIMEVERIFY` for absolute dates, or any Taproot construct)
   must extend this spec with the correspondence row and a regtest gate for
   that opcode before the construct is implemented, not after.
4. **Fail-closed is part of the claim.** An implementation that maps a
   construct outside C1–C6 to any script at all, instead of rejecting it
   (C7), fails this spec regardless of its gate recordings.
5. **Prototype evidence is labelled as prototype evidence.** Recordings from
   research prototypes may be cited as prior work toward a gate, but a gate
   counts as run only when recorded against the implementation making the
   claim, at the commit making the claim.

## Open questions

These are decisions for the owner. This spec deliberately does not answer
them; the correspondence above is written so that either answer can be
recorded without rewriting the table, except where noted.

1. Which policy subset is in scope first for a supported target: the full
   C1–C6 set, or a smaller first slice (for example single-key plus delay —
   the acceptance plan's R0 scenario — with multisig and multi-way policies
   following)?
2. Is the target legacy Script semantics inside P2WSH only, as this spec and
   the prototype assume, or should Taproot (BIP 340/341/342: Schnorr
   signatures, key-path and script-path spends) be designed for now, even if
   implemented later? A Taproot answer changes C2/C3 (signature algorithm
   and threshold construction) rather than merely adding rows.
3. Should the policy language be the small dedicated spending-policy
   frontend the acceptance plan describes, or a restricted subset of the
   main Crust program syntax? The acceptance plan argues for the dedicated
   frontend; the prototype already uses one.
4. Are hash locks and absolute locktimes permanently out of scope, or
   planned as the first spec extension under gating rule 3?
5. Is Miniscript wanted as a checked intermediate representation (with its
   own correspondence obligations), or is the direct mapping in this spec
   the intended path?
6. What counts as the independent review the acceptance plan's gate 4
   requires for this target specifically: reviewer independence criteria,
   and whether the review must cover the Lean opcode model, the compiler,
   or both?
7. Delay bounds: is the 1–65535 block range (inherited from the prototype
   and from BIP 68's 16-bit value field) the intended product bound, and
   what guidance, if any, should the language give for day-denominated
   policies given that block counts are not wall-clock promises?
