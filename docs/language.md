# Crust language and compiler

Crust is its own language: authors write `.crust` source, the compiler
(`compiler/`, pure Python stdlib) checks it and emits typed IR, Python,
or — via the original P0 path in `crust.py` — Lean declarations for
the independent checker. Lean is not the language runtime, and a
compiled policy is not a proof about deployed bytecode.

## Source grammar

A `.crust` file is a sequence of items of two kinds.

### Policy declarations (the P0 grammar, unchanged)

Fixed field order, every field mandatory, exactly as `unlock.crust`:

```
policy <name> {
  chain solana.edgenet;
  asset sol;
  amount <positive u64, no leading zeros> lamports;
  recipient quote;
  finality finalized;
  pq_signature none | pq_required;
  encryption none | aead_required | pq_aead_required;
  boundary public_fixture | isolated;
  bind request;
}
```

The compiler validates a policy exactly the way `crust.parse()` and
`core.lower()` do: the grammar admits only `solana.edgenet` / `sol` /
`quote` / `finalized` / `request`, and the protection request must pass
the `adapters.negotiate()` selection gate — only the combination
(fixture mode, no PQ signature, no encryption, public fixture boundary)
is selectable. Anything else is a compile error with a source position,
never a silent downgrade.

### Function declarations (the core-language layer)

```
fn name(param: type, ...) -> type { ... }
```

Types: `u64`, `bool`, `str`, plus experimental immutable fixed-size
byte arrays `[u8; N]` (`1 <= N <= 64`) for function modules only.
Array literals contain `u64` expressions checked to fit an octet; the
literal length is part of its type. Indexing `array[i]` returns `u64`;
indices must be `u64` and are checked against the array length. Array
values are immutable, passed by value, and equality requires matching
length types. The interpreter and Python backend use immutable tuples;
the generated Rust host backend uses `[u8; N]`. No array mutation,
variable-size arrays, record types, or bounded string type is introduced.
Program/sBPF and Lean/spec lowering are not supported for this feature.
 Statements: `let` (optional annotation),
`return`, expression statements, and a final tail expression.
Expressions: integer/string/bool literals, identifiers, calls,
`if … else` (an `else` is required unless the `if` is a statement whose
block returns), `match` with literal / binding / `_` wildcard arms
(a wildcard or binding arm is required — non-exhaustive matches are a
compile error), `&&`, `||`, `!`, chained comparisons
(`lo <= x <= hi` means `lo <= x && x <= hi`, each operand evaluated
once), and `+ - * / %` on `u64`.

Semantics that matter:

- **Checked arithmetic.** `u64` arithmetic traps on overflow,
  underflow and division by zero. It never wraps. `U64_MAX` is a
  builtin constant; `trap(msg)` aborts with a message; `assert(cond)`
  traps when the condition is false.
- **Fail closed.** Unknown identifiers/functions, type mismatches,
  duplicate bindings (shadowing is not permitted), oversized integer
  literals and duplicate match patterns are compile errors carrying
  `file:line:col`.
- **Determinism.** Compiling the same source twice yields identical
  bytes for both backends.

## Compiler usage

From the repository root (Python 3.10+, no dependencies):

```
python3 -m compiler check unlock.crust
python3 -m compiler compile unlock.crust --target ir-json --out unlock.ir.json
python3 -m compiler compile unlock.crust --target python  --out unlock.py
```

Exit status is 0 on success, 1 on any compile error (diagnostic on
stderr). The IR is `crust/ir/v1`: policies in `core.py`'s shapes
(`{"name", "amount": {"atoms"}}` plus the target profile and the full
protection request) and functions as typed expression trees.

### Programs

A file that starts with `program <name>;` declares accounts, instructions and
rules. `crust program` compiles it to sBPF v3 and proves it with Z3. Lean is not
needed. This is the general route for your own program. See
[write-a-program.md](write-a-program.md).

### Backends

- **ir-json** — the typed IR described above.
- **python** — for function modules, a function-by-function translation
  with checked-arithmetic helpers; for policy modules, the policy as
  data plus a self-contained runtime reproducing `core.step` /
  `core.evaluate` / `core.recheck` on plain dicts (quote and evidence
  as dicts, state as a tuple of `(target, receipt_id)` pairs). Receipts
  produced by compiled Python are byte-identical to the interpreter's,
  digests included; the differential tests in `tests/test_compiler.py` prove
  this for acceptance, replay, every mismatch class, all four targets
  and live-mode refusal. The generated policy runtime assumes
  well-typed dict inputs — `core.py`'s dataclass type checks have no
  dict-level counterpart.
- **native sBPF v3** — fourteen experimental Solana targets, listed by
  `crust build --list-targets`. `python3 -m compiler` still emits only
  IR and Python. Native images are produced by `crust compile --target
  sbpf-*` or the unified `crust build --target sbpf --kernel <name>`
  entry point. These are checked kernels beside Rust, not a general
  Anchor or Pinocchio replacement.

### Native sBPF v3 targets

Apart from [`program` files](write-a-program.md), there is native sBPF v3 code generation for fourteen named targets. Each
target admits one source shape and refuses everything else. None of them
is a general Solana compiler, and none of the emitted ELFs is a
bytecode-level proof or a network deployment.

| Kind | Targets | What the compiler does |
| --- | --- | --- |
| Fixed lowering | `sbpf-canary`, `sbpf-counter`, `sbpf-anton`, `sbpf-token`, `sbpf-token-supply`, `sbpf-lifecycle`, `sbpf-finance`, `sbpf-finance-full` | Accepts an audited profile (or a tightly constrained predicate) and emits the reviewed image. |
| Source literal on a fixed ABI | `sbpf-hello`, `sbpf-pda-cpi`, `sbpf-payment`, `sbpf-ctc1-vault` | The program shape is fixed; a greeting or PDA seed is taken from the source literal. |
| Bounded source-driven emitter | `sbpf-wide-expr`, `sbpf-draft-amm` | Lowers a bounded Crust subset from the typed AST. `wide-expr` is straight-line checked `u64` arithmetic. `draft-amm` compiles the named swap kernels into a fixed 0tx ABI adapter. |

```
python3 -m crustcli build --list-targets
python3 -m crustcli build stdlib/token.crust --target sbpf --kernel token --out /tmp/token.so
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
```

The two compile forms emit the same bytes. Existing `--target sbpf-*`
names stay valid. Replay, Lean model proofs, and LiteSVM receipts are
separate evidence; a successful build is not a proof of the shipped
bytes, SPL compatibility, or an on-chain deployment. See
[docs/INDEX.md](INDEX.md) for the native evidence map.

`compiler.interp` is the reference interpreter for the function layer;
the Python backend must agree with it on every input, and
`tests/test_compiler.py` / `tests/test_stdlib.py` run both on every case.

## Standard library (`stdlib/`, written in Crust)

| Module | Contents |
| --- | --- |
| `amounts.crust` | `checked_add/sub/mul`, `add_within`, `in_range` (chained comparison), `saturating_add/sub`, `min_u64`, `max_u64` |
| `policy.crust` | `selectable` (the `adapters.negotiate` decision as Crust code — tested against the full 96-combination matrix), `finality_for`, `permits`, `live_permitted`, `fixture_mode` |
| `receipt.crust` | Receipt-v1 constants (`receipt_schema`, `receipt_claim`, `receipt_mode`), `kernel_proof_attached`, `chain_anchor_attached`, `verdict_accepted`, `verdict_class` |
| `chains.crust` | `profile_asset`, `profile_evidence`, `profile_executes`, `validate_fixture` (tested against `core.validate_fixture`), `require_fixture` |

## NOT yet supported (honest list)

- No other policy grammar: no other chains/assets/finality kinds in
  policy declarations, no policy composition, no imports between `.crust`
  files (stdlib modules are standalone; consumers vendor copies).
- No aggregates: no records, tuples, lists, enums or generics in the
  function layer; no string operations beyond equality; no loops
  (recursion only); no closures; no shadowing.
- No general backends for policy/function modules: no EVM, Wasm,
  or self-hosting claim. Native sBPF v3 exists for `program` files and
  the fourteen named targets above, each with a fixed or bounded
  source shape. The Lean emission path for policies remains
  the original P0 `crust.py`, not this compiler. (Chain *specs* are a
  separate declaration kind with their own Lean verification-package
  backend — see `docs/crust-toolchain.md`; that backend emits models
  and obligations, never program code.)
- No correspondence proof between the compiler/interpreter and the
  Lean models — agreement is established by differential testing only.
- `if` without `else` is accepted only in statement position when the
  block returns; the checker's divergence test is the approximation
  documented in `compiler/typecheck.py`.
- No live adapters, networking, signing, encryption or settlement —
  everything remains fixture-only and fails closed, per INTEROP.md.
