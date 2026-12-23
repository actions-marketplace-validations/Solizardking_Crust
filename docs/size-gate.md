# Size gate

`tools/size_gate.py` is a CI regression gate over the sizes of the
artifacts the compiler emits for the example programs and chain specs.
It exists to lock in the compile-time network target's measured table
(PR #220): a change that silently makes an example program bigger, or
that changes the default build's bytes, fails CI instead of landing
unnoticed.

## What it measures

The gate compiles a pinned set of examples with the in-process
compiler — the exact bytes `crust compile` emits — and records each
artifact's size and sha256:

| Set | Sources | Targets | Artifact |
| --- | --- | --- | --- |
| Programs | `examples/programs/*.crust` (6) | `both`, `devnet`, `mainnet` | sBPF ELF |
| Chain specs | `chains/examples/*.crust` (5) | default only | Lean model module |

Programs are network-scoped: each is built under all three
`--network` targets from PR #220. Chain specs have no network target;
each is compiled once and marked `network_scoped: false` in the
baseline. The measured values live in `tools/size-baseline.json`
(schema `crust/size-baseline/v1`).

## When it fails

`python3 tools/size_gate.py` exits 1 when:

- any measured size **increases** over the baseline, on any target;
- a **default output's hash drifts** — the `both` ELF for a program,
  the Lean module for a spec — even at the same size: the default
  build stays byte-identical unless the baseline is regenerated;
- an example has no baseline entry, a baseline entry's source is
  gone, or an example no longer compiles.

Size decreases are printed as improvements and never fail on size
grounds; on a non-default target they pass outright. A smaller
default output still changes its pinned hash, so it fails on drift
until `--write` locks the improvement in. Hash drift on a
non-default target at the same or a smaller size is printed as a
warning, not a failure. `--json-report` prints the comparison as
JSON; `--report-file <path>` writes it (the workflow uploads it as
the `size-report` artifact).

## Updating the baseline

Regenerating the baseline is an explicit act, never a side effect:

```sh
python3 tools/size_gate.py --write
git add tools/size-baseline.json
git commit
```

Review the diff like any other change: every size that moved and
every default hash that changed should be explainable by the change
that caused it.

## Scope

The gate observes emitted sizes and hashes only. A green run says the
examples compile to the pinned bytes — nothing about correctness,
proofs, or on-chain behavior. Model-level, like everything in this
repository. The comparison rules are unit-tested in
`tests/test_size_gate.py`, which also checks the committed baseline
against the tree.
