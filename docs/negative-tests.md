# Negative tests: the good program proves, the broken ones must not

`tools/negative_tests.py` is the standing harness for a pattern every
proved program in this repository should ship with: alongside the good
program, ship variants that keep the same stated rules but break one
mechanism each, and require the prover to refuse every variant.

A proof of the good program alone shows the prover accepts it. It does
not show the prover would catch the program being wrong. If a variant
with a real flaw still proves, then either the variant is not actually
broken or the stated rules do not pin the mechanism they claim to pin
-- and the good program's proof is worth less than it looks. The
harness makes that check mechanical and repeatable.

The pattern was first written for the MB-01 rescue-refund program
(PR #446) as a one-off script, `docs/rescue-refund-check.py`. The
harness generalises that script: the verdict rules are identical, but
the programs under test are declared as data in
`tools/negative-tests.json`, so a new program's negative tests are a
manifest entry, not another checker.

## Declaring a case

Add one entry to `tools/negative-tests.json`:

```json
{
  "name": "my-program",
  "good": {"path": "examples/programs/my_program.crust"},
  "variants": [
    {"path": "examples/my-program/broken_pays_caller.crust",
     "flaw": "refund pays whatever account the caller passes",
     "first_broken_contains": "to.address == old(position.escrow)"}
  ]
}
```

- `good.path` -- the program that must prove. Its expectation is
  always "proved"; there is no field to change that.
- `variants` -- at least one. Each variant keeps the good program's
  stated rules and breaks exactly one mechanism. A variant that breaks
  two things, or also edits the stated rules, proves nothing about
  either mechanism.
- `flaw` -- the one broken mechanism, in your words. Required: a
  variant nobody can describe is a variant nobody reviewed.
- `first_broken_contains` -- optional but recommended: a substring of
  the first BROKEN rule the prover must report for this variant. This
  pins the *reason* for the refusal. Without it, a variant refused
  because of an unrelated typo somewhere else passes the check by
  accident.

## Running it

```sh
python3 -m pip install z3-solver==5.5.0   # once, see write-a-program.md
python3 tools/negative_tests.py                    # every case
python3 tools/negative_tests.py --case rescue-refund
python3 tools/negative_tests.py --report-file report.json
```

Each program takes roughly 40 seconds to prove or refuse, so a
five-program case takes about three minutes. Exit codes: 0 when every
declared verdict matched, 1 on a verdict mismatch or a declared file
missing, 2 on usage or manifest errors.

## How a verdict is read

The harness runs `crust program <file>` per program, exactly as the
original checker did:

- **proved** -- exit 0, a `: PROVED.` line, and no BROKEN anywhere in
  the output.
- **refused** -- non-zero exit and at least one line starting with
  `BROKEN`; those lines are the rules the prover shows broken, and
  the first one is compared against `first_broken_contains` when the
  manifest pins it.
- **unexpected** -- anything else: a crash, a compile error, a clean
  exit with no PROVED line, a proved run that also prints BROKEN. An
  unexpected verdict fails the case. It is never silently read as the
  nearer of proved/refused.

## What this does not do

The harness observes and compares the prover's verdicts; it adds no
evidence of its own and widens no claim. What a case's verdicts mean
is what `crust program` means for that program -- model/program-level
evidence, labelled as the case's own docs label it. The harness makes
no bytecode-level or on-chain claim, and a green harness run is not a
substitute for the case's own evidence write-up.
