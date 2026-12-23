# Crust Studio: your first policy

Crust is a Solana-first, proof-oriented language. This developer preview
lets you edit a policy and inspect a repeatable simulation, without a wallet
or sending a transaction.

1. From a checkout, run `python3 -m studio` and open the printed local
   URL, then select Solana and keep the sample amount at 0.001 SOL.
2. Select Pay exactly the quote and run it. The simulation accepts it.
3. Select Wrong amount or Replay a used receipt and run again. Compare the
   decision with the first run.
4. Open Typed IR and Trace to see what the interpreter parsed and checked.
   Use Download fixture result to keep the unsigned fixture result.

## What can I use from my chain?

- **Solana:** Run the offline EdgeNet policy lab. This does not deploy an sBPF program.
- **Bitcoin:** Review the planned confirmation-depth interface. The developer fixture
  does not inspect real UTXOs or validate Bitcoin headers.
- **Ethereum:** Review the finalized-evidence interface. No EVM execution or
  receipt-proof validation is included.
- **Zcash:** Review the transparent depth interface. Sapling and shielded
  verification are not included.

Crust Shield is an experimental detached ML-DSA-44 lab, separate from
the playground. It is not Solana TxV2 verification, a wallet, or a way to
authorize a payment. Studio does not currently run the Lean kernel or attach
a chain anchor. Fixture results describe the simulation, not consensus.
