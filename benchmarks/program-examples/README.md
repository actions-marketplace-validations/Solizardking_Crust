# Crust beside the Solana Foundation's Rust examples

These rivals were written by other people: the `counter` and `transfer-sol` programs in
[solana-developers/program-examples](https://github.com/solana-developers/program-examples/tree/5848801eaa95a325ea8950054644a2d25eb2064b/basics).
We built them with one pinned toolchain and sent every version the same 200 inputs in LiteSVM.

**In short: Crust matches careful Pinocchio Rust and is well below Anchor and native Rust. Hand-written assembly beats it.**

| Counter: add one | Compute units | Program bytes |
| --- | ---: | ---: |
| **Crust** | 35 | 464 |
| Pinocchio, logs removed | 36 | 10,040 |
| Pinocchio | 286 | 10,560 |
| Native Rust, logs removed | 402 | 29,864 |
| Native Rust | 1,092 | 34,640 |
| Anchor, logs removed | 1,196 | 119,368 |
| Anchor | 1,301 | 119,552 |

| Send SOL from a wallet | Compute units | Program bytes |
| --- | ---: | ---: |
| Assembly | 1,206 | 1,152 |
| **Crust** | 1,215 | 2,104 |
| Pinocchio | 1,218 | 10,728 |
| Native Rust | 2,604 | 59,816 |
| Anchor, logs removed | 2,653 | 95,456 |
| Anchor | 2,764 | 95,696 |

How to read this:

- Writing a log costs compute, and the Crust programs write none. Compare Crust with the "logs removed" rows.
- About 1,100 units of every transfer are Solana's own charge for calling the system program.
- The Pinocchio and native counters do not check who owns the account. Crust and Anchor do.
- These are teaching examples, written to be read, not tuned. They are small, and say little about larger programs.
- Sizes are for different feature sets: the Anchor counter also creates its account.
- The proofs cover the Crust programs only. The authors of the rivals have not reviewed this.

```sh
python3 scripts/pq_registry_gate_tools.py
benchmarks/program-examples/build.sh /tmp/rivals
python3 benchmarks/program-examples/replay.py /tmp/rivals
```

Hashes are in [`results.json`](results.json).
