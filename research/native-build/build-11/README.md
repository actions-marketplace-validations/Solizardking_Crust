# BUILD-11 - fictional equipment-loan reservation lifecycle (native Crust)

Offline teaching pack for BUILD-11: an original fictional reservation lifecycle in native
Crust, checked against an independent integer reference and proved as a native program.

Independent research. Not affiliated with, endorsed by or partnered with anyone. Fictional and
synthetic throughout: no real equipment, lender, borrower, account or asset, no network, no
transaction, no signing, no deployment, no funds.

## What is here

| File | What it is |
| --- | --- |
| `NOTES.md` | the written specification: units, states, status codes, statements, what is not claimed |
| `reservation_model.crust` | the Crust model: request, overlap, reserve, return, display scaling |
| `program/reservation_catalog.crust` | native Crust program with the invariants as `always` rules, proved |
| `program/broken/*.crust` | four deliberately broken variants the prover must refuse |
| `reference_reservations.py` | independent Python integer reference, written from `NOTES.md` |
| `fixtures_reservations.json` | 29 named synthetic cases: valid and invalid |
| `sweep_reservations.py` | fixed-seed bounded sweep over generated cases, model vs reference |
| `results_reservations.json` | pinned model and reference results for every case |
| `proof_results_reservations.json` | pinned proof and determinism summary |
| `SOURCES.md` | the compiler commit, the syntax actually used, and what is marked unknown |
| `AI-DISCLOSURE.md` | AI assistance disclosure |
| `VERIFICATION.md` | the pre-submission re-check: runs, defects found, fixes, and what is still unverified |

## Run it

From the repository root, Python 3.10+ (the prover also needs `z3-solver` pinned in
`SOURCES.md`):

```sh
python3 research/native-build/build-11/run_reservations.py --check
python3 research/native-build/build-11/sweep_reservations.py --cases 2000
python3 research/native-build/build-11/check_program_reservations.py --check
```

Rebuild the proof parts one at a time (each is a separate invocation):

```sh
python3 research/native-build/build-11/check_program_reservations.py --part good
python3 research/native-build/build-11/check_program_reservations.py --part good-2
python3 research/native-build/build-11/check_program_reservations.py --part broken_unknown_equipment
python3 research/native-build/build-11/check_program_reservations.py --part broken_zero_units
python3 research/native-build/build-11/check_program_reservations.py --part broken_window
python3 research/native-build/build-11/check_program_reservations.py --part broken_scale_zero
```

## Recorded results

Model against the independent reference, 29 synthetic cases:

- 29 cases, every case agrees between the Crust model and the reference
  (`results_reservations.json`), split by what the case returns:
  - **22 status cases** (`request_status`, `reserve_status`, `return_status`, `held_status`):
    **7 accepted, 15 refused**;
  - **7 value and overlap comparisons** (`overlaps` returns a boolean, `held_units` returns a
    quantity): no accept/refuse verdict applies, only equality against the reference.

Bounded sweep, seed 20270106, 2000 generated cases leaning on the domain boundaries:

- 2000 cases, model and reference agree, digest `24d4309f077d749097891278e6504f7e...`
  (`sweep_reservations.py --cases 2000`, deterministic).

Program, on the Crust toolchain pinned in `SOURCES.md`:

- good program: **proved, 33 of 33 rules**, ELF **3880 bytes**, sha256
  `74775a222addb112c36cba9756b7ce7388d4c2b987c5ca271ed27d8f622b58af`
- two independent builds: identical ELF bytes and identical receipts (ignoring the wall-clock
  `seconds` field)
- four broken variants, each refused with the rule it was built to break:

| Variant | First refused rule |
| --- | --- |
| `broken_unknown_equipment` | `always equipment_id > 0` |
| `broken_zero_units` | `always units > 0 && units <= total_units` |
| `broken_window` | `always end_tick > start_tick && end_tick <= 4294967295` |
| `broken_scale_zero` | `always unit_scale > 0` |

## What is not claimed

- No real reservation, lending or inventory system is modelled, and no compatibility is
  claimed with any of them.
- Nothing is deployed, signed, transferred or stored outside this repository.
- The proof covers the seven `always` rules written in the program and nothing else; a rule
  that is not written is not checked.
- Overlap in the host model is a pure function over two windows. The program records one
  reservation per account; it does not scan a collection, because the supported grammar has
  no collection type.
