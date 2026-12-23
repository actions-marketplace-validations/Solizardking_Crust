# Crust test suite

Run from the repository root:

```sh
python3 -m unittest -q
python3 -m unittest tests.test_compiler -v
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -v
```

## Navigation

| Tests | Scope |
| --- | --- |
| `test_compiler.py`, `test_core.py`, `test_stdlib.py` | Language, policy interpreter and compiler |
| `test_program.py`, `test_program_proofs.py` | Programs you write yourself, and the Z3 prover |
| `test_crust_c.py` | C11 subset checks |
| `test_native_*.py`, `test_draft_amm_*.py`, `test_raydium_quote.py`, `test_swap_route.py`, `test_rise_margin.py` | Native sBPF and local replay |
| `test_verify*.py`, `test_*certificate.py`, `test_prover.py` | Verification and proof interfaces |
| `test_rootbit*.py`, `test_client_gen.py`, `test_x402_*.py` | ABI and interoperability |
| `test_studio*.py`, `test_crustcli.py` | Developer experience |
| `test_alpha.py`, `test_ml.py` | Checked numerical and training workflows |

Optional dependencies and platform tools are intentionally not bundled. Use
`requirements-pq.txt` for PQ tests and `native/requirements-replay.txt` for
local native replay; the focused CI workflows declare additional requirements.
Dependency-gated cases report skips when their requirements are unavailable.
Do not interpret an offline test pass as a deployment, audit or proof of the
entire system.

Tests previously located at the root now use the `tests.` module prefix.
For example, replace `python -m unittest test_compiler` with
`python -m unittest tests.test_compiler`. The normal discovery command is
unchanged. Existing public compiler, CLI and SDK import paths are unchanged.

Place new general Python tests here; keep protocol fixtures, benchmark
receipts, and the explicitly separate conformance suite in their existing
directories. Preserve historical receipts and their source hashes.
