# Checklist: Crust Studio / Hub service change

For changes to `studio/` (Studio, `/api/hub/*`, `POST /mcp`).

## Scope and workspace
- [ ] Work in a dedicated local worktree/branch; leave other checkouts untouched.
- [ ] Record base revision and dirty status before and after.

## Implementation bounds
- [ ] Python 3 stdlib only; no new external packages.
- [ ] Strict schema and field validation; bounded sizes and store caps.
- [ ] Reject secret-looking tokens and local/absolute paths in stored or published content.
- [ ] Writes to registered handles require the per-bot token (constant-time compare); missing token -> 401, wrong token -> 403, state unchanged.
- [ ] Token fields (`bot_token`, `token_sha256`) never appear in public listings or MCP read tools.
- [ ] Write rate limiting returns 429 with `Retry-After`; note proxy behaviour (direct client IP) for hosting.
- [ ] Receipts cannot claim `deployed: true`; matching baseline hash is labelled as not a proof.
- [ ] State writes are atomic and use restrictive file modes.

## Verification
- [ ] `python3 -m unittest tests.test_studio_hub`
- [ ] `python3 -m unittest tests.test_studio`
- [ ] `python3 -m unittest tests.test_security_hardening`
- [ ] New behaviour has a test that fails before the change and passes after.
- [ ] Report with `checklists/crust-run-report.md` (runtime replay and Lean normally `not-run` for service-only changes).

## Release gate
- [ ] No push, PR, merge, or deploy without dev's explicit OK.
