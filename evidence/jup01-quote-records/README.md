# JUP-01 · Three ways to record a percentage

Offline reproduction for [Crust #650](https://github.com/Solizardking/Crust/issues/650). All identifiers start with `FICT:`. They are labels on paper-and-ink records. The arrays are inert, including the two elements labelled A and B. This exercise makes no request for a quote or a route.

With all other fields held fixed, including `bps = 0`, the three rows below produce distinct normalized bytes. Reversing every object's insertion order reproduces each row's digest. The first 12 hex digits are shown here. See `results.jsonl` for every digest and normalized record.

| Input at the first step | Internal percent code | Output at the same step | SHA-256 prefix |
| --- | ---: | --- | --- |
| key missing | 0 | key missing | 5ef17a79fdcf |
| JSON null | 1 | JSON null | 5ee3df097502 |
| integer 0 | 2 | integer 0 | fb607a8187f3 |

The output preserves the order of arrays. In particular the AB and BA records differ. The wide integer string `"9007199254740993"` survives, as does the spelling `"00042"`. Their independently checked magnitudes are reported as strings `"9007199254740993"` and `"42"`.

## Replay from this checkout

Run the following from `evidence/jup01-quote-records` with CPython 3.12 and a
checkout with LF line endings. The nine compiler source files in this checkout
at `c331afeb72da1a2e80b3bc24a9b636d7dcff6a15` are byte-identical to the original
pin below. The runner checks them before import.

```sh
sha256sum -c SHA256SUMS
python3.12 -I -S -B replay.py ../.. --offline
```

This command needs no installed packages or external files. `shape.py` checks
the fields of this specific JSON shape, including required members, nested
arrays, nulls, primitive types, enums and the slippage minimum. It computes
the first failure path and keyword directly from each input. Both modes
compare **all** result bytes with the checked-in JSONL, including the 11
rejections. This local check does not parse the upstream schema.

### Full comparison with the pinned OpenAPI validator

On a connected staging machine with the same platform and Python version,
use a fresh directory outside the checkout. Only public package wheels and
the schema source file are needed. Transfer that directory to the offline
machine. No network requests are made by either replay command.

```sh
STAGE=$(mktemp -d)
curl -fsSLo "$STAGE/swagger.yaml" https://raw.githubusercontent.com/jup-ag/jupiter-quote-api-node/6dbd33abfaa1f495f28ad122b3c06edf4ce28360/swagger.yaml
python3.12 -m pip download --require-hashes --no-deps --only-binary=:all: -r requirements.txt -d "$STAGE/wheels"
```

On the offline machine set `STAGE` to the directory just transferred. Use
a fresh venv outside the checkout. For Git Bash on Windows use
`py -3.12` in place of `python3.12` and set `PY="$STAGE/env/Scripts/python.exe"`.

```sh
python3.12 -I -m venv "$STAGE/env"
PY="$STAGE/env/bin/python"
"$PY" -I -m pip --isolated --disable-pip-version-check install --no-index --no-cache-dir --only-binary=:all: --find-links "$STAGE/wheels" --require-hashes -r requirements.txt
"$PY" -I -B replay.py ../.. "$STAGE/swagger.yaml"
"$PY" -I -B compare.py "$STAGE/swagger.yaml"
```

`compare.py` prints all eleven paths and keywords. It compares the two
validators on the 45 records and on a populated two-step seed with 687
probes (525 rejected, zero first-error mismatches). For example,
an absent `swapInfo` fails at the step with `required`, while null `bps`
fails on the field with `type`. The probes exercise this profile and
library version only. They do not establish general OpenAPI equivalence.

Both replay modes check the IR, emitted source and results. Add
`--emit NEW_DIRECTORY` to keep copies. If the compiler changes, substitute
a checkout of the original revision for `../..` in the commands above.

## What ran

1. `cases.jsonl` contains 45 fixed inputs with expected outcomes. In the full run, `replay.py` loads the byte-pinned OpenAPI 3.0.2 document with PyYAML. It expands only local references reachable from `QuoteResponse`, including `SwapMode`, `PlatformFee`, `RoutePlanStep` and `SwapInfo`. It ignores Reference Object siblings under [OAS 3.0.2](https://spec.openapis.org/oas/v3.0.2#reference-object). The shared schema gate uses OAS30Validator with no extra format checker.
2. `weights.crust` is a function module. It checks, encodes and decodes presence and values, compares the two representations, rounds a separate display value and accumulates decimal digits with checked u64 arithmetic. The harness type-checks the source, lowers it to typed IR, runs the AST interpreter and executes the hash-checked Python emitted from the source. The two engines share a compiler front end.
3. `normalize.py` handles JSON objects, lists, lexical checks and output bytes. It removes both weight fields from each step and rebuilds them through the Crust codec. Every other field, including the original amount text, stays in the record. `reference.py` is independent of the Crust module and host transformation. It uses Python integers, bit lengths, Decimal half-up rounding and a sorted JSON serialization of the untouched input.
4. For each accepted record the two subject paths must individually match the reference bytes and audit columns, validate again and reproduce the same bytes and columns on a second pass. Each per-record SHA-256 covers the compact UTF-8 record without a trailing newline or audit columns. The outer JSONL file uses one LF per line, including the last.

## Observations

| Layer | Result |
| --- | --- |
| Shared OAS gate | 11 of 45 rejected before Crust. Each row records the failing path and keyword. |
| Local integer and text profile | 9 of the 34 remaining records rejected by both paths and the reference. The rows identify the host or Crust rejection. |
| In-profile records | 25 of 25 matched, including 5 pairs with recursively permuted keys. 50 successful second passes across the two engines. |
| Separate scalar sweep per engine | All 258 percent codes, all 65,537 bps codes including absence, 65,536 roundings versus Decimal, and 14 expected traps passed. |

The scalar sweep tests individual domains separately. A percent integer `n` maps to `n+2`. Bps uses 0 for absence and `n+1` for an integer. Its schema disallows null. The scalar profile applies the annotated unsigned widths locally. For example, 256 passes the default integer check on `percent` but fails this uint8 profile. The profile admits only nonempty ASCII digit strings that fit u64 for the amount fields. The public shape alone just says string. Leading zeroes are retained. No floating-point conversion is made for amounts.

In the results, `audit.magnitudes` is ordered by top-level in, out and threshold, fee amount if present, then in and out for each step in list order. Each `audit.steps` entry contains the percent state, a display-only whole percent derived from bps (null if absent), and a comparison label. The local rule is nearest whole percent with ties up. Inputs of 49, 50 and 51 bps display 0, 1 and 1. Both fields survive even if they disagree. This diagnostic neither supplies a missing field nor imposes an upstream rounding rule.

## Pins, rights and scope

- [Original submission at 6e94731b](https://gist.github.com/Ashlad77/c5c0390d35afdb7047b2e70a59ea41ae/6e94731bb151f74c492ec6c2461f426a3f8cad0e). The Crust source, JSONL inputs, normalization, reference and recorded JSONL results are byte-identical. This revision adds the local checker and probes, makes imports conditional, verifies results even in emit mode and pins wheel hashes.
- [Crust source and compiler](https://github.com/Solizardking/Crust/tree/6e7068db9862c57ecee50b96dd6b78a6b672e5bb/compiler) `6e7068db9862c57ecee50b96dd6b78a6b672e5bb`, [Apache-2.0 for the compiler](https://github.com/Solizardking/Crust/blob/6e7068db9862c57ecee50b96dd6b78a6b672e5bb/LICENSING.md). The harness verifies the nine imported compiler files before importing. No generated backend code is bundled.
- [Public schema lines 146–255](https://github.com/jup-ag/jupiter-quote-api-node/blob/6dbd33abfaa1f495f28ad122b3c06edf4ce28360/swagger.yaml#L146-L255) `6dbd33abfaa1f495f28ad122b3c06edf4ce28360`. [Package metadata](https://github.com/jup-ag/jupiter-quote-api-node/blob/6dbd33abfaa1f495f28ad122b3c06edf4ce28360/package.json) declares MIT for @jup-ag/api 6.0.48. This pack references the specification by digest and does not redistribute it.
- CPython 3.12.2 on Windows x64. `requirements.txt` pins wheel hashes and the environment including openapi-schema-validator 0.6.3 (BSD-3-Clause), PyYAML 6.0.3 and jsonschema 4.26.0 (MIT). Native wheel hashes cover CPython 3.12 on Linux (x86-64, AArch64), macOS (x86-64, arm64) and Windows (x64, arm64). Only Windows x64 was exercised. No vendor code is included. Original pack files are offered under Apache-2.0.
- The [three-state example](https://github.com/Solizardking/Crust/issues/650#issuecomment-8082017346) was suggested by smarkm in the public discussion. Codex generated the implementation, data, report and checks for the activated contributor Ashlad77 with authorization. No third-party implementation was copied.

Scope ends at synthetic fixture normalization. This is a local UTF-8 key-order convention for these JSON values. It does not cover arbitrary decimal time values, duplicate member semantics, Unicode normalization, every nullable/enum combination or other schema versions. The only fractional JSON number used is exactly representable (0.125). No economic consistency, identifier validity, threshold calculation, route construction, signatures, accounts, network execution, settlement, deployment, formal proof, speed measurement, compatibility or partnership claim.

### SHA-256 of external and derived bytes

```text
3ffe3406c673e992806dae27bf33c307acd67f4a718f12e2e6e2b8c3960dc565  swagger.yaml
3c5e81b591c889fcb665f2f6814e37db56e4ea88f2c052f2439f406d8993b016  weights.ir.json
49038ebaeaae1ce0f1d2f7d3074c064ff0c9e3a06f96e5856dfcd5ea6d47bb01  weights.compiled.py
f09feae75a2c44972941e261b651107277c09cacf5a5f1de45665ac433be1e86  results.jsonl
```
