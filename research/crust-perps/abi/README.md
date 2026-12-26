# Shared Crust perps-accounting ABI

This folder holds the research mapping of one fixed-point record used by
`research/crust-perps` and `research/imperial-crust`.

- Canonical schema: [`../schemas/accounting-record.schema.json`](../schemas/accounting-record.schema.json)
- ABI manifest: `perps-accounting.abi.json` (`crust/anchor-abi/v1`)
- Anchor IDL: `perps-accounting.anchor.json`
- Codama IDL: `perps-accounting.codama.json`

Regenerate:

```sh
python3 research/crust-perps/abi/export_idl.py
python3 -m crustcli idl-export research/crust-perps/abi/perps-accounting.abi.json --format anchor
```

The three lane signatures stay distinct and are named on the canonical
record: PERPS `(lots, ticks, fee_bps, funding_ppm)`, Imperial costs
`(notional_micro, fee_bps, builder_bps, rate_e9, seconds)`, and wide fee
`(notional_micro, fee_bps, scale)`. Mixing `notional_atoms` with
`notional_micro` without an explicit conversion is out of contract.

This ABI is not a deployed program, live router, or venue encoding.
