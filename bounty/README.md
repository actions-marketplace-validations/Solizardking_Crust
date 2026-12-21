# Review-only payout CI

The bounty is draft and unfunded. This workflow creates a review record, never
a transfer or an executable transaction. Do not add private keys, signing
credentials, wallet JSON, or private RPC credentials to GitHub for this flow.
Use your own verified RPC or explorer separately to check the treasury and
payment, then sign in your multisig wallet.

## Operator setup

1. Approve the bounty terms and fund the dedicated vault separately. In
   repository settings create the `bounty-review` environment, restrict its
   deployment branches to protected `main`, require an independent reviewer
   and prevent self-review if your GitHub plan supports those controls. Protect
   changes to the workflow and claim manifest with required review. The YAML
   does not create or verify those GitHub settings. If you cannot configure
   them, leave the cloud workflow disabled and use the validator locally.
2. Leave `BOUNTY_REVIEW_ENABLED` unset until the above controls are verified,
   then set it to `1` as an environment variable (not a secret). Do not set it
   as a repository-wide variable.
3. Collect the claim privately. Only use **public mode with the winner's
   consent** to link their public receiving address and claim. Otherwise do
   not commit the manifest or publish an Actions artifact; use the local
   validator with a private file instead. No sensitive report content belongs
   in the manifest.
4. On protected main, `bounty/approved-claim.json` has exactly these fields:
   `id` (CRUST-REPLAY-01), `status` (reviewed), `network` (mainnet-beta),
   `treasury` and `recipient` (public addresses), `lamports` (integer, exactly 694,200,000), `submission_sha256` (digest of reviewed submission),
   `review_commit` (full reviewed Crust commit). Verify the SHA-256 of the
   complete manifest, supply it to **Run workflow** and have the reviewer
   approve the job. No claim manifest is included by default.
5. Read the review-only JSON. Verify the funding balance, chain, address,
   amount, fee, accepted submission and prior payouts independently. CI does
   not verify any of those on-chain, prove recipient ownership, or guarantee
   a one-time payment. Its concurrency guard only serializes runs. Have the
   sponsor manually sign the exact payout and record its finalized signature
   once, with the claimant's publication consent.

Local validation, with the reviewed manifest kept outside the repository:

```sh
python -m unittest scripts.test_bounty_prepare
python scripts/bounty_prepare.py /path/to/private-reviewed-claim.json \
  --sha256 REVIEWED_MANIFEST_SHA256 --out /path/to/new-review.json
```
