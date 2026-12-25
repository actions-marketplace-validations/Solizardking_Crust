# Coming to Crust from another chain

Crust's pitch to every chain is the same: **write the rule once, and get a
machine-checked proof that it holds before anything touches money.** Pick
your background below. Each path is about ten minutes from clone to a
verified receipt, and needs no wallet, RPC or keys.

Every command here was run on Lean 4.36.0 and Python 3.10+ from the repo root.

## Setup (all paths)

```sh
curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y --default-toolchain none
elan toolchain install leanprover/lean4:v4.36.0
```

```sh
prove() {  # usage: prove <starter> <chain>
  d=$(mktemp -d)
  python3 -m crustcli compile "chains/starter/$1.crust" --chain "$2" --out-dir "$d/$1" --with-compact &&
  env -u CRUST_PROVER_URL -u CRUST_PROVER_API_KEY -u CRUST_ARISTOTLE_LIVE \
    python3 -m crustcli prove "chains/starter/$1.crust" --out "$d/$1.json" &&
  python3 -m crustcli verify "$d/$1.json"
}
```

---

## From Solana (Anchor, Pinocchio, native Rust)

**What you already know:** account ownership, signer checks, CU budgets, and
how one missed `is_writable` or unchecked add becomes an exploit.

**What Crust gives you:** the checks *are* the program. Every Crust `u64`
operation traps rather than wraps, and the compiler refuses any source
outside an audited shape instead of guessing.

| | Crust today (LiteSVM, Solders 0.29.0) |
|---|---|
| CTC1 transfer | 880 B ELF, 95 CU on success, 18/18 fixtures |
| CTC1 mint/burn | 1,064 B ELF, 97 / 95 CU, 151/151 fixtures |
| Pinocchio 0.10.2, same 147 cases ([#47](https://github.com/Solizardking/Crust/pull/47)) | 1,688 B / 127 CU at `opt-level=3`; 2,056 B / 259 CU at `opt-level=z` |
| Lean | Exact-ELF refinement of the 880-byte transfer (R1–R8), supply conservation, guard equivalence |

```sh
prove spl_transfer solana
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
pip install solders==0.29.0 && python3 -m native.token_replay /tmp/token.so
python3 -m crustcli ctc1-preview --out-dir /tmp/ctc1-preview
```

Both native images are `fixed-lowering`: the compiler checks your source matches an audited shape, then emits a fixed image. The comparison covers one transfer workload, and a 96-byte CTC1 cell is not feature-equivalent to a 165-byte SPL account.

To keep an existing Anchor client while rewriting a hot instruction, import
the program IDL and edit the generated skeleton:
[Anchor IDL import](anchor-idl.md).

**Not yet:** general sBPF codegen,
CPI, SPL ABI compatibility, mint-cell init and devnet or mainnet deployment.
See [crust-token-native.md](crust-token-native.md).

## From Bitcoin (Script, Miniscript, PSBT)

**What you already know:** UTXOs, value conservation (`inputs = outputs +
fee`), and that Script is deliberately small so it can be reasoned about.

**What Crust gives you:** the same "small enough to reason about" instinct,
taken to its end: state a spend property and have Lean check it, including
universal statements such as "any spend with a missing input is rejected".

```sh
prove bitcoin_payment bitcoin
cat chains/examples/bitcoin_spend.crust     # value conservation + missing-input rejection
```

There is also a prototype that compiles spending policies, such as an owner key with a
delayed backup key, to real Bitcoin scripts and proves their bytes. It is for the local
test network only: see [bitcoin/README.md](../bitcoin/README.md).

**Not yet:** Taproot, real header/UTXO validation, PSBT, settlement or mainnet. The two
specs above are about the Lean model in `chains/bitcoin.py`, not about Script.

## From Ethereum (Solidity, Vyper, Foundry)

**What you already know:** reentrancy, storage-slot bugs, and fuzzing or
Certora to gain confidence.

**What Crust gives you:** properties as first-class source. An
`obligation` sits beside the code it constrains and is kernel-checked, not
sampled.

```sh
prove eth_owned_counter ethereum
cat chains/examples/ethereum_call.crust     # balance conservation, insufficient-funds rejection
```

**Not yet:** EVM bytecode, an ABI, real addresses, receipt-proof
verification. Results are about the Lean model in `chains/ethereum.py`.

## From Zcash

```sh
prove sapling_policy zcash
```

Fee/value arithmetic and an abstract preverified-proof and spent-note gate.
**Not yet:** real notes, nullifiers, keys, ciphertext or Sapling proofs.

---

## What "proved" means here

A verified receipt means Lean's kernel accepted every obligation **about the
model** of that chain. It is not a proof about deployed bytecode. The one
exception is Solana. Native ELFs are replayed against a real runtime, and the
CTC1 transfer image has a kernel-checked refinement from its exact 880 bytes
to the specification. It is scoped: the loader, serialization and opcode
semantics are trusted. See [ctc1-refinement-plan.md](ctc1-refinement-plan.md).
We'd rather you trust a smaller true claim than a bigger false one.

## Where to go next

- [Language guide](language.md) · [Toolchain](crust-toolchain.md) · [Notebook](notebook.md)
- [Starters](../chains/starter/README.md) · [Native token](crust-token-native.md)
