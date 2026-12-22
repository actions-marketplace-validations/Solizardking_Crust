# Native CTC1 payout vault (local-only)

A Crust-built sBPF caller derives a canonical vault PDA and uses
`invoke_signed` to authorize an actual payout through the **unchanged**
880-byte CTC1 program. The CTC1 source account is the PDA, so the existing
source-is-authority rule still applies. The fixture starts with balances
100 and 50, pays out 30, and increments the vault's payout counter and
the source nonce. There is no RPC, wallet, deployment or real balance.

The caller has a fixed five-account layout: fixture controller signer,
vault-owned payout counter (8 bytes), two writable CTC1 cells, and a
fixed executable CTC1 callee. The 32-byte instruction embeds the 24-byte
CTC1 transfer ABI followed by a local-only flag for rejecting after a
successful CPI. The fixture controller and program addresses are fixed
test values; **never deploy this example or fund its keys**. The compiler
accepts only a literal seed profile. There is no account initialization,
arbitrary CPI support, production authorization, SPL interop, native PQ
or Lean proof of the new caller. The existing transfer theorem has its
own scope and does not certify this composition.

## Reproduce

From the authorized repo root with `native/requirements-replay.txt` installed:

```sh
out=$(mktemp -d)
python -m crustcli compile native/examples/token_vault.crust --target sbpf-ctc1-vault --out "$out/vault.so"
python -m native.vault_replay > "$out/receipt.json"
cmp native/receipts/ctc1-vault-litesvm.json "$out/receipt.json"
```

See [the replay receipt](receipts/ctc1-vault-litesvm.json). Rejected cases
compare full account objects. Overdraft rejects inside CPI after the caller
writes its counter. The post-CPI test sees the token invocation succeed,
then forces outer failure and verifies both token writes and the counter
write roll back. Wrong controller, missing signer, wrong PDA and foreign
counter owner reject before CPI. The replay only measures local compute.

## Compute units

| Payout, including the token call | Address search at run time | Address built in |
| --- | ---: | ---: |
| Fixture, bump 252 | 7,285 CU | 1,210 CU |
| Candidate, bump 254 | 4,307 CU | 1,220 CU |

The search costs 1,500 CU per attempt, so its price depends on the program
address. A vault address never changes for a given program address and seed.
The compiler now finds the address and bump once (`compiler/pda.py`) and
stores them in the ELF. The fixture always does this. The candidate does it
when you pass `--program-id`, and the ELF without that flag is unchanged.

This does not move trust to the compiler. The runtime still derives the
signer from the seed, the bump and the program that is executing. Tests load
a pinned ELF at another address and confirm that it cannot sign, and that
non-canonical and foreign vault addresses are refused. A pinned ELF only
works at the program address it was built for.

## Parameterized candidate, still offline

`python -m native.build_vault_candidate --controller PUBLIC_KEY --token-program
PUBLIC_KEY --counter PUBLIC_KEY --out NEW_ELF` builds a separate caller.
It accepts public addresses only, requires three distinct non-default
addresses, rejects the original hard-coded fixtures, and records both ELF
digests. It never uses an RPC or signs. The provided replay addresses are
public deterministic fixtures; never fund or deploy them either.

The candidate expects a preallocated 8-byte counter owned by the vault.
Initialize with empty instruction data, the configured controller as a
readonly signer, and the configured counter as a writable signer. Zero is
uninitialized; one counts zero payouts. Payout uses only the original
24-byte CTC1 instruction and requires the configured initialized counter.
The old 32-byte fixture flag is not accepted. The same 880-byte token transfer
ELF is loaded in replay; the candidate enforces the configured callee address,
not an on-chain check of that program's executable digest or upgrade authority.

Reproduce from the repository root with the pinned replay requirements and
Lean 4.36.0:

```sh
work="$(mktemp -d)"
python -O -m native.vault_candidate_replay > "$work/candidate.json"
cmp native/receipts/ctc1-vault-candidate-litesvm.json "$work/candidate.json"
lean -DwarningAsError=true native/VaultCandidate.lean
```

For the pinned build, add `--pinned` to the replay and compare with
`native/receipts/ctc1-vault-pinned-litesvm.json`.

The 12 LiteSVM cases check initialization, payout, nonce replay, natural CPI
overdraft rollback, and authorization and format rejections. The Lean model
checks one-time initialization, authorized successful payout, conservation,
bounded increments, and no modeled commit on authorization/nonce/CPI failure.
Authorization and CPI outcomes are abstract inputs; failed attempts are
modeled as noncommitting. This does not prove the emitted caller, the Solana
loader, the syscall boundary or runtime rollback. The old post-CPI rollback
case is still exercised by the unchanged local fixture.

**Devnet remains blocked.** The transfer ELF cannot create or initialize
token-owned CTC1 accounts. The replay injects them into LiteSVM. On a stock
cluster, allocating zeroed bytes with a program owner does not initialize
them. Do not fund or deploy this candidate as a working payout vault.
A real CTC1 lifecycle needs an authorized initializer for the source PDA and
destination cell, a mint/supply authority and coherent supply accounting,
and initialization and payout rehearsals using normal transactions rather
than injected accounts. If initialization changes the token ELF, the current
transfer certificate does not cover that new executable; re-establish
refinement on the exact candidate and check its caller and CPI assumptions.
After independent review, record finalized program/authority/state readback
and both dump hashes before considering mainnet.
