# CTC1 transfer: refinement (C04 / gate G2-proof)

**Status:** R1–R8 are kernel-checked on Lean 4.36.0 (evidence level E3,
scoped artifact refinement), with no `sorry` and only `propext`,
`Classical.choice` and `Quot.sound`. Independent reproduction by a second
runner or operator, which G2 also requires, has not happened yet.

```sh
dir=$(mktemp -d)
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out "$dir/ctc1.so"
CRUST_LEAN="$(command -v lean)" bash native/check_ctc1_certificate.sh \
  stdlib/token.crust "$dir/ctc1.so" "$dir/certificate"
cat "$dir/certificate/kernel-evidence.json"
```

This takes about 10 minutes, mostly `execute_raw`, which symbolically executes
all 95 instructions once per check. `kernel-evidence.json` is written only if
every expected theorem reports and no `sorry`, error or unexpected axiom appears.

| ID | Lean theorem | File |
|---|---|---|
| R1 | `ConcreteCtc1.exact_bytes` (generated per artifact) | `native/certify_ctc1.py` |
| R2 | `accesses_in_bounds`, `loads_before_stores`, `r1_preserved`, `jumps_to_exit` | `native/Ctc1Refine.lean` |
| R3 | `execute_raw`, `guards_iff`, `execute_spec`, `ConcreteCtc1.artifact_spec` | `native/Ctc1ByteModel.lean`, `native/Ctc1Refine.lean` |
| R4, R8 | `conserves_u64` | `native/Ctc1Refine.lean` |
| R5 | `nonce_step`, `stale_nonce_rejected` | `native/Ctc1Refine.lean` |
| R6 | `reject_unchanged`, `overdraft_rejected` | `native/Ctc1Refine.lean` |
| R7 | `frame` | `native/Ctc1Refine.lean` |

The headline statement, for every input whose 64-bit words are valid u64s:

```text
runImage artifactBytes m8 m64 =
  if accepts m8 m64 then some (0, specWrites m64) else some (1, [])
```

`accepts` is all account and authority guards, the replay and epoch
guards, and `Crust.Token.allowed (2^64 - 1)` on the source balance,
destination balance, amount and nonce. `specWrites` is exactly
`[(168, b - a), (10600, d + a), (176, n + 1)]`.

The instruction table was decoded from the pinned image. R1 checks that it
encodes to exactly those bytes, and `tests/test_ctc1_certificate.py` checks the
same thing without Lean. The *meaning* of the table is not trusted: R3 proves
its behaviour against the separately written `accepts` specification.

## Target

The exact image pinned in `workload-v1.json`:

- 880 bytes, SHA-256 `3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793`
- 95 straight-line sBPF v3 instructions after a 64-byte ELF header and one 56-byte
  program header. The 95 CU success cost implies every instruction runs once.
- Emitted by `compiler/sbpf_token.py` (`fixed-lowering`; source-shape gated)

## Method (as built)

Reuse the Anton exact-byte pattern (`docs/anton-byte-model.md`), not new tooling:

1. **Instruction table.** A 95-row Lean table, decoded from the pinned image
   and not imported from the Python emitter (see the note above on trust). A Lean byte encoder must reproduce the pinned image
   exactly (`decide` on the byte list). Hash recognition is not a kernel result.
2. **Bounded execution model.** A small-step semantics for just the
   opcodes used (`ldxb`, `ldxdw`, `stxdw`, `mov`, `add` imm/reg, `sub`, `jeq`,
   `jne` imm/reg, `jlt`, `exit`), over `UInt64`, not `Nat`. Unknown opcodes are a
   model error, not a no-op.
3. **ABI input model.** The aligned Solana input region for exactly the
   bytes the program reads: account count, the two account headers, data
   lengths, 96-byte cells, the instruction length and data, and the
   program id. Everything else is abstract.
4. **Refinement theorem** (`execute_spec`). For every input satisfying the ABI assumptions,
   running the model either (a) returns 0 and writes exactly the post-state
   that `CrustToken` specifies, or (b) returns 1 and writes nothing, and
   (a) holds iff the spec's `allowed` and the account guards hold.

## Named obligations

| ID | Statement (informal) | Relates to |
|---|---|---|
| R1 `image_eq` | encoder(table) = pinned 880 bytes | byte identity |
| R2 `decode_safe` | every load/store offset is within the modeled region for a well-formed 2-account input | bounded decoding |
| R3 `accept_iff` | return 0 ⇔ all guards ∧ `allowed U64_MAX b r a n` | `CrustToken.allowed` on bounded domain |
| R4 `conserves_u64` | on accept, new source + new dest = old source + old dest, with no `UInt64` wrap | `CrustToken.conserves` |
| R5 `nonce_step` | on accept, the source nonce becomes n + 1 and the destination nonce is unchanged | `nonce_increases` |
| R6 `reject_unchanged` | on return 1, no byte of either account changed (stores occur only after the last branch) | atomic rejection |
| R7 `frame` | on accept, only the source balance, the source nonce and the destination balance change | field preservation |
| R8 `nat_bridge` | the `Nat` theorems in `CrustToken.lean` instantiate on values < 2^64 | no unbounded-Nat carryover |

## Trusted computing base (explicit)

- The Lean 4.36.0 kernel, and the axioms `propext`, `Classical.choice`, `Quot.sound` only
- That the sBPF v3 model of these 12 opcodes matches the Agave/LiteSVM interpreter
  (checked empirically by the 147 E1 cases, not proved)
- The aligned input-serialization layout for non-duplicate accounts
  (offsets 8 / 10440 / 20872), as documented by Solana's loader
- The ELF loader accepting this header (empirical)
- `WordMem`: every 64-bit load returns a value below 2^64
- Two abstract read functions (byte and word) that need not agree with each
  other. This over-approximates real memory, so the theorems quantify over
  more inputs than a loader can produce, which is sound.

## Not in scope

Runtime fees and rent, duplicate-account serialization, CPI, the hybrid/PQ
mode (rejected by the magic check, not modeled), mint/burn (separate image),
the Pinocchio comparator (it remains E1), and any deployed program (E4).

## Exit criteria for G2-proof

Met in this repository, pending independent reproduction:


All of R1–R8 are kernel-checked with no `sorry` or `admit`, the axiom report
matches the allowlist, and a separate script checks the certificate against
the pinned image hash. If any obligation is still open, the CTC1 label stays
E1 + E2 and nothing is upgraded.
