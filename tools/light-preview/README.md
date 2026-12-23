# Crust compressed token planner

This is a dependency-free, local devnet planner. It does not generate instructions, create a mint or submit an airdrop.

```sh
node plan.mjs input.json
node --test plan.test.mjs
```

Supply `network: "devnet"`, `decimals` (0–9), `authority`, a decimal-string `maxSupplyBaseUnits`, and `recipients` with an `owner` and a positive decimal-string `amountBaseUnits`. The planner validates addresses, rejects duplicates, checks the total against the supplied cap and batches up to five recipients per group. That batch size is a preview policy, not a protocol limit. The supply cap is checked by the planner, not enforced on-chain.

The optional Light SDK instruction exporter is paused because its dependency graph includes packages under security advisories. No npm install is needed. Before restoring it, require a clean dependency audit and compare unsigned instruction bytes, program IDs and account metadata with reviewed fixtures. The planner does not use RPC, sign or broadcast transactions.
