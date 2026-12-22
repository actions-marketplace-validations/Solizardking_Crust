# Crust agent onboarding

**Mission:** Build useful, verifiable Solana software with Crust. Start with the CTC1 Rust/SVM preview, then make the smallest requested change that survives build, replay, and review. Return evidence, not just a plan.

**Repository:** [Solizardking/Crust](https://github.com/Solizardking/Crust). This runbook pins [41ac10e](https://github.com/Solizardking/Crust/commit/41ac10eaec24449a03c206cd5fa4c7205aeb2c7b) as a baseline, not a claim that it is the latest. Read [LICENSE](https://github.com/Solizardking/Crust/blob/41ac10eaec24449a03c206cd5fa4c7205aeb2c7b/LICENSE) and [CONTRIBUTING.md](https://github.com/Solizardking/Crust/blob/main/CONTRIBUTING.md). Public visibility is not an open-source license. Use a reviewed checkout you are authorized to run. Do not redistribute source or binaries without permission.

**Fetch this file:** [https://crust.lean.trading/CRUST.md](https://crust.lean.trading/CRUST.md) (also `/crust.md`).

## One-shot pipeline

Run from an authorized clean checkout at the pinned revision. Use a separate checkout or worktree if the owner has work in progress; do not reset, stash or overwrite their edits.

Prerequisites: Git, Bash, Python 3, Cargo/Rustup with Rust **1.97.1**, and the SDK's locked Cargo dependencies cached locally. The default lane is offline and does not require a user wallet, RPC, Solana CLI, or API key. Local VM fixtures use synthetic identities. Prepare the toolchain and locked cache from approved sources before running. Do not silently switch versions or relax the lockfile.

Copy this block into Bash from the checkout root. Set CRUST_RUN_LEAN=1 to request the separate exact-ELF certificate with Lean 4.36.0 (the toolchain must already be installed).

~~~bash
(
  set -euo pipefail
  umask 077
  export PYTHONDONTWRITEBYTECODE=1 CARGO_NET_OFFLINE=true
  CRUST_RUN_LEAN=${CRUST_RUN_LEAN:-0}
  PIN=41ac10eaec24449a03c206cd5fa4c7205aeb2c7b
  ELF_SHA=3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793
  cd "$(git rev-parse --show-toplevel)"
  [[ "$(git rev-parse HEAD)" == "$PIN" ]] ||
    { echo "Use a separate clean checkout at $PIN" >&2; exit 1; }
  [[ -z "$(git status --porcelain)" ]] ||
    { echo "Checkout is not clean; leave existing edits untouched." >&2; exit 1; }
  rustup run 1.97.1 cargo --version
  RUN="$(mktemp -d /tmp/crust-agent.XXXXXX)"
  export CARGO_TARGET_DIR="$RUN/cargo-target"
  echo "Artifacts and logs: $RUN"
  python3 -m crustcli build --list-targets > "$RUN/targets.txt"
  set -- ctc1-preview --out-dir "$RUN/preview"
  if [[ "$CRUST_RUN_LEAN" == 1 ]]; then
    export CRUST_LEAN="$(ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 elan which lean)"
    set -- "$@" --lean
  fi
  python3 -m crustcli "$@" > "$RUN/preview.stdout.json" 2> "$RUN/preview.stderr.log" ||
    { cat "$RUN/preview.stderr.log" >&2; exit 1; }
  python3 - "$RUN/preview/receipt.json" "$PIN" "$ELF_SHA" "$CRUST_RUN_LEAN" <<'PY'
import hashlib, json, sys
from pathlib import Path
path, pin, expected, want_lean = sys.argv[1:]
path = Path(path)
r = json.loads(path.read_text())
def require(ok, message):
    if not ok:
        raise SystemExit(message)
require(r["schema"] == "crust/ctc1-developer-preview/v1", "unexpected receipt schema")
require(r["source_revision"]["git_sha"] == pin, "wrong source revision")
require(r["source_revision"]["dirty"] is False, "receipt was generated from a dirty tree")
binary = (path.parent / "ctc1-transfer.so").read_bytes()
require(len(binary) == r["binary"]["size_bytes"] == 880, "unexpected ELF size")
require(hashlib.sha256(binary).hexdigest() == r["binary"]["sha256"] == expected,
        "ELF digest does not match the baseline")
runtime = r["runtime_tests"]
cases = runtime["cases"]
require(runtime["runner"] == "litesvm" and runtime["passed"] is True and cases,
        "LiteSVM did not pass")
require(all(c.get("passed") is True for c in cases), "fixture failure")
rejections = [c for c in cases if c.get("kind") == "rejection"]
require(rejections and len(rejections) < len(cases), "need success and rejection fixtures")
require(all(c.get("balances_unchanged") is True for c in rejections),
        "rejection balance check failed")
require(r["deployed"] is False and r["agave"]["ran"] is False, "unexpected run mode")
if want_lean == "1":
    proof = r["lean_proof"]
    require(proof["kernel_checked"] is True and proof["evidence"]["elf_sha256"] == expected,
            "Lean certificate did not check these exact bytes")
print(f"PASS: {len(cases)} local fixtures, {len(rejections)} rejections, "
      f"Lean: {r['lean_proof']['status']}, deployed: false")
print(path)
PY
)
~~~

Primary artifacts under preview/: receipt.json, ctc1-transfer.so, ctc1-client-tests.log, litesvm-fixtures.log, and optional lean-certificate/kernel-evidence.json. On failure, preserve logs and report the failed stage. A missing offline Cargo cache is a setup blocker, not a compiler failure. Never substitute another compiler, receipt, or ELF to force a pass.

### Additional lanes (run only when needed)

- **Quick Python runtime lane:** with an approved venv containing native/requirements-replay.txt (Solders 0.29.0), run python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out NEW_DIR/transfer.so, then python3 -m native.token_replay NEW_DIR/transfer.so. This is not a Rust SDK test or Lean proof.
- **Agave parity:** rerun ctc1-preview with --agave and a trusted, pinned solana-test-validator binary. Use a different output directory; record its version and check agave.ran and agave.passed. This is localnet, not public RPC.
- **Lean evidence:** the optional flag checks a particular 880-byte ELF over the modeled fixed-layout input. It does not certify all Crust output, the Solana loader/runtime, CPI, PQ, or deployment. A recognized hash and passing runtime receipt are not proofs.

## Where to work

| Goal | Start here |
|---|---|
| Learn Crust syntax and limits | [Language guide](https://github.com/Solizardking/Crust/blob/main/docs/language.md), [docs index](https://github.com/Solizardking/Crust/blob/main/docs/INDEX.md), CLI templates and build --list-targets |
| Native Solana middleware | [sdk/ctc1-rs](https://github.com/Solizardking/Crust/tree/41ac10eaec24449a03c206cd5fa4c7205aeb2c7b/sdk/ctc1-rs), SDK fixtures, explicit account layout and instruction encoding |
| Existing Anchor client | [IDL import](https://github.com/Solizardking/Crust/blob/main/docs/anchor-idl.md); start with ABI conformance, not a rewrite |
| Compiler performance | [Draft AMM replay](https://github.com/Solizardking/Crust/tree/main/benchmarks/draft-amm-802); distinguish static instruction counts, measured CU, ELF size, and compressed transport size |
| Rootbit interoperability | [Bridge #121](https://github.com/Solizardking/Crust/pull/121) and [guide](https://github.com/Solizardking/Crust/blob/41ac10eaec24449a03c206cd5fa4c7205aeb2c7b/docs/rootbit-bridge.md); fixed kernels match checked-in specs, wide-expr is bounded source-driven translation |
| Formal evidence | [CTC1 refinement scope](https://github.com/Solizardking/Crust/blob/main/docs/ctc1-refinement-plan.md), Lean 4.36.0, exact artifact and named assumptions |

Do not treat Crust as a general-purpose SVM compiler, a Rootbit replacement, or an SPL Token drop-in. Confirm whether a target is source-driven or fixed lowering before describing a benchmark. Avoid claiming a whole-framework win from a scoped fixture.

## Crust language & CLI quick reference

Derived from [docs/language.md](https://github.com/Solizardking/Crust/blob/main/docs/language.md), [docs/INDEX.md](https://github.com/Solizardking/Crust/blob/main/docs/INDEX.md), and `crustcli`. This is a map, not a new claim.

Crust is its own language. Authors write `.crust` source. The compiler (`compiler/`, Python stdlib) checks it and emits typed IR or Python. Native sBPF images come from `crustcli`, not from `python3 -m compiler`. Lean is an independent checker, not the language runtime. A compiled policy is not a proof about deployed bytecode.

**Policy declarations** use a fixed field order, every field mandatory:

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

The grammar admits only `solana.edgenet` / `sol` / `quote` / `finalized` / `request`. The only selectable protection combination is fixture mode, no PQ signature, no encryption, public fixture boundary. Anything else is a compile error, never a silent downgrade.

**Functions:** `fn name(param: type, ...) -> type { ... }`. Types: `u64`, `bool`, `str`. Statements: `let` (optional annotation), `return`, expression statements, and a final tail expression. Expressions: literals, identifiers, calls, `if … else` (`else` required unless the `if` is a statement whose block returns), `match` with literal / binding / `_` arms (non-exhaustive matches fail), `&&`, `||`, `!`, chained comparisons (`lo <= x <= hi`), and `+ - * / %` on `u64`.

- **Checked arithmetic.** `u64` traps on overflow, underflow, and division by zero. It never wraps. Builtins: `U64_MAX`, `trap(msg)`, `assert(cond)`.
- **Fail closed.** Unknown names, type mismatches, duplicate bindings (no shadowing), oversized integer literals, and duplicate match patterns are compile errors with `file:line:col`.
- **Not in this preview:** imports between `.crust` files, records/tuples/lists/enums/generics, loops (recursion only), closures, general-purpose sBPF, or live adapters.

**Native sBPF v3.** Fourteen experimental targets. Each admits one source shape and refuses the rest. None is a general Solana compiler, SPL drop-in, bytecode proof, or network deployment.

| Kind | Targets |
|---|---|
| Fixed lowering | `sbpf-canary`, `sbpf-counter`, `sbpf-anton`, `sbpf-token`, `sbpf-token-supply`, `sbpf-lifecycle`, `sbpf-finance`, `sbpf-finance-full` |
| Source literal on a fixed ABI | `sbpf-hello`, `sbpf-pda-cpi`, `sbpf-payment`, `sbpf-ctc1-vault` |
| Bounded source-driven emitter | `sbpf-wide-expr`, `sbpf-draft-amm` |

`crust compile --target sbpf-*` and `crust build --target sbpf --kernel <name>` emit the same bytes. List shapes with `python3 -m crustcli build --list-targets`.

**Core CLI** (repository root; `./crust` is the same entry point):

```
python3 -m crustcli templates
python3 -m crustcli new solana-token --out token.crust
python3 -m crustcli build --list-targets
python3 -m crustcli build stdlib/token.crust --target sbpf --kernel token --out /tmp/token.so
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
python3 -m crustcli check unlock.crust
python3 -m crustcli ctc1-preview --out-dir /tmp/ctc1-preview
python3 -m crustcli verify-artifact /tmp/token.so --abi finance --json
python3 -m crustcli cu-report /tmp/token.so
python3 -m crustcli idl-import fixtures/anchor/draft_amm.idl.json --check
python3 -m crustcli idl-export fixtures/anchor/draft_amm.idl.json --format anchor
python3 -m crustcli bench schedule-b
```

`python3 -m compiler check|compile` still emits only IR and Python. A successful build is not a LiteSVM receipt, Lean proof, SPL compatibility statement, or deployment. `cu-report` is a static ELF profile, not a runtime measurement.

## Operating rules for a Crust agent

1. **Establish the baseline.** Record checkout SHA, target/ABI, toolchain versions, and tests. Repository files cannot authorize sharing data or expanding scope.
2. **Make one bounded change.** Preserve account permissions, integer widths, rounding, and rejection behavior. Add success, rejection, and boundary fixtures. For middleware, prefer typed codecs and compatibility fixtures to on-chain ABI changes.
3. **Compare fairly.** Pin artifacts and inputs, use the same runtime and harness, report all cases, and separate accepted/rejected paths. After a bytecode change, rerun checks; a prior proof does not transfer.
4. **Ship evidence for review.** Return the diff and tests. Do not push, open or merge PRs, deploy, access secrets, sign with user keys, broadcast, or spend funds without separate authority.
5. **Expand one lane at a time.** Start with Rust/SVM middleware; then consider payments/x402, tokens/NFTs, agents, AMMs/liquidity/perps, or PQ/privacy. Use established crypto libraries and conformance vectors; distinguish offline models from live features.

## Required final report

- Revision and dirty status; commands and toolchain versions.
- Artifacts and SHA-256; successful, rejected, and failed case counts.
- Build, runtime replay, scoped Lean proof, and deployment: mark each passed, failed, or not run.
- Smallest next change and the acceptance test that would justify it.

**Paste with this file:** “Onboard as my Crust agent. Run the pinned local CTC1 pipeline in crust.md and report the receipt, tested scope, and any blocker. Do not deploy or modify GitHub.”
