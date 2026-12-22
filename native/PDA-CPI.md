# Native PDA-signed CPI preview

This patch adds an experimental `sbpf-pda-cpi` target to the Crust CLI.
The compiler parses and type-checks a Crust literal seed and emits a
reproducible sBPF v3 ELF directly. The rest of the program is fixed lowering,
not general-purpose PDA or CPI syntax.

The caller accepts exactly two accounts, a read-only zero-data PDA and a
read-only fixed executable helper, and no instruction data. It derives the
canonical address for the current program with the Solana runtime's PDA
syscall, matches all 32 address bytes, builds fixed C-ABI descriptors and
invokes the helper with PDA signer seeds. The helper requires the runtime
signer flag; it does not move funds or mutate application accounts.
Program IDs and keys in the tests are fixtures, not deployment addresses.

## Replay

From the Crust checkout after applying this patch, with Solders 0.29.0
installed in a virtual environment as in `native/README.md`:

```sh
out=$(mktemp -d)
python -m crustcli compile native/examples/pda_cpi.crust --target sbpf-pda-cpi --out "$out/pda-cpi.so"
python -m native.pda_cpi_replay "$out/pda-cpi.so" > "$out/pda-cpi.json"
python -m unittest -v tests.test_native_pda_cpi
```

The first test lane measures a successful nested invocation plus nine
rejections. The unit suite repeats the runtime cases with a different source
literal whose canonical bump is below 255. The reference caller ELF is
1,208 bytes and the canonical fixture consumes 2,588 CU under LiteSVM/Solders
0.29.0. This is not a Rootbit comparison: its Vault Coverage is arithmetic
with no CPI, and this probe does not implement that workload.

This is not an Agave/devnet deployment, a Lean proof, a general account
parser, or a production signing/authorization policy. The next backend
work is declarative account types, typed PDA seeds and constrained CPI
descriptors with writable fixtures and rollback checks.
