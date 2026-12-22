# CTC1 native transfer preview and Pinocchio comparison gate

This starts from the merged #40 CTC1 cell, not the separate 88-byte experiment.
The `sbpf-token` compiler target accepts exactly the checked arithmetic profile
in `stdlib/token.crust` and emits an sBPF v3 ELF for one constrained workload.
It is a specialized lowering, not a general Solana compiler.

The entrypoint reads two distinct writable program-owned 96-byte balance
accounts through fixed offsets in Solana's aligned ABI, with no allocation
or full deserialization. This is not yet a reusable typed account-view or CPI
library. It requires exactly two accounts. The source cell must sign with
its own address, and the stored authority must equal that address.
Both accounts must be classical CTC1, and mint identifiers must match.
The 24-byte instruction is amount, expected nonce, expected key epoch,
each little-endian u64. The source nonce advances once after all checks.
No separate authority, hybrid cell, supply instruction, mint initialization,
CPI, SPL wrapper, or cross-chain execution is implemented. Do not deploy
it as a token program.

```sh
OUT=$(mktemp -d)
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out "$OUT/crust-token.so"
python3 -m unittest tests.test_crust_token tests.test_native_token -v
python3 -m native.token_replay "$OUT/crust-token.so"
lean CrustToken.lean
lean native/TokenSupply.lean
```

The local Solders 0.29.0 reference ran 18 fixtures, including 17 rejections
with both balances and account metadata unchanged. On this local baseline:
880-byte ELF, 95 CU on success, 12–90 CU across the tested rejection paths.
The eight #40 Lean theorems independently replayed on Lean 4.36.0.
Two additional Lean lemmas check mint/burn supply accounting in a mathematical
model; the executable does not contain mint or burn.

**Exact-ELF refinement (E3).** `native/check_ctc1_certificate.sh` kernel-checks
that these exact 880 bytes return 0 with exactly the specified three writes
when the CTC1 guards and `Crust.Token.allowed` hold on u64 values, and return 1
with no writes otherwise. The loader, input serialization and sBPF semantics
of the 12 opcodes used are trusted, not proved. See
[ctc1-refinement-plan.md](ctc1-refinement-plan.md).

## Fair comparison and next gates

[Pinocchio](https://github.com/anza-xyz/pinocchio) is the competitor library,
not the token state format. Build a comparator implementing the exact 96-byte
cells, 24-byte instruction, signer/owner checks, error code, and untouched fields
above. Then run its ELF through the same runner; retain both hashes and all
fixture outcomes and compare success and failure CU separately.
`python3 -m native.token_replay --compare PINOCCHIO.so CRUST.so` runs both.
Passing these finite fixtures is necessary but not sufficient for comparable
semantics; review the comparator code and pin compiler and runtime settings.

Next targets are native mint/init/burn and supply checks, reusable typed account
views and an explicit CPI interface, and the same exact-ELF refinement for the
mint/burn image. Keep native PQ off until there is a reviewed chain-native verifier and
binding benchmark; #40's detached integration is not a substitute. Include
registry bytes, signatures, CU and any extra account funding in hybrid results.

## Native mint and burn preview (`sbpf-token-supply`)

A separate 1,064-byte sBPF v3 ELF compiled from `stdlib/token_supply.crust`.
The 880-byte transfer image above is unchanged, so its 95 CU baseline stands.

A 96-byte `CTM1` mint cell uses the CTC1 offsets: mint id @8, authority @40,
supply @72, nonce @80, cap @88. The 24-byte instruction is amount, expected
nonce, op (1 = mint, 2 = burn), each little-endian u64.

- **mint**: accounts `[mint cell, destination CTC1 cell]`. The mint cell signs
  with its own address, which must equal its stored authority. Requires
  `supply <= cap`, `amount <= cap - supply` and `amount <= cap - balance`.
  Supply and balance rise by `amount`; the mint nonce advances.
- **burn**: accounts `[source CTC1 cell, mint cell]`. The source holder signs.
  Requires `amount <= balance` and `amount <= supply`, with a nonzero epoch.
  Both fall by `amount`; the source nonce advances.

Both paths require exactly two distinct, writable, non-executable,
program-owned 96-byte accounts with the same mint id, and return `Custom(1)`
on any rejection.

```sh
OUT=$(mktemp -d)
python3 -m crustcli compile stdlib/token_supply.crust --target sbpf-token-supply --out "$OUT/supply.so"
python3 -m unittest tests.test_native_supply -v
python3 -m native.supply_replay "$OUT/supply.so"
lean native/TokenSupply.lean
lean native/SupplyGuards.lean
```

On the local Solders 0.29.0 baseline: 151 fixtures (23 fixed and 128 seeded
random cases checked against an independent model), with 73 accepted and 78
rejected. Every rejection leaves both accounts byte-identical. Mint costs 97 CU,
burn 95 CU, and rejections 4–91 CU. ELF sha256
`8e776bfc7955038e0515061fa25a92ab526112bfc3287ab6c6ceacc5cd987aa5`.
`native/SupplyGuards.lean` proves that the native subtraction-form guards are
equivalent to the `TokenSupply` model's preconditions and that minted values
cannot exceed u64.

**Evidence level:** `fixed-lowering`; E1 (fixture replay on this exact image) and E2
(model theorems). Not E3: no checked link from these bytes to the model.
The roadmap sequences mint/burn after the CTC1 transfer refinement (G2); treat
this slice as a preview until that gate passes.

Not yet covered: mint-cell initialization, authority rotation or revocation,
SPL interop, CPI, PQ verification and executable refinement. Do not deploy.
