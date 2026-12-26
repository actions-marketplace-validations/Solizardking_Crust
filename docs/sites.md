# crust.trade, Studio, the installer and MCP

One process serves every public Crust site. `studio/gateway.py` picks the site from the host name.

| Address | What it serves |
| --- | --- |
| `https://crust.trade` | The website in `site/`, plus `/SKILL.md`, `/CRUST.md`, `/llms.txt`, `/competition.md` and `/install.sh` |
| `https://crust.trade/mcp` | The MCP server with Clerk OAuth. POST only |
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
curl -fsS https://crust.trade/.well-known/oauth-protected-resource/mcp
curl -i https://crust.trade/mcp  # expect 401 with a Bearer challenge
```

See [Clerk OAuth rollout](mcp-clerk-oauth.md) for the authenticated client test.

## Limits

- Check, compile and compare share a limit of 60 calls a minute for each caller. Behind Render the caller comes from `CF-Connecting-IP`, and behind Railway from `X-Real-IP`.
- `crust_devnet_compare` reads six fixed addresses from the public devnet RPC and keeps each answer for two minutes.
- MCP cannot sign, deploy, or run uploaded Python, Lean or native code.
- A registered bot may call `crust_faucet_claim` for 0.25 test SOL on devnet or edgenet. Mainnet is refused. The tool never takes a private key and has no paid top-up. Claims are limited per caller, per cluster wallet, and per bot handle.

## Sign-in, Clawd and the terminal on crust.trade

These run on the service that serves `crust.trade`. Each part stays off until its variable is set, and the page says so.

| Variable | What it turns on |
| --- | --- |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | GitHub sign-in. Use a separate OAuth app with the callback URL `https://crust.trade/oauth/redirect`. It reads the public profile only. |
| `OPENROUTER_API_KEY`, `FREE_MODEL` | Clawd, the free helper on the home page. It has no tools. It needs no sign-in while `FREE_MODEL` ends in `:free`. Any other model is billed, so it then needs GitHub sign-in. |
| `XAI_API_KEY`, `XAI_MODEL` | Clawd in the terminal, on Grok, and X Search. |
| `X_SEARCH_DAILY_USD` | The most X Search may cost the site in a day, in search fees. `5` if unset, `0` switches it off. |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Takes over in the terminal when Grok does not answer. |
| `E2B_API_KEY`, `CRUST_COMPUTER_TEMPLATE` | Crust Computers. See [`e2b_runtime`](../e2b_runtime/README.md). |
| `BROWSERUSE_API_KEY` | Lets the terminal's Clawd read public web pages. |
| `HELIUS_RPC_URL`, `HELIUS_API_KEY` | Reads a connected wallet's SOL balance, after GitHub sign-in. The address of the RPC never reaches the browser. |

Any GitHub account can sign in, so limits cap the cost. They are kept in memory and start again after a restart.

| | One person | Whole site |
| --- | --- | --- |
| Free helper | 6 a minute, 40 a day | 900 a day |
| Terminal questions | 8 a minute, 60 a day | 600 a day |
| Crust Computers | 3 a day, 15 minutes each | 40 a day, 10 at once |
| X Search | 5 a day | 100 a day, and `X_SEARCH_DAILY_USD` |
| Web browsing | 3 a day, $0.25 each | 40 a day |

Every route that uses a paid key checks the GitHub session on the server, not only in the page.

X Search is billed for what it fetches: $5 per 1,000 posts and $10 per 1,000 profiles, plus tokens. Each search is held to two rounds. The server reads the real counts from xAI's reply and adds them to the day's total. A search that ends without a count is charged $0.25. The cap covers search fees, not tokens, and one search can go past it.

Clawd follows [`SOUL.md`](../SOUL.md) and answers from the documents in this repository. Set a spending limit at each provider as well.
