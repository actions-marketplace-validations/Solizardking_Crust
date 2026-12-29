# LIB-06 · What can be reproduced from the first five library submissions?

[Assignment #1009](https://github.com/Solizardking/Crust/issues/1009#issuecomment-8167903452) · [activation #1080](https://github.com/Solizardking/Crust/pull/1080) · [reviewed tree](https://github.com/Solizardking/Crust/tree/d68a9372b06a9067839ea989e3cd70a25b4f983f)

**One broken reproduction command.** LIB-02's published native verifier stops
at comparison 21. All five file digests in its receipt match. The mismatch
is between the names requested by the verifier and those exported by the
module. Keep the existing independent scalar evidence separate from the
claim that this particular script reproduces 41 comparisons.

## Reproduce offline

Start in the PR root with the reviewed commit already available locally,
Git and Python 3.11 or 3.12. The script runs code from that snapshot,
including generated Python. Use a clean, trusted checkout. Run this block
in a POSIX shell with Python 3.11 or 3.12 available as python3.

~~~sh
(
  set -eu
  review="$PWD/research/lib06"
  tmp=$(mktemp -d)
  git worktree add --detach "$tmp/tree" d68a9372b06a9067839ea989e3cd70a25b4f983f
  trap 'git worktree remove "$tmp/tree" && rm -f "$tmp/actual.json" && rmdir "$tmp"' EXIT
  (cd "$tmp/tree" && python3 -I -B "$review/review.py") > "$tmp/actual.json"
  cmp "$review/receipt.json" "$tmp/actual.json"
)
~~~

A silent cmp confirms the [receipt](receipt.json), including the expected
failure. A different exception, changed artifact or wrong snapshot fails
verification. Three runs across CPython 3.11.15 and 3.12.13 produced SHA-256
digest `2649d24031698cd5a41e8411911818f190c9b0d9332ae9208fd8d66c219e180e`.
The receipt binds 40 tracked inputs and lists the four ID joins.

## Results by input

| Slot and PR | Observed locally | Boundary |
|---|---|---|
| LIB-01 #1028 | 17 tests pass. Synthetic 50-row output, sorting by 7-day transaction count and fixture digests agree. | Actual leaderboard, addresses and crosscheck inputs absent. The recorded 17 confirmed and 33 unconfirmed ranks cannot be reconstructed here. |
| LIB-02 #1021 | 8 Python tests pass. Native script **fails** after 20 comparisons. Temporary verifier passes 34 comparisons and both overflow checks. | Python serializers and scalar Crust functions have separate coverage. |
| LIB-03 #1030 | 4 tests pass. Byte-identical receipt. Independently packed all four fictional records as little-endian BHHB plus two zero bytes. | Four interface descriptions. The synthetic display records exercise no protocol layouts. |
| LIB-04 #1022 | 13 tests pass across three fixtures. All nine manifest hashes and eight receipt hashes match. 733 comparisons per backend and 14 trap checks pass. CLI-generated Python digest matches. | Display only. The recorded compiler digest predates the review tree, as in LIB-05. DFlow and OKX are names only. |
| LIB-05 #1014 | Four displays and the scalar, scale, label and refusal checks reproduce on both backends. **Receipt differs** only at sha256.compiler. | The recorded b1eef74c… becomes 619097b7… on this snapshot. Typed IR, generated Python, module, runner and fixtures match. Preserve both compiler pins. |

### Reproduce and isolate the LIB-02 failure

From the review snapshot root, run
`python3 -B research/lib-02-solana-spl-types/verify_native.py`.
Expected by the submitted receipt: 41 comparisons and 2 traps. Observed:
`KeyError: 'no such function: is_display_decimals'`.
[The verifier](../lib-02-solana-spl-types/verify_native.py) and
[guide](../lib-02-solana-spl-types/README.md) name three predicates.
[The module](../../stdlib/solana_types.crust) exports two.

| Requested | Tested adjustment in a temporary copy |
|---|---|
| is_display_decimals | is_valid_display_decimals |
| is_spl_decimals_u8_field | is_valid_mint_decimals_field |
| is_valid_spl_decimals | Drop seven alias calls. No such export exists. |

The temporary check uses the original compiler and module. At 19 decimals
the display predicate returns false and the Mint field predicate returns
true. For an upstream correction, align the verifier and guide, then
regenerate their hashes and the count together. This review leaves all five
inputs intact.

### Integration check across LIB-02, LIB-04 and LIB-05

Seven raw amounts including 2^53+1 and the u64 maximum, each at every
scale from 0 through 18, yielded 133 exact round trips. In 54 cases the
strings differed. For 1000 at scale 3, LIB-02 and LIB-04 show `1` and
LIB-05 preserves `1.000`. Compare base units with their scale. Preserve
unknown precision as unknown: LIB-05 returns null for 105 with no scale.
The independent reference uses decimal digit insertion. This cross-check
uses the LIB-05 interpreter plus the two Python display helpers.

## Catalog, sources and rights

The [identity file](../solana-usage/programs.json) has 23 distinct IDs.
All four [IDL records](../lib03/catalog.json) join to those IDs, giving
**23 distinct IDs across 27 rows**. This counts neither completed adapters
nor top-50 coverage. Nineteen identity rows have a 40-hex revision in the
address citation. Four rely on pages alone (DFlow, Phoenix Eternal,
Jupiter v6, Meteora DLMM Pro). Nine license fields are empty. The receipt
lists them separately. A repository license does not establish IDL rights.

| Evidence in the snapshot | Interpretation |
|---|---|
| [Solscan 7D](https://solscan.io/leaderboard/program), [ProgramWatch](https://www.programwatch.dev/api-docs) | Different denominators. Follow the [usage guide](../solana-usage/README.md) on redistribution. Only synthetic ranking inputs replayed. |
| [SPL state.rs](https://github.com/solana-program/token/blob/a33cf713bb4372a7fdfd530deb43d72db6c5b939/interface/src/state.rs) | Same revision as SPL Token in LIB-01, recorded Apache-2.0. Classic 82/165-byte layouts only. |
| [Raydium IDLs](https://github.com/raydium-io/raydium-idl/tree/e7e0c96fe77bcf6a020b84a44c47a722aac8e359) | CPMM 0.2.0 and CLMM 0.1.0. Separate program and IDL repositories explain different pins. |
| [Orca source](https://github.com/orca-so/whirlpools/tree/044d08286c12eff1948b78f8cb692bb9e05ebdcd), [SDK artifact](https://cdn.jsdelivr.net/npm/@orca-so/whirlpools-sdk@0.22.0/dist/artifacts/whirlpool.json) | Whirlpool 0.9.0 comes from SDK 0.22.0. Inventory records custom source terms. |
| [Meteora SDK](https://github.com/MeteoraAg/dlmm-sdk/blob/c610c1ad0502caff43ddd88f63f669e7ba1fa91d/idls/dlmm.json) | lb_clmm 0.13.1. No license recorded for the identity. |
| [Jupiter v1](https://raw.githubusercontent.com/jup-ag/jupiter-quote-api-node/6dbd33abfaa1f495f28ad122b3c06edf4ce28360/swagger.yaml), [v2 order](https://developers.jup.ag/docs/api-reference/swap/order) | API 1.0.0, OpenAPI 3.0.2. v2 has a page date (2026-10-02) only. Factual field references, no schema redistribution assumed. |
| [TokenMetadata 1.0.1](https://docs.rs/spl-token-metadata-interface/1.0.1/spl_token_metadata_interface/state/struct.TokenMetadata.html), [Mint 2.0.0](https://docs.rs/spl-token-interface/2.0.0/spl_token_interface/state/struct.Mint.html), [Pump create](https://github.com/pump-fun/pump-public-docs/blob/e244b35ba70864c029411e81ed1bbd4dee4d2926/docs/PUMP_PROGRAM_README.md) | Both SPL references record Apache-2.0. Pump documentation has no assumed grant. Fictional labels only. |

Source references and licenses are reported from the pinned tree. External
bytes, remote IDL hashes, deployed behavior and license grants were not
independently verified. No network, accounts, signing, transaction creation,
funds, production changes or full repository suite. Original AI-assisted
review (OpenAI Codex), independent of the five input implementations.
No external code, IDLs or real ranking datasets bundled.
