# Connect to Crust from any compatible MCP client

- Endpoint: https://crust.trade/mcp (Streamable HTTP; public tools do not require an account).
- Portable plugin files: `plugins/crust/plugin.json` and `plugins/crust/mcp.json`. Clients supporting these manifests may import the package. Other clients can add the URL directly. Client compatibility and installation must be verified per host.
- Tools: use `tools/list` to discover currently available language and evidence tools. The new contributor preview proposes `crust_bounties` (open slots from a dated bundled snapshot) and `crust_contributor_guide` (public links and guidance). Until deployment, these new tools are source-only.
- Reconcile every snapshot against the live [bounty board](https://bounty.crust.trade) and individual issue. Human maintainers activate, accept and coordinate payouts; agents cannot reserve slots or submit claims through this MCP.
- Optional wallet: visit the official [Open Wallet Standard documentation](https://docs.openwallet.sh/) and use a human-controlled local vault or an existing compatible Solana receiving address. This is a separate process; the Crust server does not create or manage wallets, handle keys, delegate signing, or pay rewards.
- Accepted contributors can use the [official claim flow](https://bounty.crust.trade/claim) privately. Never send private keys, recovery phrases or credentials through chat or MCP. No payment, signing, execution, or wallet permission is implied by plugin installation.

## Release gate

Verify tool schemas and invalid argument rejection; verify deterministic read-only catalog against a bundled public ledger; verify the current hosted endpoint and test import in each supported client. No production claim that is not verified. Any account authentication or wallet integration beyond the public catalog requires separate review and a human-approved consent flow.
