# Crust DeFAI — Round 1 (owner-approved, open for activation)

Goal: take Crust from isolated research models to independently reproducible, human-controlled Solana staking and liquidity/farming integrations. Start with the existing compiler and providers, not a new custody protocol. DeFAI means evidence-guided discovery and decision support; it does not imply autonomous investing, guaranteed yield, or authorization to move anyone's funds.

## Current foundation and blockers

- [Stake foundation #546](https://github.com/Solizardking/Crust/pull/546): merged 1,704 B native synthetic bookkeeping model, 10 scoped rules. Not the real Solana Stake Program.
- [Stake money model #599](https://github.com/Solizardking/Crust/pull/599): open, author reports 50 scoped rules and 10,000 local comparisons. Independently review exact source/receipt, sign-off, supported lifecycle and reconcile with STK-03; leave existing accepted and active slots unchanged.
- STK-01 (#547), STK-02 (#548), STK-03 (#549), STK-04 (#550): complete existing reviews and preserve original eligibility before allocating more overlapping work.
- [LP #777](https://github.com/Solizardking/Crust/pull/777): merged 74 scoped rules; one known global-position accounting difference remains. Do not call this protocol-equivalent until resolved and independently tested.
- [Farm MCP #343](https://github.com/Solizardking/Crust/pull/343): merged offline education and fictional simulation. See [farm-agent guide](../../docs/farm-agent.md); hosted availability and real provider discovery remain unverified.
- [Grand Prix #808](https://github.com/Solizardking/Crust/pull/808): local byte-level rewrites only, not compiler optimizations or proof receipts. Do not use them for launch claims.

## Route to an actual integration

1. Pin canonical public SDKs and ABI docs; build a read-only cluster-aware adapter for the official Stake Program and provider-supported Raydium/Orca interfaces. Distinguish native SOL delegation, LP fees, emissions and reward tokens. Do not assume farms exist on Devnet or that testnet yield is meaningful.
2. Implement non-custodial UX: user-controlled wallet, explicit cluster + program ID, confirmation of intended action and amount, preview of fees/rent, clearly labeled quote age and assumptions. No secret keys or wallet credentials in MCP, CI, logs or Axiom.
3. Prove scoped Crust arithmetic and accounting rules, with the exact compiled artifact pinned. Independently compare benign synthetic lifecycle transitions and ordinary SDK fixtures; published errors and unsupported behavior must remain explicit.
4. Rehearse real lifecycle integration on a local isolated validator, using only fresh test accounts/tokens. A later separately approved, human-signed Devnet rehearsal should record genesis/cluster, input and post-state receipts, logs and CU, program IDs and artifact hashes. Existing official program instructions are the initial integration; Crust does not replace them.
5. Mainnet remains off until independent audit, full lifecycle reconciliation, exact-commit CI, runtime parity and human review of fees, custody, withdrawal authority, upgrade controls, incident response and rollback. Mainnet is a separate go/no-go, not a deliverable of this round.

## Fellowship round: six independent slots

Owner approved six slots at 0.25 SOL or USDC equivalent each (1.50 SOL equivalent committed, not escrowed or paid). GitHub issues are open for requests; no slot is automatically assigned. Target submission deadline January 6, 2027.

| ID | Scope | Deliverable / acceptance gate |
|---|---|---|
| [DEFAI-01](https://github.com/Solizardking/Crust/issues/811) | Native stake lifecycle interoperability | Pin official SDK and Stake documentation; implement read-only stake lifecycle/account status adapter with deterministic local fixtures. Explain epochs, independently checked balance and stake/withdraw authorities; no delegation or withdrawal execution. |
| [DEFAI-02](https://github.com/Solizardking/Crust/issues/812) | Crust stake accounting and proof receipts | Build on #546/#599 and accepted STK evidence; specify rounding, conservation and lifecycle boundaries with scoped checked-byte receipts. Independent replay of supported fictional cases; unsupported states explicitly rejected. No duplicate compensation for existing STK work. |
| [DEFAI-03](https://github.com/Solizardking/Crust/issues/813) | Provider discovery and data provenance | Raydium/Orca public documentation and read-only API capability matrix, source timestamps, cluster IDs and freshness; fixture-backed normalized pool/farm cards. No live trading, wallet access, investment recommendation, or expected returns. |
| [DEFAI-04](https://github.com/Solizardking/Crust/issues/814) | LP accounting / reward distribution | Reconcile existing #777 position accounting limitations; implement fictional pro-rata fees/rewards and deterministic accrual/withdrawal fixtures. Report proof scope and unsupported provider behaviors. No real asset custody or transfer. |
| [DEFAI-05](https://github.com/Solizardking/Crust/issues/815) | Devnet-ready human-controlled Studio workflow | Build an offline-first interface with cluster lock, explicit test wallet boundary and human-readable action/fee preview. Demonstrate local mock and unsigned testnet planning only; actual Devnet signing and broadcasting are separate owner-approved tasks. |
| [DEFAI-06](https://github.com/Solizardking/Crust/issues/816) | MCP research and independent conformance | Expand read-only tool contracts and provenance cards based on the existing four farm tools. Test stale data, unknown provider/cluster, missing evidence, and offline failure behavior; no order placement, strategy execution, credentials or automatic signing. |

## Contributor and acceptance rules

- One active bounty per account; finish current slot first. For new slots only, disclose GitHub star/fork requirement before activation; no retroactive changes.
- Claims only through https://crust.trade/claim once eligible under original terms. No DMs, no public wallet/payment details, no payment before claim readiness.
- Contributions require explicit activation, DCO sign-off, attribution/license, pinned SDK/compiler versions, reproducible fixture files, scope and limits, and independent maintainer review. Separate model, source, compiled-byte proof, local replay and network execution. No reward for unreviewed duplicate submissions.
- Report only benign local fixtures, defensive hardening recommendations and conformance. Do not probe third-party live systems, develop exploits, sign/broadcast transactions, fund accounts, alter production configuration or deploy contracts.
- Use draft PRs for submissions. Preserve existing ledger terms and reconcile the board when assignments are explicitly activated. No affiliation with providers implied.

## Official references

- [Solana stake accounts](https://solana.com/developers/docs/references/staking/stake-accounts)
- [Solana cluster/RPC guidance](https://solana.com/developers/docs/rpc)
- [Raydium developer documentation](https://docs.raydium.io/)
- [Raydium API reference](https://docs.raydium.io/api-reference/index)
- [Orca liquidity onboarding](https://docs.orca.so/liquidity/getting-started/beginner-guide)

Success: real stake and liquidity lifecycle demonstrated in an independently reviewed local harness and, only after separate approval, a user-signed Devnet rehearsal. Until then, present this as research, not an investable product.
