# Crust on Solana: application tutorials

These are runnable, offline policy demos with independently replayable Lean
receipts. They do not issue assets, run a facilitator, use RPC, or submit
transactions. The attached policies specify what to require; a real application
must derive those facts from trusted transaction and account evidence rather than
from client-supplied flags. Do not paste private keys into demo code or chat.

## Quick start

From repo root with Python and pinned Lean 4.36.0 on PATH:
```sh
python3 tools/solana-demos/run.py all
out=$(mktemp -d)
for spec in chains/demos/*.crust; do
  name=$(basename "$spec" .crust)
  python3 -m crustcli prove "$spec" --out "$out/$name.json" || exit 1
  python3 -m crustcli verify "$out/$name.json" || exit 1
done
```

### 1. Issue an asset with an allowlist and pause switch

1. Run `python3 tools/solana-demos/run.py asset`. A listed sender and recipient
   pass while an unknown recipient and a paused state fail.
2. On a local validator, create a sandbox Token-2022 mint with metadata and the
   Pausable extension. Choose the extensions before mint initialization.
3. Enforce transfer allowlisting in a separately reviewed transfer-hook program,
   binding the policy to the intended mint and admin-controlled state.
   Test allowed and unlisted recipients, pause/unpause, authority rotation,
   and failure paths through both direct and delegated transfers.
4. For a mainnet rehearsal, use a clearly labeled test asset and preflight
   the mint, extension compatibility, authorities, and transaction costs.
   Never advertise that a transferable test token represents shares or
   that allowlisting alone constitutes regulatory compliance.

### 2. Charge per API call using x402

1. Run `python3 tools/solana-demos/run.py api`. It simulates HTTP 402 without
   payment and HTTP 200 after one matching, finalized payment.
2. Protect a harmless endpoint such as `GET /forecast` with an established x402
   SDK and facilitator. Return an exact short-lived quote specifying network,
   asset, amount and recipient. The local example price, if you choose it for
   rehearsal, is 0.001 USDC (1,000 base units for six decimals).
3. Verify payer proof and settle through the configured facilitator, then validate
   matching settlement under the app's confirmation policy. Atomically record
   the unique settlement/quote binding before serving to prevent double
   redemption; make delivery retries idempotent.
4. Use a separate mainnet deployment and a fresh allowlisted payee only after
   rehearsing wrong mint, stale quote, facilitator failure and request replay.
   Do not use a fixture or mere facilitator acceptance as delivery evidence.

### 3. Accept a USDC checkout

1. Run `python3 tools/solana-demos/run.py checkout`. The matching one-USDC fixture
   passes; wrong mint, merchant, reference or amount fails.
2. In the merchant backend, create a uniquely referenced unpaid order. Generate
   its checkout request with Solana Pay or your payment provider. Pin the
   expected network, issuer-published mint, recipient and amount server-side.
3. Look up a successful finalized transaction and match the token transfer, actual
   merchant token account/mint and unique order reference; check for duplicate
   signatures/orders. Atomically mark the order paid before fulfillment.
4. Rehearse on a test cluster, then have the operator independently verify the
   exact addresses and amount before authorizing any low-value mainnet test.
   No latency, fee, or dollar stability guarantee is implied.

### 4. Settle delivery versus payment

1. Run `python3 tools/solana-demos/run.py dvp`. Use two synthetic assets; the model
   admits the complete quote and rejects it without a cash leg or authorization.
2. Build a single Solana transaction with both checked transfer instructions.
   Pin exact token programs, mint addresses, decimals, account authorities,
   destinations and amounts. Both parties review and sign that exact message.
3. Simulate on a local validator with both legs present, then force each leg to
   fail separately. Read back both asset balances to ensure neither leg moves
   when one fails. Fees are separate from trade settlement.
4. Do not use NVDAx or a real security for this demo. A live trade belongs in
   a separate, operator-approved workflow after policy, venue and custody review.

### 5. Check x402 A2A settlement predicates

1. Run `python3 -m crustcli prove chains/demos/x402_settlement.crust` and
   `python3 -m crustcli verify` on the receipt. The helpers admit a matching
   exact payment and refuse conservation, authorization, replay, timeout, mint
   and `payTo` failures.
2. Check `native/X402Settlement.lean` with the pinned Lean 4.36.0 toolchain.
   Those theorems are about the escrow state machine, still model-level.
3. Export the fixture ABI with `crust idl-export` and generate callers with
   `crust client-gen`. See [docs/x402-settlement.md](../../docs/x402-settlement.md).
4. Do not treat the fixture program id, a proved receipt, or a generated
   client as a deployment or a live settlement.

Official references:
- https://solana.com/developers/docs/tokens/extensions
- https://solana.com/developers/docs/core/transactions
- https://github.com/coinbase/x402
- https://solanapay.com/
