# Display a fictional token catalog offline (LIB-05)

Two tokens use the symbol INK. The first has 105 whole units. The second
has the same raw supply, but its precision is missing. Keying by symbol
would lose a record. Defaulting missing precision to zero would invent a
display amount. See [the four inputs and expected views](fixtures.json).

## Replay

Use Python 3.10+ and a reviewed checkout, from the repository root.
The runner uses the standard library and the in-tree compiler only.
It executes the Python generated from the adjacent Crust module.

```sh
d=examples/lib05-metadata
out=$(mktemp)
python3 -I -B "$d/replay.py" > "$out" && cmp "$d/receipt.json" "$out"
```

The [receipt](receipt.json) was made with Python 3.12.16 and Crust 0.1.0
on base `2c8065607438c564f9cbee0da62d4b56a1306f02`. It binds the inputs,
runner, compiler sources, typed IR and generated Python by SHA-256.
A compiler change can change the receipt even when displays agree.
The hashes describe this local run. They do not attest to remote sources.

## Reading the example

Each row is a projection in one fictional namespace. The caller pairs
the launch label with the token. The fixture's `expected` object is
used only for comparison. This shape is deliberately different from an
instruction, account layout or SDK payload.

| Input | Interpretation and boundary |
| --- | --- |
| `token` | Nonempty unique mint label plus name, symbol and URI strings. Mint labels stand in for addresses. No address validation or URI fetching. |
| `supply`, optional `decimals` | Unsigned 64-bit base units. A present scale is a u8. Crust drops one digit at a time so the host can render a fixed-point string without floats. Omission in this projection gives JSON null. The actual Mint field is mandatory. Explicit null is invalid input. |
| Optional `launch` | Compare name, symbol and URI exactly. Missing yields `unavailable`. A difference is observable and does not say which source is correct. Shared fields do not imply a shared storage format. |
| Optional `model` | Two synthetic PUMP-02 flags. Completion alone gives `complete`. Migration requires completion. This annotation is separate from both label agreement and token precision. |

## Operation coverage

The same [Crust functions](metadata.crust) run through the interpreter
and the Python generator. The [host](replay.py) calls one backend at a
time. Generated Python counts as a backend for Crust source. Hand-written
Python in the runner is host code.

| Operation | Crust | Host | Ordinary reference per backend |
| --- | --- | --- | --- |
| Decode and validate input | Typed arguments only | Parse JSON, select required fields, check nested keys, strings, booleans and u64 bounds before calling Crust. Extra top-level fields are ignored. | Reject explicit nulls, malformed launch labels, integer flags, boolean precision and out-of-range supplies. |
| Identify and admit mints | `same_mint` compares nonempty keys. `mint_allowed` decides whether to admit a key. | Scan existing keys, pass the repetition flag and reject a refusal. | 9 pair comparisons and 4 admission cases, plus empty and repeated rows. |
| Compare launch labels | `launch_label` chooses unavailable, match or different. | Bind the row, pass presence and three strings per label. | 16 tuple comparisons across presence and all field combinations. Change each field separately in a real fixture. |
| Classify model flags | `model_stage` handles absence, three stages and an impossible transition. | Extract presence and two booleans. | 7 table cases plus a trap for migration before completion. |
| Interpret precision | `scale_kind` distinguishes missing, zero and positive precision and traps above 255. | Pass presence separately and emit null for unknown. | 256 present scales and 2 absent cases, plus a trap at 256. |
| Render amounts | `drop_place` divides by ten. `last_digit` maps the remainder to a character for whole and fractional digits. | Repeat through the units digit, pad by taking digits of zero, insert the point, reverse and join. | 23 checks each against `divmod` and decimal text. Compare 6 amounts × 256 scales against direct string slicing. |
| Compose the catalog | No record construction | Project fields, index by mint and serialize. | Compare all 4 views to the handwritten expected records. |

This revision moves mint admission, both missing-label and missing-stage
decisions, and digit-to-text conversion into Crust. An absent object uses
empty strings or false flags as placeholders. A present null fails host
validation before it can reach the absence branch.

Two more scalar decisions could move to Crust with the current types:
whether to take another digit (`amount != 0 || emitted <= places`) and
whether a point is needed (`kind == "fractional"`). They remain next
to the host loop and insertion here. The [function type checker](../../compiler/typecheck.py)
supports `u64`, `bool` and `str`. It has no JSON, null, list or map
type, and arithmetic `+` requires u64 operands. Moving those two predicates
would still leave dynamic schema checks, key iteration, record construction
and variable-length string assembly in the host.

## Checking the compiler outputs

Run from the repository root on Linux. This checks the source, writes both
CLI outputs into a fresh directory and compares their byte lengths and
SHA-256 digests to the replay. The replay must also match the committed
[receipt](receipt.json) byte for byte.

```sh
set -eu
d=examples/lib05-metadata
tmp=$(mktemp -d)
python3 -B -m compiler check "$d/metadata.crust"
python3 -B -m compiler compile "$d/metadata.crust" --target ir-json --out "$tmp/ir"
python3 -B -m compiler compile "$d/metadata.crust" --target python --out "$tmp/python"
python3 -I -B "$d/replay.py" > "$tmp/replay.json"
cmp "$tmp/replay.json" "$d/receipt.json"
python3 -I -B - "$tmp" <<'PY'
from pathlib import Path
import hashlib, json, sys
out = Path(sys.argv[1])
receipt = json.loads((out / "replay.json").read_bytes())
for target in ("ir", "python"):
    data = (out / target).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if (len(data), sha) != (receipt["bytes"][target], receipt["sha256"][target]):
        raise SystemExit(target + " mismatch")
    print(target, len(data), sha)
PY
```

Each backend must pass 340 direct scalar comparisons covering all seven
functions, 1,536 amount comparisons, four displays, three single-field
mutations and twelve refusals with the expected exception type and message.
A failed check stops the replay before it prints a receipt. Both backends
share a frontend. The separate CLI invocation checks artifact identity,
while the ordinary references check behavior.

## Sources and rights

- [SPL TokenMetadata 1.0.1](https://docs.rs/spl-token-metadata-interface/1.0.1/spl_token_metadata_interface/state/struct.TokenMetadata.html)
  ([Apache-2.0](https://docs.rs/crate/spl-token-metadata-interface/1.0.1/source/Cargo.toml)):
  mint, name, symbol and URI only. Update authority and additional metadata are omitted.
- [SPL Mint 2.0.0](https://docs.rs/spl-token-interface/2.0.0/spl_token_interface/state/struct.Mint.html)
  ([Apache-2.0](https://docs.rs/crate/spl-token-interface/2.0.0/source/Cargo.toml)):
  supply and decimals only. Scaled UI extensions and interest are outside this example.
- [Pump program documentation](https://github.com/pump-fun/pump-public-docs/blob/e244b35ba70864c029411e81ed1bbd4dee4d2926/docs/PUMP_PROGRAM_README.md),
  instruction `create`, display fields only. This uses the documentation pin
  recorded in both Crust studies below. No redistribution license assumed.
  The label comparison is an original exercise, with no claim of IDL conformance.
- [#648 / PR #681](https://github.com/Solizardking/Crust/pull/681)
  (`4fea9e1edacb1ae98bb2b275ddf7877e35d9765c`) covers synthetic quote
  rounding. Its reserve ratios and fees supply no token decimals here.
  [#649 / PR #695](https://github.com/Solizardking/Crust/pull/695)
  (`8a1003feadfc50073034363c22b17a259b1753dd`) supplies the distinction
  between complete and migrated in its fictional bookkeeping model.
  This example neither imports those PRs nor repeats their accounting.

All examples, fixtures and checks here are original, AI-assisted and
covered by the repository's Apache-2.0 example terms. External sources
are references only. No third-party code or datasets are bundled.
No live data, signing, deployment, transactions, wire decoding, trading
or program execution. This is a local display check, not a protocol proof.
