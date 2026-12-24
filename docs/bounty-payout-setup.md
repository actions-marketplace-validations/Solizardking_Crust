# Bounty board and payout setup

This guide is for the repository owner. It covers the living bounty board
([BOUNTIES.md](../BOUNTIES.md)), the `bounty.crust.trade` site in [`bounty-site/`](../bounty-site),
and the guarded payout workflow.

Nothing here is enabled by committing these files. The payout workflow cannot
send anything until the protected environment and its secret exist, and it runs
as a dry run unless a maintainer explicitly turns dry run off.

## How the pieces fit

| Piece | Path | What it does |
| --- | --- | --- |
| Ledger | `bounties/ledger.json` | Canonical list of bounty slots: status, contributor, reward, payout receipt. Maintainers edit status and acceptance here. |
| Board sync | `scripts/sync_bounty_board.py` | Pulls live issue state, labels, comments and linked PRs from GitHub and regenerates `BOUNTIES.md` and `bounty-site/data/ledger.json`. Never changes slot status or payout fields. |
| Sync workflow | `.github/workflows/bounty-board-sync.yml` | Runs on issue, comment and PR events, every 15 minutes, and on demand. Commits only when something changed. |
| Site | `bounty-site/` | Node.js backend + frontend for `bounty.crust.trade`, ready for Railway. |
| Payout runner | `scripts/bounty_payout.mjs` | Validates a payout against the ledger and caps; dry run by default. |
| Payout workflow | `.github/workflows/bounty-payout.yml` | `workflow_dispatch` only, gated by the `bounty-payout` environment. |

Slot statuses: `open` (available to earn), `active` (activated for a contributor),
`accepted` (reviewed and accepted, payout pending), `paid` (sent, with `tx_signature`).

When you activate a slot, set `contributor_id` next to `contributor`. The claim page matches winners by that
numeric GitHub account ID. See [Claims](../bounty-site/README.md#claims).

To record an acceptance, set the slot's `status` to `accepted` (and `stage` to
`accepted_awaiting_address`) in `bounties/ledger.json`, then run
`python3 scripts/sync_bounty_board.py --offline`.

## 1. Create a dedicated low-balance hot wallet

- Create a **new** wallet used only for bounty payouts. Never use the main
  treasury, a multisig vault key, or any wallet that holds other funds.
- Fund it with only what upcoming payouts need (for example the unpaid total
  plus a small fee buffer), and top it up as needed.
- Keep its secret key out of chat, issues, commits and logs. The repository's
  `.gitignore` already ignores common keypair file names, but do not create
  such files inside the checkout at all.
- Record only the wallet's **public** address for your own reconciliation.

## 2. Create the protected `bounty-payout` GitHub Environment

1. Repository **Settings → Environments → New environment**, name it `bounty-payout`.
2. Under **Deployment protection rules**, enable **Required reviewers** and add
   yourself (and any trusted maintainer). Enable **Prevent self-review** if your
   plan offers it.
3. Under **Deployment branches and tags**, choose **Selected branches** and allow
   only `main`.
4. Add an **environment secret** named `BOUNTY_PAYOUT_KEYPAIR` with the payout
   wallet's secret key, either as a JSON byte array (`[12,34,...]`) or as the
   base58 secret key exported by Phantom. Use an environment secret, not a
   repository secret, so it is only available after approval.
5. Optional: add an environment secret `SOLANA_RPC_URL` with a private RPC
   endpoint. Otherwise public mainnet-beta RPC is used.
6. Optional caps: the runner refuses any single payout above `MAX_PAYOUT_SOL`
   (default `0.5`) or `MAX_PAYOUT_USDC` (default `100`), and above the slot's
   ledger reward. Set them as environment variables if you want different caps.

Also protect `main` and the workflow files with required reviews, so the payout
workflow itself cannot be changed without review.

## 3. Dry run first, then a real payout

1. Make sure the slot is `accepted` in `bounties/ledger.json` on `main`.
2. **Actions → Bounty payout → Run workflow**. Fill in `slot_id`,
   `recipient_address` (the address the contributor confirmed privately),
   `asset` and `amount`. Leave **dry_run = true**.
3. Approve the environment deployment if asked, then open the run summary and
   check the JSON plan: slot, recipient, asset, base units and instructions.
   A dry run never signs or broadcasts.
4. Local dry run, equivalent:

   ```sh
   cd scripts/bounty-payout && npm ci && cd ../..
   node scripts/bounty_payout.mjs --slot-id crust-235-1 --recipient <BASE58_ADDRESS> --amount 0.25 --asset SOL
   ```

5. For the real payout, run the workflow again with **dry_run = false**. After
   approval, the runner checks the payer balance, sends and confirms the
   transfer, marks the slot `paid` with `tx_signature`, `paid_at`,
   `paid_asset` and `paid_amount`, refreshes `BOUNTIES.md`, commits both, and
   (if `post_issue_comment` is true) posts the Solscan receipt on the issue.
   For a slot in another repository (`issue_repo` in the ledger), the job's token can't
   comment there. The receipt text goes in the job summary for you to post by hand.

The runner refuses: invalid recipient addresses, unknown slots, slots that are
not `accepted` (unless `--force-status` is passed on the command line), slots
already `paid` or with a recorded `tx_signature`, and amounts over the cap or
over the slot reward.

## 4. Deploy `bounty.crust.trade` on Railway and point DNS

1. In Railway, create a new service in the Crust project from the
   `Solizardking/Crust` GitHub repo.
2. Set the service **Root Directory** to `bounty-site`. The
   `bounty-site/railway.json` config builds `bounty-site/Dockerfile` (which also
   works when built from the repo root with `-f bounty-site/Dockerfile`), checks
   `/api/health`, and restarts on failure.
3. Optional variables: `GITHUB_REPO=Solizardking/Crust`, `LEDGER_REF=main`, and
   `GITHUB_TOKEN` (a read-only token raises the GitHub API rate limit). Without
   them the service reads `bounties/ledger.json` from `main` on GitHub, with the
   bundled copy as fallback, and refreshes about every minute.
4. Generate a Railway domain and confirm `/api/health` and `/` respond.
5. In the service's **Settings → Networking → Custom Domain**, add
   `bounty.crust.trade`. Railway shows the CNAME target.
6. In the Cloudflare zone for `crust.trade`, add a `CNAME` record named
   `bounty` pointing at that Railway target. Start with DNS only (grey cloud) if
   Railway asks for certificate validation, then enable the proxy if desired.
7. Check `https://bounty.crust.trade/api/health`.

Deploying and changing DNS need the owner's approval; nothing in this repository
does either automatically.
