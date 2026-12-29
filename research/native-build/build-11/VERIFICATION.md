# BUILD-11 verification log

What was checked before this pack was offered for review, how many times, and what was found
and fixed. It is written so a reviewer can see the work rather than take a claim on trust.

## 1. The two commands, run repeatedly

| Command | Runs | Result |
| --- | --- | --- |
| `run_reservations.py --check` | 3 in a row before the review pass, 1 after the fixes below, 1 after the wording fix below | `check OK: 29 cases, 22 status cases (7 accepted, 15 refused), 7 value comparisons, model and reference agree` |
| `check_program_reservations.py --check` | 3 in a row | `check OK: good proved, two builds identical, four broken variants refused` |
| `sweep_reservations.py --cases 2000` | 2 | `sweep OK: 2000 cases, model and reference agree, seed 20270106` |

## 2. Build determinism, four builds

The program was compiled four separate times: twice through `check_program_reservations.py`
(`good`, `good-2`) and twice more into separate output directories with the raw toolchain
(`./crust program ... --out-dir ...`). All four produced the same ELF:

- 3880 bytes
- sha256 `74775a222addb112c36cba9756b7ce7388d4c2b987c5ca271ed27d8f622b58af`

The two receipts compared equal after removing the wall-clock `seconds` field.

## 3. Cross-check against the issue

Every acceptance line in #1037, and where it is answered:

| Asked for | Where |
| --- | --- |
| documented state transitions | `NOTES.md`, "Lifecycle states" and "Status codes" |
| ordinary success and refusal fixtures | `fixtures_reservations.json`, 29 named cases, each naming the statement it exercises |
| exact native compiled artifact receipt for written invariants | `program/proof-reservation-parts/*/` (`proof.json`, `idl.json`, `.so`) and `proof_results_reservations.json` |
| independent arithmetic/reference replay | `reference_reservations.py`, importing no Crust code, plus the 2000-case sweep |
| deterministic hashes and commands | `README.md` "Run it", `results_reservations.json` (model, reference and fixture hashes) |
| test results and limitations | `README.md` "Recorded results" and "What is not claimed" |
| supported compiler syntax only | `SOURCES.md`, "Syntax used" |
| no real assets, accounts, network, signing, trading, deployment | `README.md` header and `NOTES.md` "What is not claimed"; no network call exists in the pack |
| DCO and AI disclosure | `AI-DISCLOSURE.md`; commits carry `Signed-off-by` |

## 4. Defects found in the review pass, and fixed

**D1 - the sweep could trap instead of refusing.** The generator fed values above `MAX` into
`held_units`, whose raw multiply then hit a u64 overflow in the interpreter. The model raised a
trap rather than returning a status. Fixed by stating the domain boundary in `NOTES.md`
(values above `MAX` are outside the domain; the two places they can arrive are refused with
codes 7 and 11), and by keeping the generator inside the stated domain while named fixtures
cover the out-of-domain cases.

**D2 - `return_status` reused the wrong code.** A `return_tick` above `MAX` returned code 11,
which the specification defines as a display-scaling overflow. That would have let a reader
mistake a tick problem for a display problem. Fixed by adding code 13 ("a tick value is above
`MAX`"), used by `return_status`, and a named fixture `ret_tick_above_max`.

**D3 - an equipment id above `MAX` was accepted.** `request_status` only refused
`equipment_id == 0`, so an id above the domain was treated as a valid equipment. The native
program refuses it (`require equipment_id <= 4294967295`), so the host model was looser than
the program it accompanies. Fixed: an id of 0 and an id above `MAX` are both "no such
equipment" (code 3), and `total_units` above `MAX` is refused as "more units than exist"
(code 5). Both have named fixtures.

**D4 - a README number was typed instead of generated.** The first draft of `README.md`
carried a placeholder sha256. It was replaced with the value read from
`proof_results_reservations.json`, and the rule that every number in the README is copied from
a pinned artifact is now stated in the pack. This is the defect class the IMP-07 and BUILD-06
packs guarded against by generating prose from results, and it is worth writing down that the
guard is needed.

**D5 - the summary line called every case accept-or-refuse.** The maintainer's review pointed
out that the README and PR summary described all 29 fixtures as accept/refuse cases. Only 22 of
them return a status; the other 7 are value and overlap comparisons (`overlaps` returns a
boolean, `held_units` returns a quantity) where accept/refuse has no meaning. Fixed in
`run_reservations.py` (the results file now records `status_cases`, `accepted`, `refused`,
`value_cases` and `value_functions` separately, schema bumped to v2), in `README.md`, and in the
PR summary. The pinned results were regenerated, and both checks re-run afterwards.

## 5. Consistency audit

A script compared the specification against the code, not by eye:

- status codes listed in `NOTES.md`: 0, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13
- status codes returned by `reservation_model.crust`: the same set, no extras, none missing
- `always` rules in the program: 7, matching the count in `README.md`
- fixture ids: 29, all unique
- README sha256, byte count and rule count: all equal to `proof_results_reservations.json`

## 6. What is still not verified

- Nothing here was run on a second machine. The pins in `SOURCES.md` are the ones this machine
  used; a reviewer on a different platform may see a different compiler build.
- The repository's CI could not be used as a second opinion: every workflow on the
  maintainer's own `main` commit currently fails to start with
  "your account is locked due to a billing issue". That is an account-level block, not a
  result about this pack.
