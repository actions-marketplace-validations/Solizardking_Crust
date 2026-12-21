# Crust benchmarks: replay the numbers

From an authorized source checkout, use Python 3.12 and install the pinned
replay dependencies into a virtual environment:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r native/requirements-replay.txt
out=$(mktemp -d)
```

## Native Solana compute

| Workload | What was measured | Reproduce |
|---|---|---|
| Payment vault | 19 local cases, 2,827 CU on payout including CPI, 2,424-byte caller | [Studio and replay](../native/PAYMENT.md) · [receipt](../native/receipts/payment.json) |
| CTC1 transfer quickstart | 95 CU accepted, 81 CU for stale nonce; 880-byte ELF | `python -m native.token_quickstart --out-dir "$out/token-demo"` · [receipt](../native/receipts/ctc1-quickstart.json) |
| CTC1 Rust developer preview | Typed Rust client, LiteSVM success and rejection fixtures, scoped receipt | `python3 -m crustcli ctc1-preview --out-dir "$out/ctc1-preview"` · [quickstart](../docs/ctc1-rust-quickstart.md) |
| CTC1 transfer fixtures | 147/147 matched and successful transfer at 95 CU | `python -m native.token_replay "$out/token-demo/transfer.so"` · [Pinocchio comparison](https://github.com/Solizardking/Crust/pull/47) |
| CTC1 mint and burn | 151/151 matched; mint 97 CU, burn 95 CU | Compile `stdlib/token_supply.crust` with `--target sbpf-token-supply`, then `python -m native.supply_replay /path/to/supply.so` · [recipe and scope](../docs/crust-token-native.md) |
| Checked-debit canary | 136 cases per build; reference 12 CU on success | `python -m native.benchmark_canary` · [results and limits](../native/BENCHMARK.md) |
| PDA-signed CPI | Runtime PDA derivation and nested signer check | [Build, replay and receipt](../native/PDA-CPI.md) |
| CTC1 payout vault | PDA-signed transfer plus full-account rollback after CPI | [Replay guide](../native/CTC1-VAULT.md) · [receipt](../native/receipts/ctc1-vault-litesvm.json) |
| Finance vs. Rootbit | 60,000 accepted pairs in the unmodified Rust harness; Crust implements 6 of 14 operations | [Pinned full baseline](rootbit-vault-coverage/README.md) · [native replay](../native/FINANCE-PORT.md) · [receipt](../native/receipts/finance-six-op.json) |
| Draft AMM vs. Rootbit 3.5 | 802 LiteSVM swaps: 77/85 CU at the u32 boundary; mean CU lower on 8 of 8 pool sizes | [Recipe and scope](draft-amm-802/README.md) · [receipt](../native/receipts/draft-amm-802.json) |

The quickstart writes a rebuilt ELF and JSON receipt. Nothing touches a
wallet, RPC, or network after dependencies are installed. Replay measures
the emitted program in a simulator, not live network fees. Do not compare
CU across different workloads or claim a full-suite ranking from a subset.
For CTC1 artifact refinement, see [the separate Lean evidence](https://github.com/Solizardking/Crust/pull/55).
Native CTC1 is classical-only and not SPL-compatible by claim or implication.

## Prover benchmarks (separate from Solana CU)

[Crust Prover Pilot](https://github.com/Solizardking/crust-prover-pilot) is
the Apple Silicon / Lean 4.36.0 proof-drafting smoke test. Start with its
synthetic-only corpus and report held-out kernel passes, format rejections,
Lean rejections, and the exact toolchain/checkpoint/split. A model proposal
is not a proof until Lean accepts it. No performance lift is claimed here.
Access may be restricted; do not publish private data, outputs or weights.
