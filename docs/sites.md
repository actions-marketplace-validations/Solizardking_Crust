# crust.trade, Studio, the installer and MCP

One process serves every public Crust site. `studio/gateway.py` picks the site from the host name.

| Address | What it serves |
| --- | --- |
| `https://crust.trade` | The website in `site/`, plus `/SKILL.md`, `/CRUST.md`, `/llms.txt` and `/install.sh` |
| `https://crust.trade/mcp` | The public MCP server. POST only |
| `https://studio.crust.trade` | Crust Studio |
| `https://benchmarks.crust.trade` | `site/benchmarks.html`, the live benchmark page |
| `https://install.crust.trade` | `install.sh`, as plain text |

These have their own servers, and crust.trade only links to them: `launch.crust.trade`, `anton.crust.trade` and `percolator.crust.trade`.

Any other host gets Studio, as before. The other hosts expose no Studio API. They answer `GET /api/health`, and `crust.trade` also takes `POST /mcp`.

## Run it locally

```sh
python3 -m studio                  # Studio on http://127.0.0.1:8040
python3 -m studio --site landing   # the website
```

## Live benchmarks

The page has no server of its own. The visitor's browser reads public GitHub data:

1. The [benchmark loop](../BENCHMARK.md#the-loop) runs on `main` every six hours and after compiler changes.
2. Its `publish` job runs `native/bench_publish.py` and pushes `latest.json` and `history.json` to the `benchmark-data` branch.
3. The page reads that branch, the receipts and `BENCHMARK.md` on `main`, and workflow status from the Actions API. It checks for a new run every two minutes, and shows job progress while one is running.

GitHub allows 60 anonymous API calls an hour for each network. If that runs out, the page keeps its numbers and waits for the limit to reset. The `publish` job needs no secret, but the repository must let workflows ask for `contents: write`.

## Files with a second copy

`site/` can also be served as plain files, so it holds copies that tests keep identical:

```sh
cp SKILL.md install.sh site/
cp CRUST.md site/CRUST.md && cp CRUST.md site/crust.md
python3 -m studio.toolchain > site/programs.json
```

Served as plain files, the live build panel on the home page says that the compiler did not answer. The rest works.

## Deploy on Render

`render.yaml` describes the service. It uses the `Dockerfile`, checks `/api/health`, and lists the domains.

1. Add `crust.trade`, `studio.crust.trade`, `benchmarks.crust.trade` and `install.crust.trade` to the service under **Settings, Custom Domains**. Render adds `www.crust.trade` for you.
2. In Cloudflare DNS, add a `CNAME` for `@`, `studio`, `benchmarks` and `install`, each pointing to the service's `onrender.com` name. Set each one to **DNS only** until Render shows its certificate.
3. Set `GITHUB_OAUTH_REDIRECT_URI` to `https://studio.crust.trade/oauth/redirect`, and set the same address as the callback URL of the OAuth app that `GITHUB_CLIENT_ID` names (GitHub, Settings, Developer settings, OAuth Apps). It is separate from the GitHub App. Sign-in needs both.
4. Only if you want GitHub webhooks: put the same random value in `GITHUB_APP_WEBHOOK_SECRET` on Render and in the GitHub App's webhook secret. The hosted Studio refuses webhooks without it.

Then check it:

```sh
curl -fsS https://crust.trade/api/health
curl -fsS https://studio.crust.trade/api/health
curl -fsSL https://install.crust.trade | head -5
curl -fsS https://crust.trade/mcp -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"crust_devnet_compare","arguments":{"program":"token"}}}'
```

## Limits

- Check, compile and compare share a limit of 60 calls a minute for each caller. Behind Render the caller comes from `CF-Connecting-IP`, and behind Railway from `X-Real-IP`.
- `crust_devnet_compare` reads six fixed addresses from the public devnet RPC and keeps each answer for two minutes.
- MCP cannot sign, deploy, or run uploaded Python, Lean or native code.
