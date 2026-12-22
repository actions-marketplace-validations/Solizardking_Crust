# Verify an sBPF artifact offline

`crust verify-artifact` treats Crust as verification middleware for a compiled
sBPF ELF. The input can be a Crust-built `.so`, or an Anchor, Pinocchio, Steel,
or other SVM program whose ABI you describe. Nothing is deployed. The command
writes a deterministic JSON receipt that records only what was actually
checked.

## Command

```sh
python3 -m crustcli compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
python3 -m crustcli verify-artifact /tmp/counter.so --abi counter --json --out /tmp/counter.receipt.json
```

Required:

- the ELF path
- `--abi`, either a built-in profile (`finance`, `counter`, `checked-debit`,
  `hello`) or a `crust/abi-profile/v1` JSON layout

Optional:

- `--spec` built-in name, JSON predicate (`crust/artifact-spec/v1`), or a
  matching `.crust` filename (`counter.crust`, `checked_debit.crust`,
  `finance.crust`, `hello.crust`)
- `--opcode` to fix the instruction opcode or 8-byte discriminator word
- `--vectors` replay cases (`crust/replay-vectors/v1`), each with
  `instruction_hex`, per-account `data_hex`, and an optional `expect` object
- `--require-proved` to fail unless the symbolic verdict is `proved`
- `--out` receipt path

Install `z3-solver` for symbolic proofs and `solders==0.29.0` for LiteSVM
replay. If either package is missing, the receipt records `unknown` or
`unavailable` with that reason. A missing optional dependency is never
reported as a proof.

## What the receipt contains

Schema `crust/verify-artifact/v1`:

- `elf_sha256` of the exact file
- the resolved ABI layout, including serialized offsets
- LiteSVM replay results, or a clear unavailable/skipped status
- symbolic verdict: `proved`, `counterexample` with replayable instruction
  and account words, or `unknown` with the exact reason
- `scope`, the proof-scope boundary
- `bytecode_verified` true only when the symbolic verdict is `proved`
- `on_chain_verified` always false

`proved` means the modelled sBPF subset, on the declared ABI shape, has no
input that disagrees with the specification. It does not mean the compiler
is correct, compute units were checked, syscalls or CPI were modelled, or
the program was deployed.

## ABI layouts

The finance prover still uses its original hardcoded shape: one 48-byte
writable account and 80 instruction bytes. `verify-artifact` uses the same
aligned Solana serialization, described as data:

- account count, data length, signer/writable bits
- instruction length
- optional opcode offset/size/value or Anchor-style discriminator hex
- accept/reject `r0` codes

Built-in layouts live in `verify/abi.py`. Custom programs supply JSON, for
example `verify/profiles/counter.abi.json`.

The symbolic engine still models a subset of sBPF (64-bit ALU, branches,
8-byte loads/stores, internal calls). Rust programs that use unmodelled
opcodes or syscalls produce `unknown` with that reason. Replay can still
run in LiteSVM.

## GitHub Action

Existing `check`, `compile`, and `gate` modes are unchanged. Artifact
verification is opt-in:

```yaml
- run: python -m pip install z3-solver==5.5.0
- uses: ./
  with:
    mode: verify-artifact
    artifact: dist/program.so
    abi: verify/profiles/counter.abi.json
    spec: native/examples/counter.crust
    require-proved: 'true'
```

Without `z3-solver` the symbolic verdict is `unknown`, and the step still passes
unless `require-proved` is set.

The action writes a receipt path and a fidelity label:
`artifact-proved-model`, `artifact-replay-only`, or `artifact-unknown`.
None of those labels is an on-chain verification claim. Set
`require-proved: true` when CI must fail unless Z3 proved the declared
specification.

## Scope reminders

- Finance `python3 -m verify finance` and `test_verify` still prove the
  original finance ABI.
- Hello uses `sol_log`; the symbolic model reports `unknown`.
- A JSON predicate can only state the accept bit and post-state words. It
  is not a substitute for a full Rust semantics.
- Replay vectors check the listed cases. They are not a proof over all
  inputs.
