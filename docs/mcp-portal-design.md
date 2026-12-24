# mcp.crust.trade developer portal — design proposal

Status: design only. The existing public endpoint https://crust.trade/mcp is unchanged.

## Experience

- Public landing: dark Crust branding, tool catalog, copyable MCP connection URL and clear evidence status labels.
- Explore: categories Language, Benchmarks, Evidence, Farming Education. Each entry describes input/output scope, source link and current limitations. Search is a local UI filter, not a live discovery or scanning agent.
- Playground: human-selected, bounded educational examples; output clearly labeled as model, fixture, recorded evidence or unknown. No signing, wallet access, live transaction execution or autonomous workflows.
- Account: Clerk sign-in, sign-up and profile controls for a separate developer workspace. Private saved preferences and evidence bookmarks only; no private keys or raw authentication secrets.
- Settings: show service status, data retention, sign-out and deletion controls. Do not infer permission from identity alone.

## Authentication design

Use a separate portal application with a server-side Clerk auth check for private routes. Public MCP remains anonymous and separately rate-limited; signed-in users do not gain extra MCP capabilities by default. Private data must be scoped to the authenticated user. No browser-exposed secret keys or wallet credentials. Do not introduce an API proxy that forwards arbitrary destinations or tool calls.

Before implementation: select an existing Clerk application explicitly or approve a new dedicated application. Confirm development vs production instance, domain ownership and auth methods. Start with a non-production prototype; do not modify existing auth flows, credentials, DNS or service configuration until confirmed. Follow current [Clerk setup guidance](https://clerk.com/docs) for chosen framework, and verify signed-in, signed-out, denied-access and sign-out paths before deployment.

## Launch gates

1. Desktop/mobile mockup and public catalog accuracy.
2. Clerk setup approval; test instance and protected private route validation.
3. Independent review of access boundaries, input handling, secrets and rate limits.
4. Deploy preview, verify links and authentication, then approve custom-domain configuration.
5. Existing crust.trade/mcp remains untouched throughout.
