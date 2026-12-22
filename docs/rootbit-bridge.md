# Rootbit × Crust compiler and optimizer bridge

This preview lets a Rootbit program use Crust as a checked-kernel backend
and as a post-compile auditor. Rootbit stays its own language. Crust does
not vendor Rootbit's compiler. Public Rootbit documents that describe the
source language and ABI are
[LANGUAGE.md](https://github.com/SrMessiSOL/rootbit/blob/main/LANGUAGE.md)
and [BINARY.md](https://github.com/SrMessiSOL/rootbit/blob/main/BINARY.md).

Nothing here is a general Rootbit compiler, a deployment, or a formal
proof of a rewritten ELF.

## Two different savings

Keep these claims apart:

| Kind | What changes | What does not change |
| --- | --- | --- |
| **Download / packaging** | Gzip transport bytes of an already-built ELF | Restored ELF bytes, runtime CU, compiler lowering |
| **Runtime CU** | Executed sBPF instructions after a compiler lowering or a verified peephole rewrite | Gzip size is irrelevant |

`crust rootbit-pack` / `rootbit-unpack` only do the first. `crust
rootbit-compile`, `rootbit-peep`, and `rootbit-compare` are the second.
A smaller `.so.gz` is not a CU result. A LiteSVM CU delta is not a
download-size result.

## One-command use

From the Crust repository root:

```sh
python3 -m crustcli rootbit-compile examples/rootbit-bridge/vault_coverage.root \
  --out-dir /tmp/rb-vault
python3 -m crustcli rootbit-compile examples/rootbit-bridge/finance_full.root \
  --out-dir /tmp/rb-add --fixtures examples/rootbit-bridge/add_liquidity.fixtures.json
python3 -m crustcli rootbit-audit /tmp/rb-add/finance_full.so \
  --source examples/rootbit-bridge/finance_full.root
python3 -m crustcli rootbit-compare --before /tmp/rb-add/finance_full.so \
  --after /tmp/rb-add/finance_full.so --profile add-liquidity --seed 4242
python3 -m crustcli rootbit-peep /tmp/rb-add/finance_full.so --report-only
python3 -m crustcli rootbit-pack /tmp/rb-vault/vault_coverage.so \
  --out /tmp/rb-vault/vault_coverage.so.gz
```

Rootbit can treat Crust as an optimizing `--backend crust` by emitting
either supported `.root` source or the JSON IR below, then calling
`crust rootbit-compile`. After Rootbit's own compile, `crust rootbit-audit`
and `crust rootbit-peep` inspect the shipped sBPF bytes.

`rootbit-compile` writes:

- the Crust-lowered `.so`
- the checked `.crust` source
- a JSON receipt with raw ELF size, SHA-256, and LiteSVM CU only when
  `--fixtures` is supplied and Solders 0.29.0 is installed

## Exact-match guarantee

Fixed kernels (`token`, `counter`, `draft-amm`, `finance`, `finance-full`)
emit a bundled Crust image. `rootbit-compile` does that only after the
supplied Rootbit source or JSON IR matches the admitted specification
exactly: same inputs, account flags and fields, and the same statements,
including operators, constants, guards, and store expressions.

A changed operator, constant, rejection condition, or return expression
is refused. The command exits non-zero, prints an explicit error, and
writes no `.so`. `--kernel` can confirm the matched kernel; it cannot
force a bundled image onto a program that does not match. JSON IR
`kernel` is checked the same way. There is no implicit fixture-selection
mode.

The admitted fixed-kernel inputs are:

- [`counter.root`](../examples/rootbit-bridge/counter.root)
- [`token.root`](../examples/rootbit-bridge/token.root)
- [`draft_amm.root`](../examples/rootbit-bridge/draft_amm.root)
- [`finance.root`](../examples/rootbit-bridge/finance.root)
- [`finance_full.root`](../examples/rootbit-bridge/finance_full.root)

`wide-expr` is source-driven translation, not a bundled image. The
emitted Crust function is taken from the supplied straight-line
expression. A partial Add Liquidity program is not accepted as
`finance-full`.

## Supported kernels

| Pattern | Crust target | Notes |
| --- | --- | --- |
| Isolated checked `u64` expression, including Vault Coverage `gross - reserved - owed - pending` | `sbpf-wide-expr` | Source-driven. 48-byte account, 80-byte instruction, result in bytes 0..7 |
| Exact 14-op finance specification | `sbpf-finance-full` | Exact match required. Emits the audited 14-op image |
| Exact six-op finance specification | `sbpf-finance` | Exact match required. Same 48/80 ABI |
| Exact draft AMM specification | `sbpf-draft-amm` | Exact match required. Local fixture ABI |
| Exact CTC1 token specification | `sbpf-token` | Exact match required. Not SPL Token |
| Exact increment-by-one counter | `sbpf-counter` | Exact match required. One writable signer account |

Unsupported Rootbit constructs (CPI, PDA, `invoke`, `u128` programs that
do not match a kernel, and so on) fail closed.

## JSON IR contract

A Rootbit frontend can emit `--emit-crust-ir` as:

```json
{
  "schema": "crust/rootbit-ir/v1",
  "program": "prorata",
  "kernel": "wide-expr",
  "inputs": [
    {"name": "amount", "type": "u64"},
    {"name": "shares", "type": "u64"},
    {"name": "supply", "type": "u64"}
  ],
  "accounts": [
    {"name": "out", "flags": ["mut", "owned"], "fields": [{"name": "value", "type": "u64"}]}
  ],
  "body": [
    {"op": "store", "target": "out.value", "expr": "muldiv(amount, shares, supply)"},
    {"op": "accept"}
  ]
}
```

`kernel` is one of `token`, `counter`, `draft-amm`, `finance`,
`finance-full`, `wide-expr`. For every fixed kernel, the IR body must
match the admitted specification exactly. A kernel tag alone is not
enough.

## `rootbit-abi-1` clients

Rootbit also emits `rootbit-abi-1` JSON (`format`, `program`,
`accounts` with `signer` / `writable` / `flags` / `size` / `fields`,
and `inputs` with `name` / `offset` / `type`). `crust idl-import`,
`crust idl-export`, and `crust client-gen` accept that file.
`idl-export` and `client-gen` auto-detect `"format": "rootbit-abi-1"`;
`--abi-format rootbit-abi-1` forces the adapter. `idl-import` requires
the format field.

```sh
python3 -m crustcli idl-import fixtures/rootbit-abi-1/v1/manifest.rootbit-abi-1.json --check
python3 -m crustcli idl-export fixtures/rootbit/decisions.abi.json --format anchor
python3 -m crustcli idl-export fixtures/rootbit/decisions.abi.json --format codama
python3 -m crustcli client-gen fixtures/rootbit/decisions.abi.json --out-dir /tmp/decisions-clients
```

`fixtures/rootbit-abi-1/v1/` is the versioned comparison fixture:
one `vault` instruction, four account-meta flag pairs, three custom
errors, and committed Anchor, Codama, Rust, and TypeScript output.
The supported subset and the verify commands are in
[../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md](../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md).

The adapter maps the packed Rootbit layout onto Anchor 0.30+ IDL and a
Codama `rootNode`. Native Rootbit instruction bytes are the packed
inputs (80 bytes for the finance `decisions` fixture) and account data
is the declared fields (48 bytes). Generated Rust, `no_std` CPI, and
TypeScript clients pack that native layout. Anchor discriminator arrays
in the exported IDL are a mapping for Anchor tooling only.

## Auditor, Add Liquidity, and peepholes

`crust rootbit-audit` decodes the ELF with the same primitives as
`cu-report` and reports:

- multi-instruction 64-bit constant construction versus `lddw`
- `lddw rX, 0x100000000` followed by `div` / `mod` / `mul` by `rX` <!-- pragma: allowlist secret -->
  (32-bit limb splitting). The finding lists the `lddw` PC, every use
  PC, and the use count. The compiler fix is `rsh 32` / `lsh 32` /
  `and 0xffffffff`.
- wide multiply/divide without a visible 64-bit product fast path
- stack spill/reload sites, including Add Liquidity hot spots
- redundant moves
- unused sections and padding (**download size**, not CU)

Add Liquidity (opcode 5) is a first-class profile. The auditor finds the
dispatch (`jeq …, 5` or the `jgt 5` / `jle 4` fallthrough), walks the
reachable body, and lists only redundant instructions that the
disassembly actually shows, with PC and text.

`crust rootbit-peep` reports or applies conservative rewrites:

- identity `mov64 rX, rX`
- ALU identities (`add 0`, `mul 1`, …)
- `lddw` of a signed 32-bit immediate → `mov`
- jumps whose both edges fall through
- store/reload of the same stack slot, including a join target when
  every incoming predecessor establishes the same slot holder
- copy-back, including a join target when every predecessor already
  has the two registers equal
- a later reload of an unchanged slot after a join-target load, rewritten
  to `mov` from a live holder (for example
  `ldxdw r3, [r10-24]; div r3, 20; ldxdw r2, [r10-24]` when `r0` still
  holds the stored value)

When predecessors disagree, the finding stays held and lists the exact
incoming predecessor PCs so the upstream compiler can fix the spill.
Rewrites keep jump offsets consistent with the surviving instructions.
Every applied rewrite sets `proof_recheck_required`.

Held findings stay in the report with the upstream compiler change
Rootbit can make. After any applied rewrite:

1. Re-run LiteSVM on the same frozen inputs, including rejections,
   boundaries, and unknown opcodes (`rootbit-peep --verify` or
   `rootbit-compare`).
2. Recheck formal proofs and independent verifiers on the new bytes.
3. Fold the same pattern into Rootbit's own emitter so the compiler owns
   the sequence.

[Rootbit issue 17](https://github.com/SrMessiSOL/rootbit/issues/17)
reported a post-compile peephole on the v3.5 range binary
(8,392 → 8,200 bytes and a lower mean CU on that issue's corpus). Those
figures are the issue's report. This toolkit prints only what it measures
on the ELF and fixtures you supply.

## Frozen before/after comparison

`crust rootbit-compare` loads two ELFs into isolated LiteSVM instances
and replays identical payloads. Profiles:

- `vault-coverage` — checked subtraction, accept and underflow
- `add-liquidity` — opcode 5 accepts, rejections, and unknown opcodes
- `finance-full` — opcodes 0–15 plus generated cases

Each side is checked against the independent oracle before CU is
compared. Rejected cases must leave the account unchanged and fail with
compact error 1. The receipt records wins/ties/losses separately for
accepted and rejected cases. `output_mismatches` must be 0. This is a
differential measurement, not a proof.

## Compiler passes Rootbit can adopt

These are Crust lowering choices, described so they can be reimplemented
upstream. They are not a license to copy Crust sources.

1. **`lddw` for 64-bit constants** instead of `mov`/`lsh`/`or` chains.
2. **64-bit product fast path** when `a * b < 2^64`, with the wide path
   only when the high half is nonzero.
3. **Register-resident wide mul/div** (keep normalization state in
   registers; spill only when the ABI requires it).
4. **Constant-fee `muldiv`** when the product fits in `u64`.
5. **Fewer stack spills** in hot blocks; reuse a live register instead of
   reloading an ABI word the disassembly shows is still live.
6. **Peepholes above**, then proof recheck.

## Scope

Local developer preview. Synthetic fixtures only. No wallet, RPC, or
deployment. A successful compile, audit, gzip round trip, or LiteSVM
replay is not an audit of Rootbit or Crust, and is not a claim about
live fees.
