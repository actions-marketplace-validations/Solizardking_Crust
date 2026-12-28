# set_scoreboard: Crust Anything showcase (Refs #828)

## Problem
A scoreboard for a rally-point set (table-tennis style) has a rule that is easy
to get subtly wrong: a side wins only when it has at least `target` points
**and** leads by two, and once the set is decided the final score must not
change. A board that stops at `target` regardless of the lead, or that keeps
counting after the win, records a wrong result.

## Solution
`set_scoreboard.crust` is an original program that uses synthetic data only:

- `account Board { target, score_a, score_b, decided }`
- `open(target)`: refuses `target == 0`; scores and `decided` start at 0.
- `point_a()` / `point_b()`: refuse when `decided != 0`; add one point to that
  side; set `decided = 1` exactly when that side has reached `target` and
  leads by two.
- Rules: `decided <= 1`; `decided == 1` if and only if one side has reached
  the target and leads by two (written as two `always` rules); `target`
  never changes; each point adds exactly one to its own side and leaves the
  other side unchanged; `open` leaves scores and `decided` at 0.

This is not an inventory counter, a points/rewards calculator, a task state
machine, a subscription ledger, a fixed-point library, a ticket reservation, a
byte parser, a pool or a batch ledger (BUILD-01..09), and it is not the
`pantry_counter` showcase (#831).

## Files
| File | Purpose |
| --- | --- |
| `set_scoreboard.crust` | the program and its rules |
| `expected/set_scoreboard.proof.json` | Z3 proof receipt from the pinned run |
| `expected/set_scoreboard.idl.json` | Anchor-format IDL |
| `test_set_scoreboard.py` | replays the compiled ELF in a local LiteSVM (via `solders`) and compares every step with an independent integer reference |
| `broken_no_decided_guard.crust` | negative control: `point_a` skips the `decided == 0` check |
| `broken_never_decided.crust` | negative control: `point_a` never sets `decided = 1` |
| `broken_win_by_one.crust` | negative control: `point_b` treats a lead of one as a win |
| `check_broken.py` | runs the prover on the three broken variants and requires NOT PROVED |

## Pinned versions
| Item | Value |
| --- | --- |
| Base commit (`upstream/main`) | `000753dcc3309812e7de80765122daeaee5fbf6e` |
| Crust | 0.1.0 |
| compiler SHA-256 (from receipt) | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` |
| Z3 | 5.5.0 (`z3-solver==5.5.0.0` from `native/requirements-install.lock`) |
| solders (LiteSVM) | 0.29.0 (same lock file) |
| Python | 3.13.5, Linux x86-64 |

Install the pinned dependencies once, from the repository root:

```sh
python3 -m pip install --only-binary=:all: --require-hashes -r native/requirements-install.lock
```

## Replay (from the repository root)
```sh
./crust check examples/programs/set_scoreboard/set_scoreboard.crust
./crust program examples/programs/set_scoreboard/set_scoreboard.crust --out-dir /tmp/set-scoreboard
./crust program examples/programs/set_scoreboard/set_scoreboard.crust \
    --receipt examples/programs/set_scoreboard/expected/set_scoreboard.proof.json
python3 examples/programs/set_scoreboard/test_set_scoreboard.py /tmp/set-scoreboard/set_scoreboard.so
python3 examples/programs/set_scoreboard/check_broken.py
```

## Observed output (at the pins above)
```
./crust check: examples/programs/set_scoreboard/set_scoreboard.crust: ok

./crust program:
proved      the compiled bytes do what the source says
... (18 rules, all "proved")
set_scoreboard: PROVED. 18 of 18 rules, 1408 bytes, 3.3 s

--receipt:
MATCHES: proved again, 18 rules, the same 1408 bytes
  program d3f0b8611fe584396d95e2d6bf828a03d521c5b867d580832c308fcdf7f6406b

test_set_scoreboard.py:
set_scoreboard LiteSVM replay (...): ELF SHA-256 d3f0b8611fe584396d95e2d6bf828a03d521c5b867d580832c308fcdf7f6406b
named cases: 73 (9 refusals), all matched the reference
sweep: 45052 steps over targets 1-4 and all sequences of up to 9 points, all matched the reference

check_broken.py:
broken_never_decided.crust: set_scoreboard: NOT PROVED. 17 of 18 rules, 1408 bytes
broken_no_decided_guard.crust: set_scoreboard: NOT PROVED. 17 of 18 rules, 1376 bytes
broken_win_by_one.crust: set_scoreboard: NOT PROVED. 17 of 18 rules, 1408 bytes
negative controls: 3 of 3 broken variants refused, original proved
```

The `.so` compiled from source by the test without `--out-dir` has the same
ELF SHA-256 as the proved build.

## Passing cases (executed on the compiled ELF)
- `open(11)`, then A scores 11 straight points: 11-0, `decided = 1`.
- Deuce: 10-10, 11-11 and 12-12 stay undecided; 12-13 stays undecided (lead of
  one); 12-14 gives `decided = 1` for B.
- B wins 9-11.
- `open(1)`: 1-0 is not decided (lead of one); 2-0 is decided.
- The sweep runs every sequence of up to 9 points for targets 1 to 4, plus one
  extra point from each side at the end.

## Refusal cases (executed on the compiled ELF; the account bytes are unchanged)
- `open(0)` fails with error 6000, and the board stays unopened.
- `point_a` or `point_b` after the set is decided fails with 6001 or 6002.
- Opening an already opened board again fails with error 1.
- `point_a` / `point_b` before `open` fail with error 1.
- With `score_a = score_b = u64::MAX` planted directly, the next point
  overflows, traps with error 2 and changes nothing.

## SHA-256
| File | SHA-256 |
| --- | --- |
| `set_scoreboard.crust` | `01db4b5b61155314d49664b235e6aa3155b84115c3f0cb4e1e2b667f2e57e68d` |
| `set_scoreboard.so` (1408 bytes, not committed) | `d3f0b8611fe584396d95e2d6bf828a03d521c5b867d580832c308fcdf7f6406b` |
| `expected/set_scoreboard.idl.json` | `70913625d54ede4dced3112d046b23d8160d45968732faf2c162e3241be8c4a0` |
| `expected/set_scoreboard.proof.json` | `0b3d8422692a03e701d054492586a78d979fd355f40f094b09a4e6c84cfdb26e` |
| `test_set_scoreboard.py` | `63169ded9082d1b2485d84179c1bdfcf731d774a7c87eed21acd86c59b2612a2` |
| `check_broken.py` | `9de286f35941b20442b1392ba9b3b96efc9a23d5c650614e0a04227ee10441fd` |
| `broken_no_decided_guard.crust` | `43d5782f86bb40aac83f3115af6ed1ca86b61eb57c8640caf9660954f66e4b25` |
| `broken_never_decided.crust` | `941eeb28d10453f770fc12cd171d10095c9695a598c48defdaac3573a8312467` |
| `broken_win_by_one.crust` | `63ecf0c792163de76f79dd4649b3efe0c85fc13647958536fff6eba52d8d76aa` |

The proof receipt records a wall-clock `seconds` field, so a fresh receipt can
have a different file hash. Compare receipts with `--receipt`, which reported
MATCHES, and compare the ELF hash.

## Proof scope
Proved: the 18 written rules on the compiled bytes, plus the tool's statement
that the compiled bytes do what the source says. The receipt lists its limits:
- A rule that is not written is not checked.
- It trusts the checker's model of sBPF, Z3, Solana's input layout and rollback on error.
- It does not cover compute limits, the loader, or whether the specification is what a user wants.
- It is an automated check, not an audit.

Not proved:
- That the rules capture every real table-tennis rule. Service rotation, sets per match and match format are not modeled.
- Anything about a deployment. Nothing was deployed.
- The LiteSVM replay is a finite test of the compiled ELF against a reference model, not a proof.

## Limits
Showcase only. #828 promises no payment, and none is claimed. No deployment,
funds, keys, signing or live APIs. The data is synthetic.

## License and disclosure
Apache-2.0, the same license as the repository's `examples/` (see
`LICENSING.md` and `REUSE.toml`). No third-party code is included. The commit
carries a DCO `Signed-off-by` line.

AI disclosure: the program, tests and README were written with AI assistance
(Grok Bot) for the GitHub account Arch1ve.
