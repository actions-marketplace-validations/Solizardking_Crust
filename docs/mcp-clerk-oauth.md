# Hosted MCP OAuth rollout

The existing hosted server is Python's ThreadingHTTPServer and a stateless
JSON-RPC dispatcher, not Express, Hono, Next.js or a Cloudflare Worker. The
canonical resource is https://crust.trade/mcp, not a hostname alias. Local
Studio is unchanged. All hosted MCP methods require an OAuth access token
before dispatch; GET/HEAD/DELETE retain unsupported-method responses once
authenticated. Other hosted aliases are refused rather than sharing audiences.

Discovery: https://crust.trade/.well-known/oauth-protected-resource/mcp
Issuer: https://clerk.crust.trade
Issuer discovery: https://clerk.crust.trade/.well-known/oauth-authorization-server

Clerk's [manual OAuth verification guide](https://clerk.com/docs/guides/configure/auth-strategies/oauth/verify-oauth-tokens)
supports verifying JWT access tokens outside the JavaScript SDK. The registered
production resource must issue RS256 JWT access tokens with the exact audience;
the verifier requires a valid signature, issuer, expiration, subject, type
at+jwt, and exact audience. Opaque tokens are refused, not introspected. Existing
bot-token authorization remains separate: use X-Crust-Bot-Token or the existing
bot_token argument for bot writes. OAuth never replaces bot ownership.

The publishable key and secret already configured in Railway stay in their
existing environment. JWT verification uses only public Clerk signing keys.
Do not expose keys, tokens, or source text in logs, tests, or client bundles.

## Rollout gate
- Run python -m unittest tests.test_mcp_oauth tests.test_studio_hub tests.test_crust_trade.
- Deploy a reviewed revision; verify the metadata is HTTP 200 with JSON and
  unauthenticated GET/POST returns 401 with the resource_metadata challenge.
- Re-run Clerk's public discovery checker.
- In a compatible MCP client add https://crust.trade/mcp, complete Clerk sign-in
  and consent, then list tools and call crust_targets. Repeat and verify two
  concurrent calls. Use the client's normal secure OAuth flow, not a pasted token.
- Confirm the public bounty card still loads without signing in. Use Studio
  for browser compilation; public browser demos cannot obtain an MCP token yet.
- Synthetic signed JWT tests are not an actual Clerk login or deployment receipt.
  No production authentication success is claimed until the client test passes.

## Analytics
The existing Axiom instrumentation is unchanged. Clerk's
[reporting guide](https://clerk.com/docs/guides/ai/mcp/instrument-mcp-server)
documents @clerk/mcp-tools for JavaScript frameworks; it has no supported
Python HTTPServer adapter. Do not install unused middleware or claim Clerk
analytics is active. A separate reviewed integration using a supported
framework or a documented Python reporting API is required. No undocumented
ingestion endpoint or transmission of user IDs is introduced here.
