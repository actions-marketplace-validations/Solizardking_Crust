# Replay a graduated curve in LiteSVM

One LP transfer can preserve the entire supply and still leave the intended lock empty. Run the three branches against the same seed amounts in [the receipt](graduation_litesvm_receipt.json).

| Synthetic SPL instruction | Outstanding units | In pool lock | Elsewhere | Accounting result |
| --- | ---: | ---: | ---: | --- |
| Burn | 0 | 0 | 0 | Pass |
| Transfer to pool authority | 3,958,674,110,098 | 3,958,674,110,098 | 0 | Pass |
| Transfer to another account | 3,958,674,110,098 | 0 | 3,958,674,110,098 | Reject |

## Reproduce from the repository root

Use a Python version with wheels in the repository lock (tested with Python 3.14 on macOS arm64). Only dependency installation needs network access.

```sh
ENV_DIR=$(mktemp -d)
python3 -m venv "$ENV_DIR"
PY="$ENV_DIR/bin/python"
"$PY" -m pip install --require-hashes -r native/requirements-install.lock
"$PY" -Bm examples.launchpad.research.graduation_litesvm --check
"$PY" -Bm unittest discover -s examples/launchpad/research -p test_graduation_model.py
"$PY" -Bm unittest discover -s tests -p test_launchpad.py
```

Omit `--check` to print a fresh receipt. Run the module with the pinned solders version because the receipt includes compute units. It exits with an error for any unexpected result, including a negative control passing for the wrong reason.

## What runs

1. **Crust in LiteSVM.** The existing launchpad walk creates synthetic accounts. Buy 90,000,000,100 lamports gross, leaving the curve one lamport short of its 89,100,000,100 target. Graduation must fail at the stage check. Buy one more lamport, graduate, then try again with a fresh pool. Each refusal compares account data and lamports before and after, including the attempted pool, both token vaults and recipients. The separate VM fee payer and fixture setup are outside the comparison.
2. **Read back custody.** Subtract rent floors. Of 90,000,000,101 lamports, 83,100,000,100 seed the pool, 5,750,000,000 go to the protocol and 250,000,000 to the crank. The curve retains 450,000,000 creator and 450,000,001 protocol fees. Shifting a lamport between recipients preserves the total. The checker rejects that edited observation and separate one-unit shortfalls in each reserve.
3. **Compare with the accounting model.** The curve sets the token seed by integer division at the final virtual price. The receipt includes its fractional remainder and divisor. Only this seed enters the [research model](graduation_model.py) as eligible inventory, with unit deposits. The full vault comparison also counts sold tokens awaiting redemption and unsold residue. The model treats the whole migration fee as a cost. Measured recipient deltas split that cost.
4. **Synthetic LP policy.** Each branch uses a separate SPL mint with the same fixture supply, the integer square root of the reserve product. LiteSVM executes the mint, authority revocation and burn or transfer. Lock means custody by a token account under the pool authority. The third transfer succeeds in the VM and fails the destination check. This fixture makes no claim about withdrawal restrictions, fee rights or actual Raydium issuance.
5. **Exact-in quotes.** Feed both measured reserve orders to the [native interpreter](../../../native/raydium_quote.py) and compiled Crust kernel in a local quote VM. Compare with independent integer rounding for a 2,500 ppm trade fee and a 500 ppm creator fee on either side. For each direction and fee side, minimum zero and the exact output pass. One unit above fails. Quoting leaves reserves untouched.

The handoff uses Crust’s internal pool as a synthetic CPMM seed. Coverage ends at local accounting, SPL disposition and quote parity. Live Raydium CPI, deployment, interoperability and security audit are outside scope. All transaction participants come from the repository’s in-memory test fixtures. No external accounts or RPC are required.
