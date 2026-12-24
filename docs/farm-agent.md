# Crust Solana Clawd Yield Farming Agent (research preview)

An independent, read-only learning interface for Solana yield farming. Start with [Raydium](https://docs.raydium.io/user-flows/add-remove-liquidity) and [Orca](https://docs.orca.so/liquidity/getting-started/beginner-guide). No partnership or live farm support claimed.

| MCP tool | Implemented scope |
| --- | --- |
| crust_farm_discover | Curated provider documentation directory, no real-time APY/TVL or farm addresses |
| crust_farm_permissions | Manual review checklist; no account-level permission inspection |
| crust_farm_evidence | Scope-labeled existing research links; no claims that farms are verified |
| crust_farm_simulate | Fictional integer accounting only; no real deposit/withdrawal transaction or VM simulation |

The assistant should present unknowns clearly, distinguish protocol documentation from proof and audit reports, and never recommend yield alone. It cannot authorize investment, create a transaction, sign, broadcast, move funds, grant permissions or accept credentials. Human review is required for all real transactions.

Future milestones: independently reviewed provider adapters for published farm data, a human-reviewed permission summary design, actual protocol-specific read-only simulations in an isolated test harness, fresh evidence with pinned source and runtime scope, and a production review before integrating any live data or execution. No automatic transactions or autonomous strategies.

Install the existing Crust MCP via its documented endpoint only after the new read-only preview is deployed and independently checked. This PR does not change hosted infrastructure.
