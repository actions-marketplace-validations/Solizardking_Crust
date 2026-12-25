# Review of the Bitcoin policy model against Bitcoin Core and BIPs 68, 112, 143, 147 — issue #372

Contributor: Rahulboss7788. Activated for this slot in
https://github.com/Solizardking/Crust/issues/372#issuecomment-8044729941
(deadline 2027-01-06). Pinned source: Crust
`9c5feca676225b57d58d315d35b11b52c693aaa1`, files `bitcoin/README.md`,
`bitcoin/BitcoinPolicy.lean` (SHA-256
`63bfaa5453f6db090ecb6668fb63b9877b48f314794d3c579d1b19ecbea93224`),
`bitcoin/policy.py`, `bitcoin/core_check.py`, `bitcoin/prove.py`.

This is a review, not an audit. Everything below was run on a private regtest
node with no connections, worthless coins and deterministic test keys only.
No mainnet, no real keys, no real coins.

Disclosure: I previously prepared (but never submitted, and was never
activated for) a reproduction for issue #348. That work is excluded here, as
the slot rules require: no #348 report or PR exists, and the only numbers
below are from the new run described in section 4. For the record, the
`bitcoin/` tree at this pin is byte-identical to the tree I read during that
preparation, so the reading notes carried over; every case in section 4 is
new and was run for this review.

AI assistance disclosure: AI tools were used to run the checks and draft this
report. Every verdict, hash and number below is from a command actually run;
the script and its raw output are next to this file (`cases372.py`,
`results.json`) so anyone can re-run them. Commits carry a `Signed-off-by`
line (`git commit -s`) per CONTRIBUTING.md.

## 1. What the theorems actually state

The model (`BitcoinPolicy.lean`) is a small script machine. A spend is
abstracted as `Spend` (lines 34–38): a signature-check predicate
`chk : Bytes → Bytes → Bool`, a transaction `version`, and one `sequence`.
There is no sighash type, no outputs, no other inputs, no amount, no
locktime, and no coin age in `Spend`; age enters only through a hypothesis
(see `Enforced` below). The opcodes modelled are pushes, `OP_IF/ELSE/ENDIF`,
`OP_DROP`, `OP_CHECKSIG`, `OP_CHECKMULTISIG` and
`OP_CHECKSEQUENCEVERIFY` (`Op`, lines 25–31; semantics in `step`/`run`,
lines 74–101). A script accepts when it leaves exactly one stack item and
that item is truthy in Bitcoin's sense, including minus zero being false
(`truthy`, lines 41–44; `accepts`, lines 104–107).

A policy is a list of ways (`Way`, lines 112–116): a list of keys, how many
must sign (`need`), and a minimum coin age in blocks. `Way.Good` (line 119)
requires `1 ≤ need ≤ keys.length`, `keys.length ≤ 15` and `age < 65536`.
Note what `Good` does not require: that the keys are distinct, or that they
are points on the curve.

The three headline theorems, restated plainly:

- **`exact`** (line 303): for a non-empty list of `Good` ways, the compiled
  script accepts a witness if and only if `allowed` (lines 152–157) says so:
  the witness picks a way by truthy/falsy selector items, and for the picked
  way it is exactly `need` signatures (plus the empty dummy for multisig, or
  exactly one signature for a single key) such that `multi`/`chk` accept
  them, and the way is `ripe` (line 141: no wait, or `csvOk` holds for the
  transaction's version and sequence). "Exactly" is exact about witness
  shape and about `chk`; it says nothing about what the signatures commit
  to, because `chk` is uninterpreted.
- **`safe`** (line 428): if the compiled script accepts, then some way was
  `Met` (line 398): `Signed` — there are `need` distinct positions in the
  way's key list, each with some signature `chk` accepts — and
  `way.age ≤ age`, where `age` is a parameter. The age half is conditional
  on the `Enforced` hypothesis (lines 332–333): if version ≥ 2, the
  sequence disable flag is clear and the type flag is block-based, then
  `sequence % 65536 ≤ age`. That hypothesis is BIP 68 as enforced by nodes;
  it is assumed, not proved, and it is false for a transaction whose
  sequence over-claims the coin's age (case C24 below — Core rejects such a
  transaction, which is exactly the enforcement being assumed).
- **`live`** (line 465): if a way is in the policy, is `ripe` for this
  transaction (version ≥ 2 and sequence claims at least the wait, when there
  is a wait), and is `Signed`, then some witness is accepted. The witness
  the proof builds uses minimal selectors (`[1]` / `[]`) and the empty
  dummy, so the live witness itself is in the shape nodes relay; whether
  the signatures in it relay (low-S, strict DER, non-empty for a failing
  check) is inside `chk`, not in the theorem.

`Compiled` (lines 513–521) ties bytes to a policy: `decode` reads the
actual script bytes back to exactly `compile policy`, every way is `Good`,
every key is 33 bytes starting `02`/`03` (on-curve is explicitly not
checked, line 517), the script is at most 3600 bytes, and `opCount ≤ 201`.
`Compiled.exact/safe/live` (lines 529–539) are then the three theorems for
those bytes. `prove.py` generates these statements for one compiled script
and has Lean check them; the Python compiler is not trusted for the proof,
which is the right design.

So the honest one-line summary is: **the theorems are exact about the
model, and the model is a faithful model of consensus script execution for
these opcodes — conditional on `chk` meaning "Bitcoin's signature check
accepts this signature for this key for this spend" and on BIP 68
enforcement for the age.** The gaps in section 3 are all places where a
reader could take the README's shorter wording to mean more than that.

## 2. Model vs BIPs 68, 112, 143, 147 and Core

| Rule | What Bitcoin does | What the model does | Verdict |
|---|---|---|---|
| BIP 68 (relative locktime) | Tx version ≥ 2; sequence disable flag (bit 31) opts out; type flag (bit 22) selects blocks vs 512-second units; low 16 bits are the value; nodes refuse a spend whose claimed age exceeds the coin's real age | `Enforced` (lean:332) assumes exactly the block-based half; `csvOk` (lean:56) checks version, disable and type flags and `operand % 65536 ≤ sequence % 65536` | Matches, as an explicit hypothesis. Time-based waits are not in the language (age is blocks, < 65536) |
| BIP 112 (CSV) | `OP_CHECKSEQUENCEVERIFY` fails if the operand is negative, if tx version < 2, if the sequence disable flag is set, if type flags differ, or if operand value > sequence value; if the operand's disable flag is set, CSV is a no-op | `csvOk` (lean:56–59) plus `number` returning `none` for negative/>5-byte operands (lean:47). Operand-disable ⇒ true (line 57) | Matches. Compiled operands are ages < 65536, so the no-op branch is unreachable from the compiler |
| BIP 143 (segwit sighash) | Signature commits to version, prevouts, sequences, this input's outpoint/script/amount/sequence, outputs and locktime — except as SIGHASH_NONE/SINGLE/ANYONECANPAY carve out | Not modelled at all: `Spend` has no sighash type, outputs or other inputs; `core_check.py` only ever signs SIGHASH_ALL (`sign` appends `0x01`, core_check.py:78; `digest` is "for one input and SIGHASH_ALL", core_check.py:104) | The main gap. Cases C01–C06 below |
| BIP 147 (NULLDUMMY etc.) | For segwit, the extra CHECKMULTISIG dummy element must be empty (consensus); also strict DER / low-S / NULLFAIL / MINIMALIF are relay (standardness) rules, not consensus | Dummy must be `[]` in `step` (lean:83) — consensus-correct. Selector truthiness follows consensus `CastToBool` (lean:41), so non-minimal selectors accept in the model | Model = consensus, not relay. Cases C10, C12–C14, C16 |
| CHECKMULTISIG order | Signatures are matched against keys in order, each key used at most once | `multi` (lean:62) walks keys once; `Signed` is a sublist of key positions | Matches (C11). Duplicate keys in a way would let one signer fill two positions — see flag 2 |
| Script limits | Consensus: 10,000-byte script, 201 executed opcodes above OP_16 (CHECKMULTISIG adds its key count), 520-byte stack elements. Relay: 3600-byte P2WSH witness script | `Compiled` requires ≤ 3600 bytes and `opCount ≤ 201`, where `opCount` (lean:509) counts every branch, not only the executed one. Element-size and stack-size limits are not modelled | Size/opcode bounds are conservative; element limit is a real model/Core difference (C17). See section 5 |
| Clean stack | Segwit script must leave exactly one stack item | `accepts` requires exactly one truthy item (lean:104) | Matches |

## 3. Claims that go too far, or need the caveat next to them

None of these is a bug in the theorems. They are places where the short
wording can be read as claiming more than is proved. The README and
`prove.py`'s LIMITS list already carry several of the caveats; the flags are
about which caveat needs to sit next to which headline.

1. **"Enough keys of one way signed" does not say what was signed.**
   README "What is proved" (bitcoin/README.md:52–56) and `safe`'s docstring
   (lean:427, "Nobody else can take the coin, or take it early"). `chk` has
   no sighash type, so a SIGHASH_NONE signature — which commits to no
   outputs at all — satisfies `Signed` exactly as a SIGHASH_ALL one does.
   On Core, the same NONE signature spends the coin to a substituted
   output (C02), an ANYONECANPAY signature stays valid after another input
   is added (C06b), and a SINGLE signature at an input with no matching
   output commits to no output (C05). The README does say the proof "says
   nothing about … what someone agreed to by signing" (README.md:60), but a
   reader of the three bullets alone would not know a signer can be
   separated from the destination this way. Suggested fix: one sentence in
   the bullets, e.g. "signed" means Bitcoin's check accepts the signature
   for this spend; which sighash type, and therefore what the signature
   commits to, is the signer's choice and is not in the policy.
2. **Duplicate keys are only excluded by the Python compiler, not by the
   theorems.** `Way.Good` (lean:119) and `Compiled.keys` (lean:518) do not
   require distinct keys, and `Signed` counts key positions. A Lean-level
   way `2 of (k, k)` is `Met` by one signer. `policy.py` does prevent this
   (duplicate names, policy.py:135; same public key under two names,
   policy.py:250), and `prove.py` only proves compiler output, so no
   compiled script has the problem — but `exact/safe/live` as stated are
   about every `Good` policy, duplicates included, and "2 of (a, b, c)"
   in the README (README.md:41) reads as two people. Either add
   distinctness to `Good`/`Compiled` or say the compiler is what excludes
   duplicates.
3. **The model is consensus, not relay.** Witnesses the model accepts can
   be refused by mempool policy: non-minimal or minus-zero selectors
   (C12–C14, relay: "OP_IF/NOTIF argument must be minimal"), a 520-byte
   selector (C16, relay: "bad-witness-nonstandard"). Conversely the
   published Core comparison (core-comparison.json) is a consensus
   comparison (`generateblock` without submitting), and its rejection
   reasons include consensus failures that relay would also refuse for
   other reasons (NULLFAIL, low-S are inside `chk`). The README's
   "Compared with Bitcoin Core" (README.md:62–73) does not say which of
   the two was compared. One word — "consensus" — would fix it. (The vault
   check in core_check.py:326 does also test relay for its ten steps.)
4. **Stack element size is not modelled.** A 521-byte truthy selector is
   accepted by `allowed`/`accepts` and rejected by Core consensus
   ("Push value size limit exceeded", C17). So "Exactly these witnesses"
   (README.md:56) is exact modulo `chk` and modulo Core's element/stack
   limits. The witnesses `live` builds are small, so this only bites
   hand-crafted witnesses, but `exact` is stated for every witness.
5. **Age is a claim plus an assumption, in that order.** `ripe` (lean:141)
   is about the sequence the transaction claims; `safe`'s age conclusion
   needs `Enforced`. C24 shows the seam: sequence claims 1001 for a
   1000-block-old coin, `csvOk` is true, and only BIP 68 enforcement
   (Core: `bad-txns-nonfinal`) refuses. README.md:54 "the coin was old
   enough" is true given BIP 68, and README.md:59–60 says so, but the
   bullet and the caveat are in different paragraphs. Also note the
   sequence a wait-way spend must carry (the wait itself, ≤ 65535) always
   signals BIP 125 replace-by-fee opt-in, since it is below `0xfffffffe`;
   nothing in the README mentions RBF, and `live` does not cover whether
   the spend can be replaced before it confirms.
6. **Per-coin theorems, joint transactions.** `Spend` describes one input.
   Nothing proved covers a transaction spending several policy coins at
   once, fees taken from the coin, or another input's conditions (C07/C08
   behave as expected on Core, input by input). README.md:45 already says
   there are "no limits on where the coins go"; the multi-input version of
   that sentence is missing.
7. **Keys need not be on the curve in `Compiled`.** lean:517 says so
   honestly, and policy.py:164 checks on-curve. But it means a `Compiled`
   script can contain a way nobody can ever spend; `live` is then vacuous
   for that way because `Signed` can never hold. Worth one line where
   `Compiled` is described to non-Lean readers, if it ever is.
8. **The 201-opcode bound can never bind.** Over the whole policy space
   (1–8 ways, 1–15 keys, wait or not), every script within the 3600-byte
   bound has `opCount ≤ 141` (section 5). `Compiled.ops` is therefore
   redundant given `Compiled.size`, and 3600 is a relay limit, not the
   consensus 10,000 (policy.py:22 says this correctly). Not wrong, but a
   reader could think both limits are load-bearing. Similarly the 15-key
   cap is a language choice: a hand-built 16-of-16 P2WSH script is
   accepted by Core consensus and relay (C18), so `Way.Good`'s 15 is
   stricter than both.
9. **Waits were aged only to 256 in the published comparison**
   (README.md:71–72 says so plainly). This review ages a 1000-block wait
   (C19/C20). Waits of 32768/65535 are still only read back, not aged;
   aging 65535 blocks on regtest is possible but slow, and I did not do
   it. The family example's 12960-block wait (examples/bitcoin/family.crust)
   is likewise unaged in any run I know of.

What I checked and found correctly stated: minus-zero truthiness
(lean:41, C12), CSV operand/sequence flag handling (lean:56, C21–C23,
C25), NULLDUMMY as consensus (lean:83, C10), signature order (lean:62,
C11), the wait starting at confirmation and restarting on a move
(README.md:42–43, standard BIP 68), "the Python compiler is not trusted"
(README.md:58, true for the proof; the compiler is still trusted for
distinct keys and on-curve keys, flag 2/7), and the five-gates status
(README.md:79–84), including that independent review was the open gate.

## 4. New cases on a private regtest node

`cases372.py` (next to this file) reuses `bitcoin.core_check` primitives
(private node, deterministic test keys, `generateblock` consensus verdicts)
and adds a general BIP 143 sighash, multi-input transactions, and a relay
verdict (`testmempoolaccept`) for every case. These are cases
`core_check.py` cannot build: it signs only SIGHASH_ALL for one input
(core_check.py:78, :104, :109) and ages waits only to 256 (core_check.py:197,
:385). 26 cases, all as expected. "Relay" is whether Core's mempool policy
would accept the same transaction. Full transaction ids, witness ids,
heights and reasons are in `results.json`; txids repeat across witness
variants of the same transaction, wtxids do not.

| Case | What | Expected | Core consensus | Relay | Core reason |
|---|---|---|---|---|---|
| C01 | SIGHASH_NONE signature, output as signed | accepted | accepted | yes | — |
| C02 | same SIGHASH_NONE signature, output value and destination substituted | accepted | accepted | yes | — |
| C03 | control: SIGHASH_ALL signature, output substituted | rejected | rejected | no | Script evaluated without error but finished with a false/empty top stack element |
| C04 | SIGHASH_SINGLE with a matching output | accepted | accepted | yes | — |
| C05 | two inputs, second SIGHASH_SINGLE with no output at its index (BIP 143 hashes zero bytes for the outputs) | accepted | accepted | yes | — |
| C06a | SIGHASH_ALL\|ANYONECANPAY, one input | accepted | accepted | yes | — |
| C06b | the C06a ANYONECANPAY signature reused after a second input was added | accepted | accepted | yes | — |
| C07 | two inputs, both coins the same policy, both signed by owner | accepted | accepted | yes | — |
| C08 | two inputs, second signed by backup, who is not in the policy | rejected | rejected | no | Script evaluated without error but finished with a false/empty top stack element |
| C09 | control: 2-of-3, empty dummy element | accepted | accepted | yes | — |
| C10 | 2-of-3, non-empty dummy element (BIP 147 NULLDUMMY) | rejected | rejected | no | Dummy CHECKMULTISIG argument must be zero |
| C11 | 2-of-3, signatures in the wrong order | rejected | rejected | no | Script evaluated without error but finished with a false/empty top stack element |
| C12 | selector is minus zero (0x80), backup way | accepted | accepted | no | — |
| C13 | selector is non-minimal true (0x0100), owner way | accepted | accepted | no | — |
| C14 | selector is 0x02, owner way | accepted | accepted | no | — |
| C15 | 6 ways of 1-of-15, 3093-byte witness script, first way | accepted | accepted | yes | — |
| C16 | selector is a 520-byte truthy element, owner way | accepted | accepted | no | — |
| C17 | selector is a 521-byte truthy element, owner way | rejected | rejected | no | Push value size limit exceeded |
| C18 | 16-of-16 CHECKMULTISIG (compiler and Way.Good cap keys at 15) | accepted | accepted | yes | — |
| C19 | wait 1000, spend in the coin's 999th block | rejected | rejected | no | bad-txns-nonfinal |
| C20 | wait 1000, spend in the coin's 1000th block | accepted | accepted | yes | — |
| C21 | sequence disable flag set (bit 31) with CSV operand 1000 | rejected | rejected | no | Locktime requirement not satisfied |
| C22 | sequence type flag set (bit 22, time-based) with block-based CSV operand 1000 | rejected | rejected | no | bad-txns-nonfinal |
| C23 | version 3 transaction, wait 1000 met | accepted | accepted | yes | — |
| C24 | sequence claims 1001 while the coin is 1000 blocks old | rejected | rejected | no | bad-txns-nonfinal |
| C25 | control: version 1 transaction, wait 1000 met | rejected | rejected | no | Locktime requirement not satisfied |

Notes on individual cases:

- C12–C14, C16: consensus accepts, relay refuses ("OP_IF/NOTIF argument
  must be minimal" for C12–C14, "bad-witness-nonstandard" for C16). The
  model agrees with consensus in all four. This is flag 3, measured.
- C17 is the one case where model and Core consensus disagree, and it is a
  limit the model does not represent (flag 4), not a logic error.
- C19/C20: first aged wait above 256 in this line of work, at the exact
  boundary (999th block refused, 1000th accepted; coin funded at height
  111, spends tested for blocks 1110 and 1111 respectively — see
  `results.json` heights).
- C22: Core refuses at the BIP 68 layer (`bad-txns-nonfinal`, the
  time-based relative lock is not met) before script execution, so the
  CSV type-mismatch failure itself is masked. The verdict matches
  `csvOk = false`; the reason is BIP 68's, not BIP 112's. I did not age a
  time-based lock to unmask it.
- C23: version 3 is accepted by consensus and relay here (1 input,
  1 output). `csvOk` has no upper bound on version, which matches BIP 112.
- Model verdicts in `results.json` are derived from the definitions in
  `BitcoinPolicy.lean` (`allowed`, `csvOk`, `truthy`, `step`), with `chk`
  read as stated in section 1. I did not re-run Lean for this review: no
  Lean binary was available on the machine, and I did not download one.
  The theory file's hash above is the one in the committed
  `core-comparison.json`, so the definitions I read are the ones the
  published comparison used.

## 5. Size and opcode limits over the whole policy space

Computed with the compiler's own encoding (`cases372.py`, `limits` in
`results.json`), for 1–8 ways × 1–15 keys per way × wait 0 or 65535:

- Largest script within the limits: 3581 bytes (8 ways of 1-of-13).
  6 ways of 1-of-15 is 3093 bytes and spends on Core (C15);
  7 ways of 1-of-15 is 3609 bytes and the compiler refuses it;
  8 ways of 15 keys with a 65535 wait is 4173 bytes.
- Largest `opCount` within the 3600-byte bound: 141, well under 201.
  The opcode bound in `Compiled`/`policy.py` therefore never decides
  anything the byte bound has not already decided (flag 8). Consensus
  would allow a 10,000-byte script, where the opcode bound would matter;
  the 3600 bound is relay policy for P2WSH.

## 6. How to re-run

From the repository root at the pinned commit, with an official Bitcoin
Core 32.1 binary:

```sh
python3 evidence/review-372/cases372.py --bitcoind /path/to/bitcoind \
    --out evidence/review-372/results.json
```

Environment of the run recorded here: Bitcoin Core 32.1.0
(`/Satoshi:32.1.0/`), official tarball
`bitcoin-32.1-x86_64-linux-gnu.tar.gz` SHA-256
`61545c17c3120fb7412f896d248b11993af04ec8817aad3649c55b2afb044963`
(checked against the release `SHA256SUMS`), `bitcoind` SHA-256
`580ac61190154da31aac3f82d13c4254ef453d70e1bf2c39d338dac5129c92ac` —
the same binary hash as in the committed `bitcoin/core-comparison.json`.
Python 3.12.3, Linux x86_64. The script exits non-zero if any case differs
from its expected verdict, and prints each verdict as it goes. I ran it
twice; both runs gave 26/26 and byte-identical `results.json`.

## 7. Scope limits of this review

- Regtest only, one Core version (32.1), test keys only. Nothing here is
  evidence about mainnet, other node implementations, or future relay
  policy (relay verdicts in particular can change between Core versions).
- Lean was read, not re-run (section 4). Theorem statements were checked
  against the definitions by reading; I did not audit the proofs line by
  line, and axiom dependence was not re-checked in this run.
- Waits above 1000 blocks, time-based relative locks, Taproot (not in the
  language), hash locks and absolute locktimes (also not in the language)
  were not tested.
- Signature encoding details (DER strictness, low-S, NULLFAIL) live inside
  `chk` and were only observed through Core's rejection reasons, not
  tested case by case.
- This review does not cover the rest of Crust, the compiler front end
  beyond `bitcoin/policy.py`, or key generation/storage, which the README
  also excludes.
