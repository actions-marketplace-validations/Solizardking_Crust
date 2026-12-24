# Crust launchpad — Raydium graduation design (proposal)

Research and review only. Builds on the Crust launchpad merged in PR #228 (merge `c94e8af`), which is on `main`; this draft targets `main`. No executable integration, transactions, deployment, custody or migration performed.

## Decision

Offer Raydium CPMM graduation as a separate, explicitly opted-in product mode, rather than silently switching the existing internal-pool example. Prefer a supported Raydium LaunchLab platform where its documented curve and fee behavior are acceptable. If preserving the exact Crust curve is mandatory, a custom integration would require a separately reviewed protocol interface and explicit acceptance by maintainers. Do not advertise compatibility until independently demonstrated.

[Raydium LaunchLab documentation](https://docs.raydium.io/products/launchlab) describes migration from a curve to CPMM. [Raydium's creation guide](https://docs.raydium.io/user-flows/creating-a-launchlab-token) distinguishes creator fees from LP fee rights, and explains that liquidity disposition depends on configuration. It does not establish that Crust's custom program can use the same migration path.

## User-visible policy

- Identify the exact supported pool type, asset pair, migration authority, fee recipients and liquidity disposition before launch.
- Display separate balances for liquidity, outstanding fee liabilities, and costs. Do not imply a guarantee about market prices or redemption after graduation.
- Make the LP ownership policy explicit. A permanent burn is irreversible; a lock has different fee rights and custody properties. Require independent legal/security review and explicit owner choice before using actual assets.
- Explain the conditions for graduation, the change from curve trading to pool trading, and what happens if the transition is pending or fails. Show a pool as live only when independently confirmed.
- Preserve the existing internal example and its receipts; do not reuse a proof receipt to endorse the new mode.

## Offline research acceptance

Use synthetic balances and a mock pool only, without network addresses, wallet material or transaction builders. Document a state-machine specification for pending, completed and failed migration. Establish named conservation and fee-accounting obligations, explicit treatment of rounding and costs, consistent launch metadata, and an at-most-once completion property. Treat the mock as an assumption, not Raydium execution. Produce separate model and future executable evidence. Report unknowns and rejected cases.

A real integration would need an independently reviewed interface, reproducible artifacts, explicit authority and liquidity policy, appropriate test-network acceptance, and independent audit. Keep the current release gates closed until that work is completed. No live operations are authorized by this design.

## Synthetic accounting preview

The model lives in [`research/graduation_model.py`](research/graduation_model.py), with tests in [`research/test_graduation_model.py`](research/test_graduation_model.py) and a deterministic receipt in [`research/graduation_model_receipt.json`](research/graduation_model_receipt.json). It is a **local synthetic accounting preview**: integer balances and a mock pool, with no chain, transaction, signing, network access or Raydium call. It is not a live Raydium CPI or interoperability result, not an audit, and not reviewed or endorsed by Raydium.

### State machine

| From | To | Meaning |
| --- | --- | --- |
| `PENDING` | `COMPLETED` | The mock graduation settles once, applying the integer split below |
| `PENDING` | `FAILED` | The graduation is abandoned and rolled back; every unit stays in pre-graduation custody |

`COMPLETED` and `FAILED` are terminal. Any transition out of either is rejected with `TransitionError`, including a second completion, completing after a failure, failing after completion, and failing twice. That enforces at-most-once completion. Snapshots are immutable, so a rejected call leaves the earlier state unchanged.

### Accounting

Two assets are tracked separately: the launch token (`inventory`) and the quote asset (`cash`). Amounts are non-negative integers; negative, boolean, non-integer or fee-exceeds-cash inputs are rejected.

Terms fixed when a graduation opens: `graduation_cost` (quote units paid out on completion), `token_unit` and `cash_unit` (pool deposits round down to these units).

On completion:

- `pool_inventory = inventory - inventory % token_unit`; `residual_inventory = inventory % token_unit` (token rounding dust).
- `free_cash = cash - reserved_fees - graduation_cost`, which must be non-negative, otherwise completion is rejected and the graduation can still fail with funds intact.
- `pool_cash = free_cash - free_cash % cash_unit`; `residual_cash = reserved_fees + (free_cash % cash_unit)` (reserved fee liability plus quote rounding dust).
- `cost = graduation_cost`.

Conservation obligations checked on every snapshot:

- `inventory == custody_inventory + pool_inventory`
- `cash == custody_cash + pool_cash + cost`
- Reserved fees are always held in custody.
- While `PENDING` or `FAILED`: custody holds the full opening inventory and cash, and pool, residual and cost are zero (rollback invariant).
- When `COMPLETED`: custody equals the residual, the residual holds the reserved fees, the cost equals the terms, and pool deposits are multiples of the deposit units.

### Reproduce

```sh
cd examples/launchpad/research
python3 -m unittest -v test_graduation_model
python3 graduation_model.py --write-receipt
python3 graduation_model.py --check-receipt graduation_model_receipt.json
```

The receipt records the model's state machine, conservation rules, source hashes and 13 fixed synthetic scenarios (happy path, failure/rollback, at-most-once rejections, rounding/dust conservation, and invalid input or tampered snapshot rejections). It contains no timestamps, so reruns are byte-identical. The unit tests check that the checked-in receipt matches a fresh run.

### Not covered

- No Raydium program, LaunchLab platform, pool accounts, LP tokens, or token transfers are modeled or called.
- The deposit split is a synthetic rounding rule, not Raydium's liquidity math.
- Launch metadata consistency and any on-chain authority, timing or retry behavior are not modeled.
- Passing model tests is not evidence about a deployed program.

## Related checked evidence

[`docs/raydium-quote.md`](../../docs/raydium-quote.md) (from PR #148) is the existing checked proof point for Raydium CPMM math: a native Crust program for the exact-in quote compared with `raydium-cp-swap` at `3d69122`, with Lean and Z3 proofs and a LiteSVM replay. That work covers the quote step only. This graduation design does not extend it, and neither claims Raydium review or endorsement.
