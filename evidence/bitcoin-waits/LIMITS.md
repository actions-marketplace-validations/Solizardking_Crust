# Limits

## What this does not show

- Same machine only. The second run was not a different computer. The maintainer has not rerun the checks. CI has not produced a test verdict.
- Not every wait from 1 to 65535. Only 14 values, with one key setup each. For family, only the delayed way was spent.
- Not a match between the Lean model and Core one block early. Core refused 13 spends. The model accepted them. It does not know the coin's age. That Bitcoin refuses such a spend (the BIP 68 rule) is assumed, not proved.
- Not what a signature commits to. The proof does not establish that.
- Not relay rules, not several policy coins in one transaction, and not fees. Not witness items over 520 bytes, a known case where the model and Core differ. Results here come from building blocks.
- Not a passed G-CSV gate. The spec still says NOT YET RUN. The 83 spends are evidence about this prototype only.
- Not a real network, not real coins, and not a ready wallet. The prototype has not been audited.

## Next milestones

Local synthetic checks only. Each one needs its own yes from the maintainer before it starts.

- Another person, another machine. Done when they run this same commit, the receipt SHA-256 is 85139f7d6286b2d6288234fde9feb8ecf33c6296a4a734278d4fe36686eeccde, and they write down the machine and tool versions.
- One gate from the correspondence spec, one gate at a time, on a private regtest node with worthless coins. Done when the note has the Core version, the policy source, the script bytes and their hash, the funding and spending transaction ids, both the accept shape and the fail shape, and whether a failure is consensus or standardness. Call it prototype evidence.
- Receipts for seeds 2 and 3. Done when each seed has its own receipt from a local run. This stays off slot #348 unless the maintainer says otherwise.
- Store raw transactions in the receipt. Done when a new local receipt includes the raw spending transaction for each spend, and the Core and Lean verdicts still match the current file.
