# BUILD-11 sources and pins

Everything below was read, not guessed. Anything that could not be confirmed is marked
**unknown** rather than inferred.

## Toolchain and repository

| Item | Pin | How it was established |
| --- | --- | --- |
| Crust repository | `Solizardking/Crust` at `1d9bc9c7255e1e058838f21fab8b9bd672d640aa` (main, 2026-12-28T21:20:53Z) | the commit the checkout was taken from |
| Crust source interpreter | the repository's own `compiler/interp.py`, imported as `compiler.interp.call` | read from the checkout |
| Native compiler entry point | `./crust program <source> --out-dir <dir> --json` | read from `crustcli/main.py` and used by `check_program_reservations.py` |
| Prover dependency | `z3-solver==5.5.0.0` (reports 5.5.0) | installed and reported by `z3.get_version_string()` |
| Python | 3.10.12 | `python3 -V` on the machine that produced the pinned results |

## Syntax used

Only grammar that already appears in the repository's own examples and in the merged IMP-07
pack: `program`, `account`, `always`, `ensure`, `require`, `instruction`, `fn`, `let`, `if`/
`else if`/`else`, `old()`, `muldiv()`, `u64` and `key` fields. No array, record, string or
collection type is used, because those are the subject of the maintainer's own compiler
milestone and are not available here.

## Domain sources

- The reservation lifecycle, its states and every status code in `NOTES.md` are **this
  pack's own definition**. They are not taken from, and not claimed to match, any real
  lending, rental or reservation product.
- No external dataset, venue, API or vendor document was read or called. Nothing about a real
  system is claimed, so there is no external version or licence to pin beyond the toolchain
  above.

## What is unknown

- Whether any real reservation system uses these states, codes or bounds: **unknown and not
  claimed**.
- Behaviour of the compiler outside the syntax listed above: **not exercised here**.
