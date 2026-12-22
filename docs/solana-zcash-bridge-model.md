# Solana–Zcash bridge via CLAWD Chain: model proof

Evidence class: **model proof only.** This is the first item offered against
the "Abstract accounting conservation" row of the
[research evidence plan](solana-zcash-research.md): explicit, narrowly scoped
theorems over synthetic units, checked by the pinned Lean 4.36.0 kernel. It
does not move any other row of that table.

[Version 2](solana-zcash-bridge-model-v2.md) adds reorgs, stalled relayers and refunds.

What this is not:

- No Sapling cryptography. Note commitments, the commitment tree, spend
  proofs, binding signatures and nullifier derivation are abstracted. As in
  `Crust.Zcash`, a note's id doubles as its nullifier.
- No live adapter, RPC, signing, attester network or CLAWD Chain deployment.
- No asset bridge, custody, shielding execution or settlement.
- No native Zcash compiler target. Crust still compiles native programs only
  for Solana; this model is a Lean package, not bytecode for any chain.
- Not post-quantum. Sapling is elliptic-curve cryptography, and nothing here
  changes that.

## Model

`chains/solana_zcash_bridge.py` (`Crust.SolanaZcashBridge`) is a cross-domain
model target (`chains.MODELS`), not a sixth chain. It reuses
`chains/zcash.py` (`Crust.Zcash`: `Note`, `removeId`, nullifier discipline)
verbatim and adds three domains in one state:

| Domain | State | Transitions |
| --- | --- | --- |
| Solana escrow | escrow balance, cumulative locked/released, lock log, pending locks, released nullifiers | `lockOnSolana`, `releaseOnSolana` |
| CLAWD Chain relay | quorum attestations of locks and of burns | `attestLockOnClawd`, `attestBurnOnClawd` (signer count ≥ quorum, depth ≥ finality) |
| Zcash pool | notes, nullifier set, mint log, burn log, pending burns | `mintShielded`, `burnShielded` (reveals the nullifier) |

A rejected step leaves state unchanged. Values are synthetic naturals.

## Trust assumptions (hypotheses, not axioms)

`StepSound p s a` must hold for each step of a `TrustedReachable` trace:

1. **Honest quorum at Solana finality** (`QuorumHonestSolana`): a lock
   attestation with ≥ `quorum` signers at depth ≥ `solanaFinality` names a
   lock the escrow program recorded.
2. **Honest quorum at Zcash finality** (`QuorumHonestZcash`): likewise for a
   burn at depth ≥ `zcashFinality`.
3. **Sapling soundness** (`SaplingSound`): an accepted spend proof and binding
   signature (`proofOk = true`) imply the burned note is in the pool at that
   value.

No reorg transition is modeled: finality is assumed through (1) and (2).
`sapling_hypothesis_is_load_bearing` shows that dropping (3) lets a
reachable state violate conservation. `quorum_hypothesis_is_load_bearing` shows
that dropping (2) lets attesters release the whole escrow with no burn at all.
**So the funds are only as safe as the attesters.**

## What the model leaves out

- **Transfers inside the pool.** A minted note can only be burned whole, under the
  same id. Splitting, joining and sending notes, which is what shielding is for,
  are not modeled.
- **Getting stuck.** Nothing shows that a lock is ever minted or a burn ever
  released. If the attesters stop, funds stay in escrow, and there is no refund.
- **Who signed.** A quorum is a number supplied with the step. Duplicate or forged
  signers are ruled out only by assumption.

## Results (16 obligations, all proved)

Spec: `chains/bridge/solana_zcash_bridge.crust`. Receipt:
`chains/bridge/receipts/solana_zcash_bridge.receipt.json`. Reported axioms are
only `propext`, `Quot.sound` and `Classical.choice`. There is no `sorry`,
`admit`, `native_decide` or added axiom, and every headline statement is
∀-quantified over states and traces.

Without any trust assumption (all `Reachable` states):

- (a) Each lock id is minted at most once (`each_lock_mints_at_most_once`,
  `minted_lock_cannot_mint_again`).
- (b) Each burn nullifier releases at most once
  (`each_nullifier_releases_at_most_once`,
  `released_nullifier_cannot_release_again`).
- (d, step) A release needs a quorum-attested burn whose nullifier is unreleased.
  A burn needs an accepted proof and a fresh nullifier.
- (e, step) A mint needs a quorum attestation of the lock, and an attestation
  needs quorum and finality depth.

Under the trust assumptions (`TrustedReachable`):

- (c) Conservation: `lockedTotal = pendingMint + shieldedSupply +
  pendingRelease + released` on every trace (`Inv` holds initially and is
  preserved by every trusted step). When nothing is in flight:
  locked = shielded supply + released, and escrow = shielded supply.
- (d) Every released nullifier was revealed by an earlier accepted burn and is
  in the nullifier set.
- (e) Every minted lock id was recorded by the Solana escrow.

## Replay

```sh
python3 -m crustcli check chains/bridge/solana_zcash_bridge.crust
python3 -m crustcli prove chains/bridge/solana_zcash_bridge.crust --out /tmp/bridge.json
python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge.receipt.json
python3 -m unittest tests.test_solana_zcash_bridge -v
```

Independent replay of this source and receipt by a reviewer has not been
done yet. Until it is, report these results as locally kernel-checked model
statements only.
