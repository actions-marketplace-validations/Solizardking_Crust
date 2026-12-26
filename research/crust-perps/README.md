# Crust Perps — offline reproducible research foundation

Status: draft research lane, 2026-12-26. This is not a trading agent, not a
live router, and not a deployed-code proof. All markets, lots, ticks, fees and
funding rates are invented. Identifiers start with `FICT:`.

The research plan asked for Solana perpetuals work that can be replayed from
source. This directory is the first offline slice: fictional fee and funding
accounting, deterministic event replay, a local host benchmark, a static
evidence view, and funded developer tracks `PERPS-01` through `PERPS-05`.

## Labels (kept distinct)

| Label | What it names here | What it is not |
| --- | --- | --- |
| **Source** | `.crust` models and `integer_ref.py` | A compiled program or a venue |
| **Model** | Offline fictional accounting and event admission | A live protocol, quote, or custody system |
| **Artifact** | Local JSON receipts, the synthetic tape, and the static HTML view | A deployed-code proof or an sBPF ELF |

A matching receipt is not a proof of deployed code. A Crust interpreter result
is not a LiteSVM measurement. An independent integer check is not a Lean theorem.

## What is implemented

1. Checked-arithmetic Crust models for fictional fee and funding accounting,
   with floor rounding and remainder numerators kept separate.
2. An independent integer reference that does not import Crust.
3. Deterministic event and replay schemas with strict sequence and timestamp
   order, explicit rejection codes, bounded inputs, and structured failures.
4. A local benchmark that times compile, parse, arithmetic, replay and
   serialization on one synthetic tape. Compile and replay timings are separate.
5. A static evidence view of fictional book stats, mock fee/funding receipts,
   and provenance hashes.

## Replay

From the repository root, Python 3.10 or newer, no network:

```sh
sh research/crust-perps/check.sh
```

Individual commands:

```sh
python3 -m compiler check research/crust-perps/models/accounting.crust
python3 -m compiler check research/crust-perps/models/events.crust
python3 research/crust-perps/parity.py
python3 research/crust-perps/replay.py
python3 research/crust-perps/replay.py --negative
python3 research/crust-perps/bench.py --smoke
python3 research/crust-perps/evidence/render.py
python3 research/crust-perps/test_perps.py
python3 research/crust-perps/litesvm_replay.py
```

LiteSVM replay needs `solders==0.29.0`. Full `accounting.crust` and `events.crust` do not lower to current sBPF targets; the harness records that and replays the one-function wide kernels plus Imperial `wide_fee.crust`.

Open [`evidence/index.html`](evidence/index.html) locally. The page is static
and labeled synthetic/offline.

## Units and conservation

- `lots` and `ticks` are positive integers within stated bounds.
- Notional quote atoms = `lots * ticks`.
- Fee = `floor(notional * fee_bps / 10_000)`; remainder numerator stays unallocated.
- Funding = `floor(notional * funding_ppm / 1_000_000)`; remainder numerator stays with the payer.
- Canonical record schema: [`schemas/accounting-record.schema.json`](schemas/accounting-record.schema.json) (`crust-perps-accounting-record/v1`), shared with Imperial research MCP lookup.
- ABI / Anchor / Codama: [`abi/`](abi/README.md).
- Closed-book conservation: `long_cash + short_cash + fee_pot` is unchanged
  when a fee moves to the fee pot or funding moves between the two fictional sides.

## Guardrails

- No real positions, trading advice, keys, orders, signing, broadcast, funding,
  deployment, or trade placement.
- No mainnet, testnet, or public trading endpoint is called.
- No security challenge, exploit replay, or target-specific vulnerability research.
- Protocol-specific venue models stay independent of these files.
- The owner Imperial adapter described in the research plan (`imperial.md`) is
  not present in this checkout. This lane does not invent that adapter.

## Funded tracks

See [`tracks/README.md`](tracks/README.md). Each of `PERPS-01` … `PERPS-05` is
funded in `bounties/ledger.json` at **0.25 SOL** (1.25 SOL total). The slots
are open for activation and unpaid. A commitment is not escrow and not a
payment.

Claims go only through
[https://crust.trade/claim](https://crust.trade/claim) /
[https://bounty.crust.trade](https://bounty.crust.trade) under the original
terms: no DMs, one active slot per account, prospective star/fork disclosure
when activated, and no retroactive changes. No security challenge, exploit
replay, or live mainnet signing, broadcast, or trading.

## Related public references (documents only)

- [Solizardking/percolator-crust](https://github.com/Solizardking/percolator-crust): proof-oriented model ports. This lane copies no AnTT or Lean sources.
- [Solizardking/lean-solana-client](https://github.com/Solizardking/lean-solana-client): experimental Lean client research. This lane copies no client code.
- Existing Crust conservation fixture: [`conformance/conservation/`](../../conformance/conservation/README.md).

## License and AI

Apache 2.0, same as the rest of the open Crust research tree. See
[`LICENSING.md`](../../LICENSING.md). This draft was prepared with AI assistance
(Grok / Cursor cloud agent). Recorded counts and hashes come from local runs.
