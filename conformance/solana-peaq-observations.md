# Solana and peaq observations

Kevin Ehrentraut ([GitHub](https://github.com/kevkaseeker-source), [X @KEBNH123](https://x.com/KEBNH123)), 23 December 2026.

The [public Phase A specification](https://github.com/kevkaseeker-source/solana-peaq-bridge/blob/149c21032891560643d313f347f2887083d89be3/handover.crust) is part of an offline adapter study with six model statements and 20 distinct tests. Those checks cover the model and adapter only. Phase C remains local. I conducted this research in my personal capacity.

This contributor report uses an unpublished Crust extension that generates Anchor and Solidity. It is separate from the [Raydium replay](raydium-234-replay.md). The results describe local records of a testnet experiment and cannot be reproduced from upstream Crust alone.

| Check | Observed result |
|---|---|
| N3 on Solana devnet via generated Anchor | 87/87 transaction steps matched |
| N3 on peaq agung | 84/84 simulated steps matched |
| N1 and N2 on peaq agung | 83/83 simulated steps each matched |
| Solana to peaq demonstration | 7/7 steps matched |

The script checked an approval on Solana before replaying a predefined attestation trace on agung. The trace accepted the first submission and rejected a replay and an incorrect chain ID. Signature validity was a boolean input. Agung used eth_call without persistent state changes. The test demonstrates selected cases only. It establishes neither cryptographic cross-chain verification nor general equivalence.

[Input and receipt hashes](solana-peaq-observations.json) identify the local files. The hashes alone cannot verify execution.
