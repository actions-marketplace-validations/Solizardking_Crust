# Connect to Crust from any compatible MCP client

- Endpoint: https://crust.trade/mcp (Streamable HTTP; Clerk OAuth required on the hosted endpoint).
- Portable plugin files: `plugins/crust/plugin.json` and `plugins/crust/mcp.json`. Clients supporting these manifests may import the package. Other clients can add the URL directly. Client compatibility and installation must be verified per host.
- Tools: use `tools/list` to discover currently available language and evidence tools. The plugin advertises exactly the tools the server registers; the list below is kept in sync with the server registry by the CI parity gate (`tools/mcp_plugin_sync.py`).

  | Tool | What it does |
  | --- | --- |
  | `crust_targets` | Lists the native targets and the one program shape each accepts |
  | `crust_example` | Returns the example source for a target |
  | `crust_check` | Parses and type-checks source. Errors carry a line and column |
  | `crust_compile` | Returns the ELF as base64, with its size and SHA-256 |
  | `crust_devnet_programs` | Lists the six Crust programs on Solana devnet |
  | `crust_devnet_compare` | Builds one of them now and compares every byte with devnet |
  | `crust_benchmarks` | Returns recorded compute-unit results, including the ones Crust loses |
  | `crust_compute_profile` | Compile a fixed hosted example and report static instruction bounds and artifact hash; not measured CU or proof |
  | `crust_farm_discover` | Lists provider documentation and educational resources, not live farms |
  | `crust_farm_permissions` | Returns a manual permission-review checklist, not on-chain inspection |
  | `crust_farm_evidence` | Lists relevant research evidence and its limitations |
  | `crust_farm_simulate` | Models fictional deposit and withdrawal balances; no real transactions |
  | `crust_imp_schema` | Returns a bundled fictional Imperial-research fixture schema and freshness; not a live Imperial API |
  | `crust_imp_evidence` | Returns bundled paper-only IMP lane evidence; no accounts, wallets, routing, or orders |
  | `crust_evidence` | Lists results by who checked them: reproduced, reviewed, author's run only, or prototype |
  | `crust_research_list` | Lists the research notes, with what was verified for each |
  | `crust_research_search` | Searches the notes by title or ID |
  | `crust_research_get` | Returns a pinned reference to one note's paper |
  | `crust_research_evidence` | Returns a note's committed receipts and artifact hashes, without running the proof again |
  | `crust_research_status` | Returns a note's recorded verification and independent review status |
  | `crust_bounty_list` | Lists current open bounties, with source and freshness; optional track/status/keyword/limit/cursor filters |
  | `crust_bounty_status` | Returns a slot by ID, or the SVM Notes snapshot without an ID |
  | `crust_bounty_overview` | Returns public board totals, accepted-plus-paid progress toward 100, freshness and board/claim URLs |
  | `crust_bounty_detail` | Explains one public slot's status, stage, availability, scope and GitHub links; non-binding |
  | `crust_bounty_tracks` | Aggregates public slot counts by track family derived from slot ID prefixes |
  | `crust_compiler_info` | Describes compiler targets by kind, hosted compile availability and proof tiers; not a general-purpose SVM compiler; includes Crustium research-prototype status |
  | `crust_launch_discovery` | Read-only launch.crust.trade and TEST ONLY fair-launch discovery: devnet / TEST ONLY / no real funds, mainnet NO-GO; no signing, wallet or deployment |
  | `crust_svm_research_wave` | Lists the five conditional SVM Notes assignments and public evidence links |
  | `crust_bounties` | Lists current open slots or labeled fallback |
  | `crust_contributor_guide` | Returns contributor onboarding, public links and optional human-controlled local wallet guidance |
  | `crust_install_guide` | Returns the pinned installer source and documentation; it never runs an installer |
- Reconcile every snapshot against the live [bounty board](https://bounty.crust.trade) and individual issue. Human maintainers activate, accept and coordinate payouts; agents cannot reserve slots or submit claims through this MCP.
- Optional wallet: visit the official [Open Wallet Standard documentation](https://docs.openwallet.sh/) and use a human-controlled local vault or an existing compatible Solana receiving address. This is a separate process; the Crust server does not create or manage wallets, handle keys, delegate signing, or pay rewards.
- Accepted contributors can use the [official claim flow](https://bounty.crust.trade/claim) privately. Never send private keys, recovery phrases or credentials through chat or MCP. No payment, signing, execution, or wallet permission is implied by plugin installation.

## Release gate

Verify tool schemas and invalid argument rejection; verify deterministic read-only catalog against a bundled public ledger; verify the current hosted endpoint and test import in each supported client. No production claim that is not verified. Any account authentication or wallet integration beyond the public catalog requires separate review and a human-approved consent flow.
