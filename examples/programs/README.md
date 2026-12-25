# Example programs

Each file holds a Solana program and the rules it must keep. Open one in Studio to prove it in your browser, or run `crust program FILE --out-dir build`.

| Program | What it does | Studio |
| --- | --- | --- |
| [piggy_bank](piggy_bank.crust) | A beginner piggy bank: add coins, but never past the cap you chose | [Open](https://studio.crust.trade/#program=piggy_bank), or [beginner mode](https://studio.crust.trade/#beginner) |
| [agent_budget](agent_budget.crust) | An AI agent can never spend past the limit its owner set | [Open](https://studio.crust.trade/#program=agent_budget) |
| [escrow](escrow.crust) | A buyer's SOL goes to the seller or back to the buyer | [Open](https://studio.crust.trade/#program=escrow) |
| [token_escrow](token_escrow.crust) | The same for USDC and other SPL tokens | [Open](https://studio.crust.trade/#program=token_escrow) |
| [rescue_refund](rescue_refund.crust) | A synthetic position refund: not before the deadline, exact collateral, only to the owner's escrow, at most once | Prove it on your machine |
| [key_vault](key_vault.crust) | A record of a wallet's post-quantum key set, where no epoch works twice | [Open](https://studio.crust.trade/#program=key_vault) |
| [swap_pool](swap_pool.crust) | The accounting of a swap pool. It holds no tokens | Prove it on your machine |
| [launch_curve](launch_curve.crust) | A token launchpad with a bonding curve | [Open](https://studio.crust.trade/#program=launch_curve), and prove it on your machine |
| [pay_once](pay_once.crust) | A fund that pays each invoice once, by random ID | Prove it on your machine |
| [shrincs_signer](shrincs_signer.crust) | A stateful signer counter two copies race on; no value is released twice, and an uncertain copy can only take the stateless path | Prove it on your machine |

To write your own, see [Write a program](../../docs/write-a-program.md). These examples are unaudited, so don't use them with real funds.
