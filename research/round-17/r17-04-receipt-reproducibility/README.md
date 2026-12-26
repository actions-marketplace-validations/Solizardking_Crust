# R17-04 — neutral offline Crust receipt reproducibility

Slot `R17-04` from [issue #715](https://github.com/Solizardking/Crust/issues/715)
(track spec: `research/round-17/README.md` in this repository), activated by a
maintainer on 2026-12-26. One slot, 0.25 SOL for accepted work, deadline
2027-01-06. A commitment is not escrow and not a payment; acceptance is not
payment. This is independent offline research, not an audit and not an
official affiliation with Percolator or its authors.

## Problem

A proof receipt is only useful if a second clean run reproduces the same
compiled bytes and the same verdicts, and if a changed source is rejected
against the saved receipt instead of silently matching it. This lane repeats
that check on a **fictional** local fixture — a village library shelf tally
(`fictional_shelf_tally.crust`) that models no deployed protocol, moves no
funds, and exists only so the receipt can be re-checked byte for byte.

## Solution

Pinned inputs, named by repository, revision and file:

| Source | Pin |
|---|---|
| Crust toolchain | `Solizardking/Crust` @ `223de3dc1fc7d01e616a9137ed03eb84e37797db`, file `./crust` (receipt records crust `0.1.0`, compiler SHA-256 `f9ef37227143f10508c03384b0e5c53a73ae6c1fc527ba34dd3841debbf8c57e`) |
| Fixture | `research/round-17/r17-04-receipt-reproducibility/fictional_shelf_tally.crust`, SHA-256 `6b1ae0227fe9634459abd57d9bae1962864c8e03ab928b886415b68c03d12a1a` |
| Python | 3.12.3 |
| Z3 | `z3-solver==5.5.0.0` (receipt records Z3 `5.5.0`), installed with `pip install --only-binary=:all: --require-hashes -r native/requirements-install.lock` from the pinned Crust revision |
| Track spec | `Solizardking/Crust` `research/round-17/README.md` (merged in PR #710) |

Published document pins recorded by the track spec, read as documents only
(no cluster queried, nothing here evaluates them):
`aeyakovenko/percolator-lean` @ `54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd`,
`aeyakovenko/percolator-lean` @ `8504f03c9fceba94c1f2bf6dcb0d2b74b3236329`,
`aeyakovenko/percolator-cli` @ `9aa6ff63b80e403426ba4390a1e23ddefb0c7159`.

Commands (also in `reproduce.sh`, run from the repository root):

```bash
python3 -m venv venv
./venv/bin/pip install --only-binary=:all: --require-hashes -r native/requirements-install.lock
./venv/bin/python ./crust program research/round-17/r17-04-receipt-reproducibility/fictional_shelf_tally.crust --out-dir run1
./venv/bin/python ./crust program research/round-17/r17-04-receipt-reproducibility/fictional_shelf_tally.crust --out-dir run2
sha256sum run1/* run2/*
./venv/bin/python ./crust program research/round-17/r17-04-receipt-reproducibility/fictional_shelf_tally.crust \
  --receipt research/round-17/r17-04-receipt-reproducibility/fictional_shelf_tally.proof.json
```

Both runs started from clean output directories. Results (machine-readable
copy in `results.json`):

| Artifact | Run 1 SHA-256 | Run 2 SHA-256 |
|---|---|---|
| `fictional_shelf_tally.so` (ELF, 2176 bytes) | `f42b9188fe7c874059538d4633b8559d411877a54b83732e7bf6829a00434d93` | `f42b9188fe7c874059538d4633b8559d411877a54b83732e7bf6829a00434d93` |
| `fictional_shelf_tally.idl.json` | `1cf2815e43f75c8ab6ef3cf0d555e6542bef940ab50ee84bd7e4e380ef4d7807` | `1cf2815e43f75c8ab6ef3cf0d555e6542bef940ab50ee84bd7e4e380ef4d7807` |
| `fictional_shelf_tally.proof.json` (receipt) | `1156998ad9799cb395020a2bf05743bfed28f43558f7b0436fb04e383a4471a1` | `b122e532df870b97f95c475aaf288d35a4a3d3af2d650d949bf8f2537bb66b18` |

Both runs printed `PROVED. 13 of 13 rules, 2176 bytes`. The ELF and the IDL
are **byte-identical** across the two clean runs (`cmp` clean). The receipt
JSON is **not** byte-identical: the only differing field is the wall-clock
`"seconds"` value (2.9 vs 2.4); every other field — source hash, ELF hash,
toolchain pins, per-rule verdicts, limits — is identical. So the receipt
file hash alone is not a reproducibility check; the fields inside it are.
The saved receipt committed here is the run-1 receipt.

Positive control — saved receipt against the original source:

```
$ crust program fictional_shelf_tally.crust --receipt fictional_shelf_tally.proof.json
MATCHES: proved again, 13 rules, the same 2176 bytes
  program f42b9188fe7c874059538d4633b8559d411877a54b83732e7bf6829a00434d93
(exit 0)
```

Negative control 1 — edited source (one comment line appended, SHA-256
`084eeb685676db4241bfbe8ab06d5bb3cd0be6677db88b1b18ac94a994e8034e`) against
the saved receipt:

```
DOES NOT MATCH
  source_sha256: the receipt is about 6b1ae0227fe9634459abd57d9bae1962864c8e03ab928b886415b68c03d12a1a, this file is 084eeb685676db4241bfbe8ab06d5bb3cd0be6677db88b1b18ac94a994e8034e
(exit 1)
```

Negative control 2 — tampered receipt (`elf_sha256` replaced with zeroes)
against the original source:

```
DOES NOT MATCH
  elf_sha256: the receipt says '0000000000000000000000000000000000000000000000000000000000000000', this run says 'f42b9188fe7c874059538d4633b8559d411877a54b83732e7bf6829a00434d93'
(exit 1)
```

## Status table

| Check | Status |
|---|---|
| Build (`crust program`, pinned revision) | **passed** — twice, byte-identical ELF |
| Runtime replay (LiteSVM/Agave) | **not run** |
| Scoped proof (rules in the fixture, pinned Z3) | **passed** — 13 of 13 rules |
| Lean exact-ELF proof | **not run** |
| Deployment | **not run** |

## Impact

Anyone can re-run `reproduce.sh` offline and confirm three things without
trusting this report: the same source and pinned toolchain produce the same
ELF bytes, the saved receipt re-proves to `MATCHES`, and an edited source
(or a tampered receipt) is rejected with a non-zero exit. It also records
one honest wrinkle for receipt consumers: the receipt JSON embeds a
wall-clock `seconds` field, so two honest receipts for the same source and
ELF hash differently as files.

## Limits

- The fixture is fictional and models no deployed protocol; nothing here
  evaluates any live program, and no cluster, RPC endpoint or hosted
  service was queried.
- A matching hash or a passing receipt is not a proof of anything beyond
  what the receipt itself states; the scoped proof covers the compiled
  bytes against the rules written in the fixture, under the checker's own
  model (see the `limits` array inside the receipt).
- Runtime replay, Lean exact-ELF proof and deployment were not run, so
  this says nothing about runtime behaviour or deployed bytes.
- Strictly offline: no keys, wallets, signing, funds or transactions.
- AI assistance was used to draft the fixture, script and this report; the
  contributor re-ran every command above, compared the hashes, and checked
  both negative controls before submitting.
