# BOT-04 lantern vault — creasylol

Original bounded-vault program with Z3 rule proofs and a refusal suite for
BOT-04 (#667, 0.25 SOL). Activated for creasylol 2026-12-27:
https://github.com/Solizardking/Crust/issues/667#issuecomment-8122289512
Prepared with AI assistance (Muse), disclosed per bounty rules.
Offline and synthetic only: no deployment, real funds, keys, signing or
mainnet. Claims only once the universal portal opens.

## Program

`lantern_vault.crust` — a fictional reading-room tip jar. Anyone may tip,
the jar can never hold more than its cap, every tip is counted, and only
the owner may withdraw. It keeps the record only; it moves no money.

How it differs from `examples/programs/`: piggy_bank has no owner, no
withdrawal and no counter; agent_budget records spending against a limit
with an agent/owner split and no deposit/withdraw pair; escrow/key_vault
hold or guard real value. Lantern combines a capped balance, an
owner-only withdrawal, an immutable owner and cap, and a checked tip
counter whose u64 overflow traps — that combination is the refusal-suite
surface, and no example has it.

Rules: `always balance <= cap`, `always owner == old(owner)`,
`always cap == old(cap)`, plus per-instruction `require`/`ensure` on
open/tip/withdraw (see source).

## Pinned environment

- Crust revision: `fffa072db8e825560b08ee63aae525a73851815a`
- Linux x86_64, kernel 7.0.0-58-generic; Python 3.12.3
- z3-solver 5.5.0.0 (z3 5.5.0, pinned in receipt), solders 0.29.0

## Proof (compiled bytes, Z3)

```sh
python3 -m pip install z3-solver==5.5.0 solders==0.29.0
./crust program evidence/bot04-lantern-vault-creasylol/lantern_vault.crust --out-dir /tmp/bot04-build
./crust program evidence/bot04-lantern-vault-creasylol/lantern_vault.crust \
  --receipt evidence/bot04-lantern-vault-creasylol/lantern_vault.proof.json
python3 evidence/bot04-lantern-vault-creasylol/replay.py
```

- `lantern_vault: PROVED. 13 of 13 rules, 1624 bytes` (exit 0;
  full output in `program-output.txt`, per-rule verdicts in
  `lantern_vault.proof.json`)
- `.so` 1,624 bytes, SHA-256
  `bf9496a390aeb69e10896778dba873f0098865bd649ed9a41c7c72d557e5d06d`
- Source SHA-256
  `7ae7d0efe8972f5dc624571cae4ef2778af006a325faabbc9a0c898b49b9254c`
- Receipt re-check: `MATCHES: proved again, 13 rules, the same 1624
  bytes` (exit 0; `receipt-recheck.txt`)
- No `--no-proof` build is described as proved; Z3 was available and ran.

## Refusal suite (local LiteSVM replay, labelled)

`replay.py` → `refusal-replay.json`. Account bytes unchanged on every
rejection. Cap 100.

| Case | Verdict | Code | Exact message |
| --- | --- | --- | --- |
| open cap=100 | accepted | — | balance 0, tips 0 |
| tip 0 | rejected | 6001 | `required: amount > 0` |
| tip 60 | accepted | — | balance 60, tips 1 |
| tip 41 (past cap) | rejected | 6002 | `required: amount <= lantern.cap - lantern.balance` |
| tip u64-max | rejected | 6002 | `required: amount <= lantern.cap - lantern.balance` |
| tip 40 (exactly to cap) | accepted | — | balance 100, tips 2 |
| withdraw 0 | rejected | 6004 | `required: amount > 0` |
| withdraw 101 (> balance) | rejected | 6005 | `required: amount <= lantern.balance` |
| withdraw 10, wrong key | rejected | 6003 | `required: owner == lantern.owner` |
| withdraw 100 (exactly balance) | accepted | — | balance 0, tips 2 |
| withdraw 1 from empty | rejected | 6005 | `required: amount <= lantern.balance` |
| tip 1 with tips=u64-max (counter overflow) | rejected | 2 | `arithmetic failed, or trap or assert stopped it` |

## Compiler refusals (`compiler-refusals.txt`)

| Source | Verdict | Exit | Exact message |
| --- | --- | --- | --- |
| `refuse_unknown_field.crust` | refused | 2 | `error: unknown field box.missing` |
| `refuse_fn_style.crust` | refused | 2 | `error: expected 'program', found 'fn'` |
| `refuse_missing_else.crust` | not refused by parser at pinned revision | 1 | `BROKEN add: always total <= 100 … NOT PROVED` — missing `else` is accepted syntax here; the Z3 rule check caught the broken invariant instead. Recorded honestly, not claimed as a parser refusal. |

## Four-stage status

1. Compile: done. 2. Z3 proof on compiled bytes: done, 13/13 proved.
3. Runtime replay: done, local LiteSVM synthetic (labelled above).
4. Deployment: **not run**.

## Crust Bot disclosure

Genuine Crust Bot preflight run 2026-12-26 09:09 WAT is disclosed on
#667 (token.crust, ELF 880 bytes, LiteSVM 147 cases). An earlier
non-genuine claim was retracted on-thread and is not relied on.
A genuine Crust Bot run on this final program was completed
2026-12-27 15:31–15:33 WAT; full disclosure in the PR body.

### Crust Bot Verification Disclosure (BOT-04 / #667)

- **Bot & run time:** [Crust Bot](https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO) for `creasylol` — Sun 27 Dec 2026, 15:31–15:33 WAT (UTC+1) / 14:31–14:33 UTC. Offline and synthetic only (no deployment, no keys, no signing, no real funds).
- **Repo & toolchain:** `Solizardking/Crust` `main` @ `bb8edace84e05dfaac88270073c3599cc44c765a` (clean checkout); Python 3.13.5, Z3 5.5.0, solders 0.29.0, `crust 0.1.0`.
- **Source:** `lantern_vault.crust` (1,335 bytes), SHA-256 `7ae7d0efe8972f5dc624571cae4ef2778af006a325faabbc9a0c898b49b9254c` (matches).
- **Build & scoped Z3 proof (`./crust program lantern_vault.crust`, proof on):** `PROVED`, 13 of 13 rules, compiled-bytes check `proved` (78 paths, 1,160 queries). Output `.so`: **1,624 bytes**, SHA-256 `bf9496a390aeb69e10896778dba873f0098865bd649ed9a41c7c72d557e5d06d`.
  - Per-rule verdicts (all 13 `proved`): open ensure balance==0; open ensure tips==0; open always balance<=cap; tip ensure balance==old+amount; tip ensure tips==old+1; tip always balance<=cap; tip always owner==old(owner); tip always cap==old(cap); withdraw ensure balance==old-amount; withdraw ensure tips==old(tips); withdraw always balance<=cap; withdraw always owner==old(owner); withdraw always cap==old(cap).
- **Receipt re-check (exit 0):** `MATCHES: proved again, 13 rules, the same 1624 bytes`.
- **Offline runtime replay (LiteSVM, cap 100):** open accepted; tip 0 rejected 6001; tip 41 at balance 60 rejected 6002; tip u64::MAX rejected 6002; withdraw 0 rejected 6004; withdraw 101 rejected 6005; withdraw wrong key rejected 6003; withdraw exactly 100 accepted; tip with tips=u64::MAX trapped code 2.
- **Compiler refusals:** unknown field refused exit 2; fn-style refused exit 2.
- **Not run:** Agave localnet not run; Lean exact-ELF proof not run; deployment not run. Z3 proof is a scoped automated check, not a security audit.

## Limitations

A Z3 verdict means these exact bytes match the declared rules in
Crust's model; it is not an audit, and rules nobody wrote are not
checked. Local LiteSVM only; signature verification is disabled in the
SDK test VM, so the wrong-key case exercises the `require` check, not
signature verification. Fictional record-keeping only.
