# What was checked

This package records local checks of 14 Bitcoin wait policies (83 spends) for one research prototype. The runs used Bitcoin's local test network (regtest), Bitcoin Core, and a Lean model of the script. It is not a wallet, it does not use real coins, and it does not pass the script gates.

**Checked** means every case in the stated scope has a recorded result.
**Sampled** means only some cases were tried.
**Not checked** means there is no recorded result here.
**Unknown** means it cannot be decided from the evidence.

| Claim | Label | Evidence | What is missing |
| --- | --- | --- | --- |
| On-time spends are accepted | checked | All 14: accepted by Core and by the Lean model. `wait_check.py` also stops unless each spend is mined. | The receipt does not store the block hashes. |
| Core refuses one block early | checked | Core refused 13 as non-BIP68-final. Wait 1 has no early case, because that would be the coin's own block. | Nothing in this scope. |
| The four other refusals | checked | All 14 refused by Core and by the Lean model: claims one block less, disable bit set, time unit instead of blocks, and transaction version 1. Time unit: Core said non-BIP68-final for 4 and Locktime requirement not satisfied for 10. Version 1: Locktime requirement not satisfied. | Nothing in this scope. |
| Every wait from 1 to 65535 | sampled | 14 values were tried: 1, 2, 16, 17, 127, 128, 255, 256, 257, 1000, 32767, 32768, 65535, and 12,960. | Every other value in that range. |
| The receipt is consistent in itself | checked | [check_receipt.py](check_receipt.py) recounts it and decodes every script without Core or Lean: 0 deviations. A copy with one changed Core result was reported. | It does not repeat the Core or Lean results, and it does not check transaction ids, the block count or the header hashes. |
| The second run matches the first | checked | On 2026-12-25 the new file matched bitcoin/wait-comparison.json byte for byte. | Nothing in this scope. |
| Another machine | not checked | The second run was a fresh clone on the same WSL2 machine. | A run on a different machine. |
| Lean model vs Core on early spends | checked | All 13 early spends are recorded. Core refused each one. The Lean model accepted each one. | The model does not know the coin's age. That Bitcoin refuses such a spend (the BIP 68 rule) is assumed, not proved. |
| Lean theorems for every policy | not checked | The prototype text says the theorems hold for every policy in the language. They are statements about the model. The 14 unit tests, which use Lean, passed. | A proof log in this package. Reading them as Bitcoin needs the assumptions in that text. |
| Random comparison, seed 1 / seeds 2 and 3 | sampled | Earlier published, and not rerun here. Three runs, 4,650 spends: Core and the model agreed. The receipt covers seed 1 only. | Receipts for seeds 2 and 3. |
| What a signature commits to | unknown | The proof does not establish it. Signed only means the signature check accepts this signature for this spend. | What the signature commits to. |
| Witness items over 520 bytes | not checked | The prototype text names this as a known case where the model and Core differ. | A recorded spend with such an item. |
| Relay rules | not checked | These verdicts are consensus results from building blocks, not relay results. | Relay results for these waits. |
| Several inputs, and fees | not checked | A proved spend is one input. The text says nothing about fees, or about spending several policy coins at once. | Those cases. |
| Other ways of family | not checked | `wait_check.py` spends only the delayed way (12,960 blocks). | The other ways. |
| G-CSV gate | not checked | The spec still marks G-CSV NOT YET RUN. These spends are prototype evidence and do not pass that gate. | A recording that meets the spec's own rule. |
| Real network and real coins | not checked | The runs are regtest only. There are no real keys and no real transactions here. | Out of scope for this package. |
| Wallet readiness | not checked | The spec says this is not a statement that a wallet is ready. The prototype has not been audited. | Out of scope for this package. |

How to repeat the run: [MANIFEST.md](MANIFEST.md).

What this does not show, and later steps: [LIMITS.md](LIMITS.md).
