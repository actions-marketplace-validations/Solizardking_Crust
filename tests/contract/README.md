# Contract layer: one `contract` source -> Anchor, Solidity, Lean model

A file whose first word is `contract` is handled by `compiler/contract.py`. The existing `policy`, `fn` and `spec` grammars are untouched.

    python3 -B -m compiler compile tests/contract/escrow_n1.crust --target contract-ir --out n1.json
    python3 -B -m compiler compile tests/contract/escrow_n1.crust --target solidity    --out EscrowN1.sol
    python3 -B -m compiler compile tests/contract/escrow_n1.crust --target anchor      --out lib.rs
    python3 -B -m compiler compile tests/contract/escrow_n1.crust --target lean        --out EscrowN1.lean
    python3 -B -m unittest tests.contract.test_contract
    CRUST_LEAN="$(elan which lean)" python3 -B tests/contract/check_lean.py tests/contract/escrow_n1.crust tests/contract/obligations_n1.lean

| File | Role |
|---|---|
| compiler/contract.py | grammar, checker, contract IR (`crust/contract-ir/v1`) |
| compiler/contract_interp.py | reference semantics, the oracle for differential traces |
| compiler/codegen_solidity.py | uint64/bool/bytes32; checked helpers revert `ERR_ARITHMETIC` |
| compiler/codegen_anchor.py | state PDA plus one PDA per map entry; `hint_<map>` arguments are re-checked |
| compiler/codegen_lean_contract.py | Lean 4 model; actions as `State -> ... -> Except String State` |

Fixtures: N1 (timed escrow with an arbiter), N2 (role-consistency gate) and N3 (replay-safe attestation bound to deal id, chain id and contract id). All are synthetic.

## What was checked

- Unit tests for the checker, the reference interpreter and the `contract-ir` CLI target.
- The Solidity output of N1-N3 compiles with solc 0.8.39. On Foundry, 1,000 random traces per contract matched the reference interpreter; on the peaq agung node (`eth_call`) N1, N2 and N3 replayed 83/83, 83/83 and 84/84 steps.
- The Anchor output builds with anchor-lang 0.32.2 for sBPFv3. On LiteSVM, 1,000 random N3 traces matched the reference interpreter; on Solana devnet N3 replayed 87/87 steps as real transactions.
- The Lean models of N1, N2 and N3 check with Lean 4.36.0. Two obligations on the N1 model (`obligations_n1.lean`) are proved; a changed obligation is rejected.
- Traces, receipts and scripts for the live runs: https://github.com/kevkaseeker-source/solana-peaq-bridge (`phase-c/`, `phase-d/`).

## Not covered

Fidelity is model-level: Lean proofs are about the Lean model, not about the compiled Anchor or Solidity code. Generated code is only as equivalent to the reference interpreter as the differential traces show. No real token transfer, no real clock (time is an explicit `advance_time` action in traces), the signature check is a boolean input, and nothing is audited.
