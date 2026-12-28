# IMP-07 - fictional pairs-market model (native Crust)

Offline teaching pack for IMP-07: fictional pair records and pure display helpers in native
Crust, checked against an independent integer reference.

Independent research. Not affiliated with, endorsed by or partnered with Imperial. Fictional
and synthetic throughout: no live venue data, no real market, no trading, no transaction
construction, no signing, no funds.

## What is here

| File | What it is |
| --- | --- |
| `NOTES.md` | the written specification: units, status codes, statements, what is not claimed |
| `pairs_model.crust` | the Crust model: pair status, display scaling, tick and lot rounding, notional |
| `program/pairs_catalog.crust` | native Crust display-catalog program, proved |
| `program/broken/*.crust` | four deliberately broken variants the prover must refuse |
| `reference_pairs.py` | independent Python integer reference, written from `NOTES.md` |
| `fixtures_pairs.json` | 22 synthetic cases: valid and invalid inputs |
| `results_pairs.json` | pinned model and reference results for every case |
| `proof_results_pairs.json` | pinned proof and determinism summary |
| `SOURCES-PAIRS.md` | documented sources, pins, and what is marked unknown |
| `AI-DISCLOSURE.md` | AI assistance disclosure |

## Run it

From the repository root, Python 3.10+:

```sh
python3 research/imperial-crust/pairs/run_pairs.py --check
python3 research/imperial-crust/pairs/check_program_pairs.py --check
```

Rebuild the proof parts one at a time (each is a separate invocation):

```sh
python3 research/imperial-crust/pairs/check_program_pairs.py --part good
python3 research/imperial-crust/pairs/check_program_pairs.py --part good-2
python3 research/imperial-crust/pairs/check_program_pairs.py --part broken_same_asset
python3 research/imperial-crust/pairs/check_program_pairs.py --part broken_tick_zero
python3 research/imperial-crust/pairs/check_program_pairs.py --part broken_uncapped_display
python3 research/imperial-crust/pairs/check_program_pairs.py --part broken_scale_zero
```

## Recorded results

Model against the independent reference, 22 synthetic cases:

- 22 cases, 7 accepted, 15 refused, every case agrees between the Crust model and the
  reference (`results_pairs.json`).

Program, on the Crust toolchain pinned in `SOURCES-PAIRS.md`:

- good program: **proved**, 19 of 19 rules, ELF **3624 bytes**, sha256
  `98fb4cc289db46ccdff9ae3e63be2b44af21afd2163b3645bebe17c37e2ea776`
- two independent builds: identical ELF bytes and identical receipts (ignoring the wall-clock
  `seconds` field)
- four broken variants, each refused with the rule it was built to break:

| Variant | First refused rule |
| --- | --- |
| `broken_same_asset` | `always base_id != quote_id` |
| `broken_tick_zero` | `always tick > 0 && lot > 0` |
| `broken_uncapped_display` | `ensure pair.last_shown <= 4294967295` |
| `broken_scale_zero` | `always price_scale > 0 && size_scale > 0` |

## Limits

- The proofs cover the five written rules and the written ensures, and nothing else. A rule
  that is not written is not checked.
- The model is total on the stated domain; behaviour outside `MAX` is refused, not modelled.
- No live API was called and no live value is claimed. Integer wire scales are not published
  in the documentation read, so both scales are stated inputs of the model.
- This is a display catalog: it stores what a reader would be shown. It does not quote, price,
  match, settle, or move anything.
