# bounty.crust.trade and contribute.crust.trade

Live Crust bounty board: backend API and frontend in one small Node.js 20+
service with no runtime dependencies.

## Run locally

```sh
cd bounty-site
PORT=3000 LEDGER_REMOTE=0 node server.mjs
# open http://localhost:3000
npm test
```

## API

| Endpoint | Description |
| --- | --- |
| `GET /api/health` | `status`, `last_sync`, `source`, slot count |
| `GET /api/bounties` | Pool totals (total, available, active, accepted, paid), all slots with live GitHub issue metadata. Filters: `?status=open|active|accepted|paid`, `?issue=235` |
| `GET /api/bounties/:slotId` | One slot plus a summary of recent issue comments (`?comments=0` skips the GitHub call) |
| `GET /api/contributors` | GitHub accounts holding a slot, with paid, accepted, active and requested counts. Same rules as `scripts/build_contributors.py`. |
| `GET /api/board.svg` | The live card at the top of the main README. Origin is served with `no-store`; GitHub’s image proxy can still cache it. The card says `CACHED` when GitHub could not be read, and shows the ledger timestamp. The website and JSON are the authoritative live views. |
| `GET /api/verify-claim` | Fail-closed 4-gate claim check (`fork`, `pr_from_fork`, `activated`, `signoff`) returning `crust/bounty-claim-verification/v1` JSON (or SVG with `?format=svg`). Requires `?pr=<num>` and `?slot=<id>` or `?issue=<num>`; optional `?user=<login>`, `?refresh=1`. Zero star checks. |
| `GET /api/verify-claim.svg` | Same query parameters and 4-gate verification as `/api/verify-claim`, always returning an XML-escaped SVG badge (`image/svg+xml; charset=utf-8`). |
| `GET /api/events` | Server-Sent Events stream: `hello` on connect, `update` when the board changes |
| `POST /api/refresh` | Refresh now (rate-limited per client) |

`GET /terminal` redirects to <https://crust.trade/terminal>, where the terminal and its GitHub session live.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` / `HOST` | `3000` / `0.0.0.0` | Listen address |
| `GITHUB_REPO` | `Solizardking/Crust` | Repo holding `bounties/ledger.json` |
| `LEDGER_REF` | `main` | Branch or commit to read the ledger from |
| `GITHUB_TOKEN` | unset | Optional read-only token for higher API limits |
| `LEDGER_REMOTE` | `1` | Set `0` to serve only the local ledger file |
| `LEDGER_PATH` | auto | Explicit ledger file (`../bounties/ledger.json`, then `data/ledger.json`) |
| `SYNC_INTERVAL_MS` | `60000` | Cache lifetime / refresh interval |
| `REFRESH_RATE_LIMIT` | `6` | `POST /api/refresh` calls per client per minute |
| `VERIFY_RATE_LIMIT` | `15` | `GET /api/verify-claim` and `.svg` calls per client per minute (separate bucket from `/api/refresh`) |

## Claim verification gate

`GET /api/verify-claim` and `GET /api/verify-claim.svg` run a fail-closed,
zero-dependency check (`verify-claim.mjs`) across four gates only:

1. `fork` — claimant owns a genuine fork of `Solizardking/Crust` (probes PR head repo, `/repos/{user}/Crust`, and paginated `/forks`).
2. `pr_from_fork` — PR author matches claimant, base is `Solizardking/Crust`, head repo is a non-deleted fork owned by claimant whose parent is `Solizardking/Crust`.
3. `activated` — an authorized maintainer (`OWNER`, `MEMBER`, or `COLLABORATOR`) posted a positive activation comment for `@claimant` on the issue (ignoring quoted/code blocks, wrong slot IDs, and refusal/redirect comments). Cross-checks `ledger.json` slot owner when a slot ID is provided.
4. `signoff` — every commit across all paginated PR commit pages includes a valid `Signed-off-by: Name <email>` trailer.

No repository star check is performed. Successful checks are cached in memory
for 30 seconds (bounded to 500 entries; bypassed with `?refresh=1`). Reports
with API or network errors are never cached and always return `eligible: false`.

## Claims

Winners of accepted bounties can claim at `/claim`, and the maintainer reviews claims at `/review`.
**This never sends a payment.** Claims stay closed until every setting below is present.

| Variable | Meaning |
| --- | --- |
| `SITE_URL` | `https://bounty.crust.trade` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | A GitHub OAuth app with callback URL `https://bounty.crust.trade/auth/callback`. It asks for no scopes. |
| `CLAIMS_KEY` | 64 hex characters, from `openssl rand -hex 32`. Keep a copy somewhere safe: without it, saved claims cannot be read. |
| `CLAIMS_OWNER_ID` | Numeric GitHub ID of the only account that can open `/review`. |
| `CLAIMS_DIR` | A folder on a persistent volume. Without a volume, a redeploy deletes the claims. |
| `CLAIMS_EMAIL` | Optional contact address, shown only to signed-in winners. |

- A slot can be claimed only when it is `accepted` in the ledger on GitHub and its `contributor_id` equals the
  signed-in account's ID. Take the ID from the contributor's own comment on the issue (`user.id` in the GitHub API), so a
  renamed or reused username cannot claim.
- For slots whose published terms require it, before claiming the signed-in account must have starred and forked `Solizardking/Crust`. The server checks this
  with GitHub (`/api/claims/me` returns `github_checks`; `?refresh=1` re-checks), and `POST /api/claims/...` answers 403
  if either is missing and required for the slot. The immutable slot policy in the ledger uses `claim_require_star_and_fork: false` for originally exempt slots; missing values default to required. Accepted status, numeric GitHub identity, and maintainer review remain mandatory on all slots. For this, the GitHub token (no scopes, public data only) is kept encrypted in the HttpOnly
  session cookie for an hour and is never sent to the page. If the token cannot be used, the public starred list and
  the repository's fork list are checked instead.
- After a claim is submitted, `/claim` shows a **Share on X** link that tags @crustlanguage. It names the slots and
  reward, never the payout address.
- Claims are kept in one AES-256-GCM encrypted file and deleted 30 days after the slot is marked paid. Run one replica only.
- If the file cannot be decrypted, the server stops instead of starting empty.
- On Railway, a volume belongs to root and this image does not run as root, so set `RAILWAY_RUN_UID=0`.

## contribute.crust.trade

The same service answers on `contribute.crust.trade` and opens `/contribute` there: open slots, contributors, and the
signed-in contributor's own slots. The page is also at `bounty.crust.trade/contribute`.

GitHub sends a sign-in back only to the callback URL set in the OAuth app, or a subdomain of it. So by default, signing in from
`contribute.crust.trade` moves the visitor to `SITE_URL`, where they stay signed in. To keep them on `contribute.crust.trade`:

1. In the GitHub OAuth app, change the callback URL to `https://crust.trade/auth/callback`. That covers both subdomains.
2. Set `CONTRIBUTE_LOGIN=1` on the service.

## Deploy

See [docs/bounty-payout-setup.md](../docs/bounty-payout-setup.md#4-deploy-bountycrusttrade-on-railway-and-point-dns).
`Dockerfile` builds from the repo root (`-f bounty-site/Dockerfile`) or from
`bounty-site/` as the context. `railway.json` sets the health check.

Claim collection defaults closed for every contributor. Set `CLAIMS_ALLOWED_CONTRIBUTOR_IDS` to an explicitly approved comma-separated cohort of numeric GitHub IDs. `CLAIMS_UNIVERSAL_OPEN=1` is an explicit owner-controlled global switch, not a date or ledger-count trigger. Existing accepted and submitted records remain unchanged. Do not configure either setting before the owner announces the window.
