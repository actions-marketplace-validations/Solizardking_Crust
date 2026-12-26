# Crust SDK sandbox: arbitrary-source evaluation

This milestone generalizes the fixed-corpus baseline
([sandbox-baseline.md](sandbox-baseline.md), PR #213) from replaying one
committed source to evaluating **arbitrary Crust source** under explicit
resource limits, with typed inputs and outputs and a reproducible receipt
per run. It extends the merged Monty comparison line (#213/#214/#215/#216)
with the execution interface those milestones deliberately did not build.

Claim ceiling, unchanged: **research preview. The limits are in-process,
language-level accounts only -- this is NOT production sandbox security,
NOT a Python-compatible runtime, and no generalized speedup claim is
made.** Evaluated code has no ambient authority by language-level absence:
the Crust fn layer and this evaluator expose no filesystem, network,
environment, clock, randomness or credential access, and a call to any
name that is not a function declared in the module (or the builtins
`trap`/`assert`/`muldiv`/`ceildiv`) is an `UnboundName` error. That is a statement about the
language surface, not an isolation proof: the evaluator runs in the
caller's Python process.

## What works

```python
import sys
sys.path.insert(0, "sdk/crust-native")
from sandbox import run

result = run(source_text, "fee_floor", [10_000, 250], fuel=10_000)
result.ok        # True
result.value     # 250
result.receipt   # per-run receipt dict (schema below)
```

- `run(source, function, args, *, fuel=100_000, memory=10_000,
  max_depth=100)` accepts Crust source text (compiled in-process with the
  repository compiler: `parse_source -> check_module -> lower_module`),
  IR JSON text, or an IR dict (schema `crust/ir/v1`). `args` is a
  positional list or a `{param_name: value}` dict.
- Offline CLI: `python3 sdk/crust-native/sandbox-run.py SOURCE.crust
  FUNCTION '[ARGS]' [--fuel N] [--memory N] [--max-depth N]` prints the
  run receipt; exit 0 on success, 1 on a typed sandbox error, 2 on usage
  errors.
- Client CLI: the same evaluation is the `eval` subcommand of the Crust
  client -- `crust eval SOURCE.crust FUNCTION '[ARGS]' [--fuel N]
  [--memory N] [--max-depth N] [--value-only]`. The receipt is the
  default (and only) stdout output, so every client-side run ships a
  verifiable receipt instead of a bare value; `--value-only` prints just
  the outcome value for scripting. Exit codes match the offline CLI:
  0 ok, 1 typed sandbox error (receipt still printed), 2 bad ARGS,
  3 unreadable source. The receipt printed by `crust eval` is
  byte-identical to the one `run()` returns directly for the same
  source, function, args and limits (pinned by
  `tests/test_crust_eval.py`).
Example, through the client (real output):

```
$ crust eval sdk/crust-native/arithmetic.crust fee_floor '[10000, 250]'
{
  "depth_peak": 1,
  "evaluator": {
    "name": "crust-sdk-sandbox",
    "version": "0.1.0"
  },
  "fuel_consumed": 18,
  "function": "fee_floor",
  "inputs": [
    {
      "type": "u64",
      "value": 10000
    },
    {
      "type": "u64",
      "value": 250
    }
  ],
  "inputs_sha256": "d31ff9ce1c9eb70dfd8ec48f8e86f909bf6e07233dfd5b6382a2e5f235c4f793",
  "ir_sha256": "a0ecde449bd38cd5ebce58a42d9ecbf190ba2329d16bfe5bd04b1c242f960733",
  "limits": {
    "fuel": 100000,
    "max_depth": 100,
    "memory": 10000
  },
  "memory_peak": 3,
  "outcome": {
    "status": "ok",
    "value": {
      "type": "u64",
      "value": 250
    }
  },
  "schema": "crust/sdk-sandbox-receipt/v1",
  "source_sha256": "86ca3d29818a349e3e6ceefbc07ccb3aceac6ade6cf80c7afe7857b17dd698b3"
}
```

(The digests are the baseline's own: `arithmetic.crust` is the #213
corpus source, so `source_sha256`/`ir_sha256` here are the values the
committed baseline receipt binds.) `crust eval ... --value-only` prints
just `250` for the same run.

- Semantics are the reference interpreter's: checked u64 arithmetic
  (overflow, underflow and division by zero are refusals, never
  wraparound), short-circuit `&&`/`||`, chained comparisons, block
  scopes, `match`, and the builtins `U64_MAX`, `trap(str)`, `assert(bool)`,
  `muldiv(u64, u64, u64)`, `ceildiv(u64, u64, u64)`.
  Policy entries in the IR are carried but not executed; only pure
  functions run.

## Limits model

All three limits are caller-settable with conservative defaults. A breach
is a deterministic typed error (below) -- never a hang and never a leaked
Python traceback.

- **Fuel** (default 100,000): every expression node evaluated and every
  statement executed costs exactly 1 fuel, charged before the work. The
  total for a run is a pure function of the IR and the inputs, so fuel
  figures are reproducible to the unit.
- **Depth** (default 100): nested user-function calls are counted;
  Crust has no loops, so recursion is the only repetition and this cap is
  what bounds it. Note `sum_to(100)` nests 101 calls and is a
  `DepthLimit` refusal at the default cap -- raise `max_depth` for deep
  recursion.
- **Memory** (default 10,000 units): live values are accounted in
  abstract units -- a u64 or bool costs 1, a string costs 1 + length.
  Bindings charge on creation and release on scope exit; the peak is
  reported in the receipt. This is a language-level account, NOT an OS
  memory limit.

## Error taxonomy

Closed set, stable codes (shared with the standalone prototype; codes are
never reused or renumbered). Every failure of a run is one of these,
carried on `Result.error` and in the receipt outcome.

| Code | Kind | Meaning |
| --- | --- | --- |
| CSB-E001 | FuelExhausted | fuel budget spent |
| CSB-E002 | DepthLimit | call-depth cap exceeded |
| CSB-E003 | MemoryLimit | live-value cap would be exceeded |
| CSB-E004 | TypeMismatch | typed I/O or operand type failure (incl. bool passed as u64, out-of-range integer, wrong arity) |
| CSB-E005 | ArithmeticOverflow | checked u64 overflow |
| CSB-E006 | ArithmeticUnderflow | checked u64 underflow |
| CSB-E007 | DivByZero | division or remainder by zero |
| CSB-E008 | UnboundName | unknown function or name; no ambient builtins exist |
| CSB-E009 | UnsupportedConstruct | IR construct outside the executed subset |
| CSB-E010 | MalformedIR | IR document fails structural validation |
| CSB-E011 | Trap | explicit `trap(...)` |
| CSB-E012 | AssertionFailed | `assert(...)` on a false condition |
| CSB-E013 | NonExhaustiveMatch | no match arm matched |
| CSB-E014 | CompileError | the compiler rejected the source (first diagnostic line is carried) |

Typed I/O is validated in both directions: arguments are checked against
the declared parameter types before execution (a Python `True` is not
the u64 `1`; integers must fit u64), and the result is checked against
the declared return type.

## Receipt format

Schema `crust/sdk-sandbox-receipt/v1` -- the baseline receipt
(`crust/sdk-arithmetic-replay/v1`) generalized from one fixed corpus to
any run. Fields: `source_sha256`, `ir_sha256` (sha256 over the canonical
`dumps()` IR bytes -- the same definition the baseline uses, so a run
over `arithmetic.crust` carries the baseline's exact digests),
`function`, `inputs` (typed), `inputs_sha256`, `limits`
(fuel/memory/max_depth), `fuel_consumed`, `memory_peak`, `depth_peak`,
and `outcome` (`{"status": "ok", "value": typed}` or
`{"status": "error", "kind": ..., "code": ...}`).

The receipt body contains no timestamps, durations, randomness or host
data: identical source + function + inputs + limits produce a
byte-identical receipt on every run and host. Timing lives only in
benchmark receipts, never here.

## Benchmark (as observed on this host)

`sandbox-benchmark.py` follows the #215 batched pattern: the identical
49-pair corpus, 31 warmed alternating rounds, all 98 outcomes validated
against independently computed expectations on every round. Observed on
Linux-7.0.0-58-generic x86_64, Python 3.12.3 (shared VM; see
`sandbox-benchmark-receipt.json` for the full samples):

| Engine | Median batch (98 outcomes) | Per call |
| --- | ---: | ---: |
| Reference interpreter (`compiler.interp`) | 0.338 ms | ~3.5 us |
| SDK sandbox evaluator (pre-compiled IR) | 0.749 ms | ~7.6 us |
| Monty | **not run -- pydantic_monty not installed on this host** | -- |

The full SDK per-run path (`run()`: compile + validate + evaluate +
receipt) measured a median of ~743 us per run over the same 98 calls;
it is dominated by recompiling the source on every call.

Read honestly: on this corpus the sandbox evaluator is ~2.2x slower per
call than the raw reference interpreter -- the difference is the fuel,
memory and depth accounting and the runtime type checks, which are the
point of the sandbox. No comparison against Monty is reported because
Monty was not installed on the benchmark host and this work does not
install it; the harness runs the Monty side automatically where
`pydantic_monty` is importable.

## What was reused

The evaluator, IR validation, error taxonomy and receipt machinery are
ported from the standalone Crust Sandbox prototype (milestones 1-2),
which was differential-verified against this repository's reference
interpreter (130 cases, 0 disagreements; compiled IR byte-identical to
its hand-authored fixtures). Changes for the SDK: the receipt schema is
namespaced to `crust/sdk-sandbox-receipt/v1`, and the prototype's
subprocess compiler adapter (CRUST_HOME + toolchain CLI) is replaced by
this repository's in-process compiler pipeline, which is what makes the
IR digest definition coincide with the baseline receipt's.

## Tests

`python3 -m unittest tests.test_sdk_sandbox` (18 tests): the #213
regression gate (baseline receipt byte-identical; run receipts over the
committed source carry the baseline's digests; all 98 corpus outcomes
agree with the fixtures), determinism (byte-identical receipts across
runs), fuel exhaustion and depth limit on unbounded recursion, memory-cap
breach, typed I/O accept/reject, overflow/underflow/div-by-zero and
assertion refusals, compile errors as typed results, and arbitrary-source
end-to-end cases with hand-computed expected values (fee splits,
gcd(1071, 462) = 21, sum_to(100) = 5050).

`python3 -m unittest tests.test_crust_eval` (6 tests): the `crust eval`
client surface -- default output parses as a
`crust/sdk-sandbox-receipt/v1` receipt, byte-identical to the direct
`run()` receipt (default and caller-set limits), the div-by-zero case
emits a receipt carrying the typed `DivByZero`/`CSB-E007` outcome with
exit 1, and `--value-only` prints only the value (and no value, with a
nonzero exit, on error).
