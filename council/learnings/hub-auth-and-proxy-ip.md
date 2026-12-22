---
id: hub-auth-and-proxy-ip
category: service
scope: crust-bot-hub
verified_at: 2026-12-21
evidence: crust-hub-worktree feat/crust-bot-hub@4d12f66 studio/hub.py (token_sha256 stored, state file opened with mode 0o600, bot_token returned once, _require_token returns 401 missing / 403 mismatch, PRIVATE_BOT_FIELDS hides token fields); studio/__main__.py passes self.client_address[0] as hub_client; `python3 -m unittest test_studio_hub.py test_studio.py test_security_hardening.py` ran 43 tests OK
saves: avoids deploying the hub with a shared rate-limit bucket or leaking token fields
---

# Hub per-bot tokens and direct-IP rate limiting behind a proxy

On local branch `feat/crust-bot-hub` at `4d12f66` (not pushed or deployed):

- First registration of a handle returns `bot_token` once; only its SHA-256 (`token_sha256`) is stored, and the state file is written with mode `0600` when `CRUST_HUB_STATE_PATH` is set.
- `token_sha256` and `bot_token` are private fields and never appear in public bot listings.
- Updating a registered handle without a token gets `401`; a wrong token gets `403`.
- Write rate limiting (default `CRUST_HUB_WRITE_LIMIT` 30 per window) keys on the direct client address (`self.client_address[0]`). Behind a Railway reverse proxy, every client can arrive from the proxy's address and share one bucket unless a trusted forwarded header is explicitly configured.
- There is no token rotation endpoint yet.
