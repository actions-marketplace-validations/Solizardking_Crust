# LIB-03 · DEX and AMM metadata adapters

[Issue #1006](https://github.com/Solizardking/Crust/issues/1006), activated
in https://github.com/Solizardking/Crust/issues/1006#issuecomment-8162286756.
A catalog of official public Raydium, Orca, and Meteora API/IDL metadata
with pinned-source provenance, plus original offline `.crust` typed
display/serialization examples. Independent research; no affiliation
with or endorsement by Raydium, Orca, or Meteora, and no protocol code
or IDL content copied into this package.

## Support labels, stated plainly

- **Compiled natively:** `adapters.crust` — original pack/unpack,
  fee-display, and venue-classification helpers for a fictional typed
  metadata record, checked through the repository interpreter and the
  generated-Python backend against an independent plain-Python
  reference.
- **Interface-only:** the IDL metadata in `catalog.json` — program ID,
  IDL name/version/spec, source repository and commit pin, file size,
  SHA-256, and instruction/account/type/error/event counts. No client
  or CPI code is generated and no live account is decoded.
- **Unsupported:** swap execution, quoting, routing, transaction
  construction, live pool discovery, and live account decoding for
  every venue. Raydium AMM v4 / Stable AMM / Farm have no official
  Anchor IDL and are not cataloged. Meteora's `lb_clmm` program source
  is not open sourced; its published IDL and SDK are the public
  contract.

## Catalog (checked 2026-12-28)

| Code | Protocol / program | IDL version | Instructions | Accounts | IDL SHA-256 (first 12) |
| ---: | --- | --- | ---: | ---: | --- |
| 1 | Raydium `raydium_cp_swap` (CPMM) | 0.2.0 | 14 | 4 | `1202f6dc8e1c` |
| 2 | Raydium `raydium_clmm` (CLMM) | 0.1.0 | 34 | 12 | `040a8c486631` |
| 3 | Orca `whirlpool` (Whirlpools) | 0.9.0 | 66 | 12 | `f3e95ddf321d` |
| 4 | Meteora `lb_clmm` (DLMM) | 0.13.1 | 75 | 12 | `d624b991bf19` |

Pinned sources: `raydium-io/raydium-idl` at
`e7e0c96fe77bcf6a020b84a44c47a722aac8e359`
(`raydium_cpmm/raydium_cp_swap.json`, `raydium_clmm/raydium_clmm.json`;
docs https://docs.raydium.io/reference/idl);
`orca-so/whirlpools` at `044d08286c12eff1948b78f8cb692bb9e05ebdcd`,
whose `idl/README.md` points to the SDK package artifact rather than a
file at that source commit. Exact artifact:
https://cdn.jsdelivr.net/npm/@orca-so/whirlpools-sdk@0.22.0/dist/artifacts/whirlpool.json
(package `@orca-so/whirlpools-sdk`, version `0.22.0`). Reproduce its
hash independently with:

    curl -sL https://cdn.jsdelivr.net/npm/@orca-so/whirlpools-sdk@0.22.0/dist/artifacts/whirlpool.json | sha256sum
    # expect f3e95ddf321d24b71ce56f5ba842055899f32a1feee3be9f0d3ccf2bd6a55bb8

(docs https://docs.orca.so/developers/resources/idl);
`MeteoraAg/dlmm-sdk` at `c610c1ad0502caff43ddd88f63f669e7ba1fa91d`
(`idls/dlmm.json`; docs https://docs.meteora.ag/developer-guides/dlmm).
Full hashes, byte sizes, program IDs, and counts are in
`catalog.json`. IDLs change over time; these pins are the exact files
read for this catalog, and a reader can re-fetch each pinned file and
verify its SHA-256.

## Fictional typed examples

Venue codes 1–4 are this package's own catalog codes, not on-chain
values. Each example record `(venue, fee_bps, spacing, decimals)` uses
invented display values, packs into one `u64`
(`venue | fee_bps<<8 | spacing<<24 | decimals<<40`), serializes as 8
little-endian bytes, and unpacks back exactly. Out-of-range records
(unknown venue, fee over 10000 bps, decimals over 18) are refused by
checked assertions, and the receipt records those negative controls.

## Reproduce offline

From the repository root, Python 3.10+ and the standard library only.
No downloads, accounts, credentials, RPC, or network; the catalog was
pinned when authored and the replay does not re-fetch it.

    python3 -m compiler check research/lib03/adapters.crust
    python3 -m unittest -v research.lib03.test_lib03
    python3 -m research.lib03.replay

Base commit: `6a8217fbbb3b2ce4ff1dffd0f6ee31006a5a2163`. The replay
prints the deterministic receipt in `receipt.json`.

## Limitations

- Metadata catalog only: counts and hashes describe the pinned IDL
  files at check time; they do not prove any deployed program matches
  its IDL, and IDLs can lag or lead deployments.
- The fictional record format is an educational display/serialization
  example. It is not any protocol's account layout, instruction
  encoding, or fee schedule, and must not be used to build
  transactions.
- No live trading, signing, deployment, fund movement, protocol
  reverse engineering, or exploit testing.

## AI disclosure

Muse (AI assistant) drafted and built this package for
@tabitha45567-lgtm, including the catalog, Crust module, fixtures,
tests, and this README, and disclosed AI use in the activation request
and confirmation. Human maintainer review is requested; no separate
human review is claimed.
