# Crust Solana developer practice lab

Practice with the developer-facing layer of the Anza-derived Clawd SDK. This is an offline exercise, not a fork of the Agave validator, consensus, RPC or ledger.

From the Crust checkout (Python 3.10+):

```sh
python3 -m venv .venv-practice
. .venv-practice/bin/activate
python -m pip install --only-binary=:all: -r native/requirements-replay.txt -r requirements-pq.txt
python -m native.solana_practice --out practice-receipt.json
```

Use a fresh output path each run; the lab does not overwrite receipts. Edit
`developer.crust` and rerun it to see how policy decisions change.

| Exercise | What actually runs |
| --- | --- |
| Token | Native 3,312-byte CTC1 lifecycle ELF built twice and replayed in local LiteSVM: initialize, mint, transfer, burn, and refusal cases. This is Crust Token, not SPL or Token-2022. |
| NFT | Crust model checks for one unit, zero decimals, no second issuance, and issuer authority. No Metaplex metadata or CPI. |
| Agent | Crust model checks for authority, active status, expiration and a budget. No identity registry or spending client. |
| Perps | Crust model for rounded-up opening margin and an externally supplied oracle freshness flag. No oracle reads, funding, liquidation, market or execution. |
| SDK | EdgeNet/Clawd fixture budgets, including 3,906, 8,192 and 8,193 bytes; two PDA vectors recomputed with Solders. No TxV2 construction or cluster acceptance. |
| PQ | ML-DSA-44 detached signature over the exact token ELF with a disposable in-memory key; a different scope and changed ELF are both rejected. No chain or registry check. |
| Bunker Mode | Public Bunker key shape and all eight combinations of three evidence flags. No Bunker root derivation, three-signature verification, signing service or custody. |

The NFT, agent, perps and SDK policies run through both the Crust interpreter
and the generated Python backend. A match is test evidence, not a theorem.

## Pinned SDK and Bunker references

- [SDK TxV2 policy at c37e930](https://github.com/Solizardking/clawd-chain-sdk/blob/c37e930fdb9b201272bdf33d44bcc6b19818c0f1/crust/src/txv2_policy.crust).
- [Solana v1 SDK vectors at c37e930](https://github.com/Solizardking/clawd-chain-sdk/blob/c37e930fdb9b201272bdf33d44bcc6b19818c0f1/vectors/solana-pq-key-registry-v1/official-cross-impl.json). Only the public wallet and PDA rows are extracted. The System Program ID in one vector is a test input, not a deployed registry ID.
- [Bunker fixture at 323067a](https://github.com/Solizardking/bunker-mode/blob/323067a54389c5009a6b0805c9bc0228d0184648/crates/bunker-core/tests/data/bunkr-keyfile.json). Only the format, scheme IDs, key indices, imported flags and decoded lengths are extracted. Solana registry v1 differs from the Clawd registry; the Falcon round-3 registry identifier does not imply FN-DSA signature interoperability.

For a direct policy comparison, supply `--sdk-policy /path/to/pinned-sdk/crust/src/txv2_policy.crust`. This is for the reviewed SDK source only. The receipt records its SHA-256; it does not attest the provenance of arbitrary files.

## Next ports

1. Define and test typed account layouts and CPI bindings for SPL Token and an NFT metadata program, then replay the exact artifacts locally.
2. Port one agent registry instruction with public fixture identities and a scoped Lean transition model.
3. Port a perps margin instruction against pinned account and oracle interfaces. Compare outputs with an independent model and prove bounds before adding funding or liquidation.
4. Compare against stock Agave using the exact ELF and transaction fixtures. Keep EdgeNet/PQ rehearsal separate from any mainnet release and require evidence for each supported path.
