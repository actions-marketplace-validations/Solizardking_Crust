# Crust × Axiom

Standalone library candidate: [crust-axiom PR #1](https://github.com/Solizardking/crust-axiom/pull/1), source module pinned at ae3784812a5427deb5b097e688be649d5328fb6a. The identical adapter is vendored in studio/axiom_stream.py so landing does not fetch unpinned external dependencies.

## Configuration and first export

On the crust-landing production Railway service, configure a dataset-scoped ingest token as AXIOM_TOKEN and the exact existing dataset as AXIOM_DATASET; never expose the token. Review retention and volume limits first. CRUST_AXIOM_ENABLED=1 opts in. Until then no telemetry leaves the process.

- Preview: python3 -m studio.axiom_export
- Explicit operator export: python3 -m studio.axiom_export --send
- Offline tests: python3 -m unittest discover -s tests -p test_axiom_stream.py

The snapshot only projects public catalog data. It tracks bounty slots, public contributor handles, research tracks, PRs and source revisions; benchmark and fixed-log events are reusable library calls. Replaying a snapshot may duplicate events; hashes are stable for deduplication, not cryptographic attestations. This is not the payment ledger or a proof verifier.

The landing MCP observes allowlisted methods, duration and success/error after handler return, with a bounded 128-event in-memory queue, at most 60 observations per minute per server process and no retries. No request bodies, tool arguments, user IDs, credentials, IP addresses or response text. Observability failures are non-fatal; queue overflow drops telemetry. No generic std.Log redirect; use explicitly typed codes.

[Axiom MCP dashboard](https://axiom.co/changelog/mcp-servers-dashboard) requires OpenTelemetry MCP server traces and the required semantic conventions. This first version emits custom events, not OTLP spans; create a custom dataset view initially. Native dashboard-compatible OTel integration is a separate milestone, including trace sampling, privacy controls and tool name allowlists. No live ingestion, trace dashboard or dataset provisioned by this PR.
