# Programs behind the figures

Python 3 standard library only. Each program prints a table; its output is committed beside it as `.out`, and `python3 check.py` reruns all seven and compares. `python3 check.py --record` rewrites the outputs.

| Program | What it computes | Chapters |
|-|-|-|
| `params.py` | Shared constants, each with its source | all |
| `tx_sizes.py` | Which signatures fit which transaction; the v1 byte model and its calibration | 3, 11 |
| `wots.py` | A plain Winternitz scheme on the host: sizes, hash calls, syscall compute | 5, 11 |
| `slh_dsa.py` | Hash calls of FIPS 205 verification, priced as Solana hash syscalls | 4, 11 |
| `staging.py` | Write transactions needed to stage large witnesses | 6 |
| `network.py` | Shred capacity with PQ signatures; SIMD-0772 vote traffic | 7, 8 |
| `zk.py` | Groth16 syscall floor; sizes of hash-based proofs | 10 |
| `designs.py` | Per-transaction tables of the four designs | 11 |

These are cost models. They measure nothing on Solana. Keys in `wots.py` come from a fixed test seed and protect nothing.
