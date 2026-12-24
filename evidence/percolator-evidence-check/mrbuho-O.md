# Percolator Evidence Check: native Windows 11

**The documented command crashes on a default Windows setup, and PR #26 fixes only part of it.** With the PR, the crash is gone and both fixture checks pass, but all seven replays still fail. A four-line change on top of the PR gave me a full pass, 7 of 7, exit 0.

**Two of my eleven bad edits got through.** The important one: I weakened R-1's theorem until it said nothing and kept its name. The report still printed the original rule with PASS.

Assignment: [Crust#259](https://github.com/Solizardking/Crust/issues/259). Runs on 2026-12-23 and 24, UTC.

## Results

Each clone was fresh and had Git for Windows' `core.autocrlf=true`. The patched clone reused the Crust and Anton checkouts from the run before it.

| Source | Command | Exit | Result |
| --- | --- | ---: | --- |
| `fceb99c1284a0ecb1b16f02372f13e649ba22f12` | `python3 crust/evidence_check.py --out report.md` | 1 | Crash, no report |
| same clone | `python -X utf8 crust/evidence_check.py --out report.md` | 1 | 9 of 9 proofs and 1,800 model cases pass. Both fixture checks and all 7 replays fail |
| [percolator-crust#26](https://github.com/Solizardking/percolator-crust/pull/26) at `4f113fb28a92e1d9ee50d6575d7363e0c5c4fae4` | `python3 crust/evidence_check.py --out report.md` | 1 | Proofs, comparison and both fixture checks pass. **All 7 replays fail** |
| the same commit plus the patch below | same | 0 | Everything passes, 7 of 7 |

### 1. Crash

```text
  File "crust/evidence_check.py", line 100, in proofs
    source = (EVIDENCE / f"{MODEL}.lean").read_text()
UnicodeDecodeError: 'charmap' codec can't decode byte 0x90 in position 3361: character maps to <undefined>
```

Python reads the file as cp1252. The crash exits with 1, which the script documents as "something failed". A script that only looks at the exit code would read this as a failed proof. Exit 2, "could not run", would be accurate.

### 2. Git's line endings

Git wrote CRLF, so `src/Abi.antt` was 99,864 bytes on disk and the generator expected 99,423. The `.gitattributes` in PR #26 fixes this.

### 3. The compiler's line endings, still open in PR #26

With PR #26, all seven replay receipts still differ from the recorded ones in one field, `generated_python_sha256`. The pinned Crust compiler saves its output with `args.out.write_text(output)` (`compiler/__main__.py:151` at `d435a917441a`), and Python writes that as CRLF on Windows. The replays then hash those bytes. Git settings can't change this.

This patch to percolator-crust fixes it without moving the Crust pin. Apply the same edit in `crust/replay_op9.py`, `replay_op9_prenav.py`, `replay_op9_tail.py` and `replay_op56.py`:

```diff
-    generated = output.read_bytes()
+    generated = output.read_bytes().replace(b"\r\n", b"\n")  # Windows writes CRLF
```

For later versions, `write_text(output, newline="\n")` in Crust's compiler would fix the cause. That call was still unchanged at Crust `06263af`. I haven't tested that second change.

## Edits that should be caught

I made these one at a time in a scratch copy of the patched version and restored the file after each. The copy passed with exit 0 before the first edit and after the last.

| Edit | Exit | Caught by |
| --- | ---: | --- |
| Lean `settle` no longer checks the unlock slot | 1 | Lean refuses the file, so all nine rules fail |
| Lean `settle` no longer checks the deposit lockup | 1 | **Model comparison only.** All nine rules pass |
| Lean `settle` needs `unlock < slot`, with the R-7 proof repaired | 1 | Model comparison only |
| Lean `request` stores a cap one too high | 1 | Model comparison only |
| Lean `deadShares` changed from 1000 to 0 | 1 | Model comparison only. R-6 still prints "At least 1,000 shares" with PASS |
| `sorry` in the R-6 proof | 1 | Proofs: `it rests on sorryAx` |
| One digit changed in `src/Abi.antt` | 1 | ABI fixture check, and replays drop to 3 of 7 |
| `settle_payout` in `vault_op9.crust` pays one too much | 1 | Model comparison and replays |
| One digit changed in `crust/op9-model-receipt.json` | 1 | Replays |
| **R-1's theorem weakened, name kept** | **0** | **Not caught** |
| **R-1's text in SPEC.md changed to "pays exactly the cap"** | **0** | **Not caught** |

For the weakened theorem I changed R-1's conclusion from `pay ≤ s.exitCap` to `pay ≤ s.exitCap ∨ True`, which is always true. The checker confirms that a theorem with the right name exists and is proved. It never looks at what the theorem says.

**A fix that works:** keep each expected statement in a separate file and make Lean compare it with the theorem. For R-1:

```lean
example : ∀ {s s' : State} {nav slot lockup pay : Nat},
    settle s nav slot lockup = some (s', pay) → pay ≤ s.exitCap :=
  @settle_never_pays_more_than_the_request_cap
```

Lean accepts this with the original theorem and reports a type mismatch with the weakened one. It doesn't protect the English text. #263 found the same gap with R-6, and only a reader can check that part.

## The nine rules

I found no rule that is false for this model.

| Rule | Note |
| --- | --- |
| R-1, R-2 | Correct, but both are only upper limits. A settle that paid zero would satisfy both |
| R-3, R-4 | Match the theorems |
| R-5 | Correct. The theorem uses `nav - pay`, and Lean's natural subtraction stops at zero, so I proved separately that `pay ≤ nav` always holds. "Value" means the NAV passed to that settle |
| R-6 | Matches, but the 1,000 is in `deadShares`, not in the theorem |
| R-7 | Narrower than it reads. The theorem covers a settle on the exact state the request returned. In a real vault, other receipts can change the totals in between. A rule on the stored `unlock` avoids that |
| R-8 | Covers share counts only. The old `unlock` and `exitCap` are cleared, not restored, and the text could say so |
| R-9 | Needs "if it starts covered", because the theorem assumes `Backed s`. With one receipt in the model, it doesn't show that `totalPending` equals the sum over all receipts |

**Missing rules.** Nothing covers the deposit lockup, the cap set at request, or the exact payout, so those bugs are left to the 1,800 comparison cases. These four theorems cover them. Lean 4.36.0 accepts all four, with `propext` as the only axiom. Removing the lockup check or raising the cap by one makes these fail, while the original nine still pass. #263 also suggested the exact payout rule.

<details>
<summary>Four theorems to add before <code>end VaultQueue</code></summary>

```lean
theorem settle_pays_the_smaller_of_cap_and_pro_rata {s s' : State} {nav slot lockup pay : Nat}
    (h : settle s nav slot lockup = some (s', pay)) : pay = min (s.pending * nav / s.total) s.exitCap := by
  unfold settle at h
  split at h <;> simp at h
  exact h.2.symm

theorem settle_waits_out_the_deposit_lockup {s s' : State} {nav slot lockup pay : Nat}
    (h : settle s nav slot lockup = some (s', pay)) : s.lastDeposit + lockup ≤ slot := by
  unfold settle at h
  split at h <;> simp at h
  rename_i c
  exact c.2.2.2.2.2.2

theorem a_request_fixes_the_cap_and_queue {s s' : State} {req nav slot delay : Nat}
    (h : request s req nav slot delay = some s') :
    s'.exitCap = req * nav / s.total ∧ s'.pending = req ∧ s'.totalPending = s.totalPending + req
      ∧ s'.unlock = slot + delay := by
  unfold request at h
  split at h <;> simp at h
  subst h
  simp

theorem a_settle_waits_for_the_stored_unlock {s s' : State} {nav slot lockup pay : Nat}
    (h : settle s nav slot lockup = some (s', pay)) : s.unlock ≤ slot := by
  unfold settle at h
  split at h <;> simp at h
  rename_i c
  exact c.2.2.2.2.2.1
```

</details>

## Setup and time

- Windows 11 Pro 10.0.26200, x86-64, 24 logical cores. The sandbox I ran in wouldn't show the CPU model.
- Python 3.13.7, Git 2.39.1.windows.1, and Lean 4.36.0 from the official Windows zip, without elan. Zip SHA-256: `5af5f955df6cfe37082d71c56c7d47fe620faa9f59e14b917b43976c08dc676b`.
- I had read `evidence_check.py` and found the crash before activation, so this isn't a first-time reader's time. From starting the first run to a finished UTF-8 report took 2 min 14 s, with Lean already downloaded.
- The first Lean run was slow: 99.9 s in all, against 20.6 s for the PR #26 run, which also fetched the tools. I don't know why.
- **What I had to work out:** the failed-replay row names `verify_op9_receipts.py`, but that command needs `--crust-home` and `--out-dir`. Printing the full command and the first field that differs would have led straight to the line-ending problem.

## AI use and what I didn't check

An AI agent, Claude, working on the mrbuho-O account, ran the commands, found the causes and wrote this report.

I didn't run `--antt`, LiteSVM, WSL, other Windows or Python versions, or a clone with `autocrlf=false`. The patch hasn't been tested on Linux or macOS. The replace does nothing when the output has no CRLF. These checks cover models and synthetic inputs, not the deployed program, and this isn't a security audit.

## Full output

<details>
<summary><code>fceb99c</code> with <code>python -X utf8</code>, exit 1</summary>

````markdown
# Percolator Evidence Check

Source: `fceb99c1284a`. Crust `d435a917441a`, Anton `f975a1a33166`, Lean 4.36.0.

## 1. Proofs

Vault withdrawal queue, checked by the Lean kernel through Anton. These are about a Lean model (`crust/evidence/VaultQueue.lean`), not the deployed program.

| Rule | Result |
| --- | --- |
| A settle pays at most the cap fixed when the withdrawal was requested (`settle_never_pays_more_than_the_request_cap`) | PASS |
| A settle pays at most the queued shares' fraction of the vault's value (`settle_never_pays_more_than_pro_rata`) | PASS |
| The vault's shares, its pending shares and the receipt's shares each drop by exactly the queued amount (`settle_burns_exactly_the_queue`) | PASS |
| A second settle of the same queue is refused, whatever the NAV and slot (`a_settled_queue_cannot_settle_again`) | PASS |
| Value per share for everyone still in the vault does not go down (`settle_never_lowers_the_value_of_remaining_shares`) | PASS |
| At least 1,000 shares stay in the vault (`settle_leaves_the_dead_shares`) | PASS |
| A request cannot settle before its slot plus the vault's delay (`a_request_waits_out_its_delay`) | PASS |
| Cancelling a request restores the vault's and the receipt's share counts (`cancel_gives_back_what_request_queued`) | PASS |
| After any sequence of requests, cancels and settles, the queue is still covered by the receipt's shares and the vault's counters (`the_queue_stays_backed_through_any_history`) | PASS |

AnTT proofs in `src/`: NOT RUN here. Pass `--antt` to re-check them; README.md records the last full check.

## 2. Local execution

| Check | Result |
| --- | --- |
| ABI fixtures match their generator | FAIL |
| Op 9 settle fixture agrees with an independent derivation | FAIL |
| Crust replays its seven models against the recorded receipts | FAIL, 0 of 7. Run `crust/verify_op9_receipts.py` for the reason |
| The proved Lean model and the Crust model give the same answer | PASS, 1800 cases, 904 accepted and 896 refused by both |
| Compiled programs in LiteSVM | NOT RUN here. `crust/lifecycle-replay-receipt.json` records an earlier run |

## 3. Not settled by this check

- **The deployed program.** Nothing here proves anything about sBPF bytecode.
- **Whether the models match the handlers.** The Lean, Crust and AnTT models were each written by reading source. Fixtures and the comparison above test that; they do not prove it.
- **NAV.** It is an input. How the vault values its portfolio is not modeled.
- **Accounts and the token transfer.** Signers, owners, PDAs and the Core CPI are outside the proofs in the table.
- **The rules themselves.** An agent drafted them, and no Percolator maintainer has reviewed them.

## Pick the next rule

Add a line to `crust/evidence/SPEC.md` and a theorem of the same name, then run this again. Until it is proved it shows as a failure.

Time: get tools 0.2s, fixtures 0.2s, replay 0.7s, proofs 92.5s, model comparison 99.5s. Side by side, 99.9s in all.
````

</details>

<details>
<summary>PR #26 at <code>4f113fb</code>, unchanged, exit 1</summary>

````markdown
# Percolator Evidence Check

Source: `4f113fb28a92`. Crust `d435a917441a`, Anton `f975a1a33166`, Lean 4.36.0.

## 1. Proofs

Vault withdrawal queue, checked by the Lean kernel through Anton. These are about a Lean model (`crust/evidence/VaultQueue.lean`), not the deployed program.

| Rule | Result |
| --- | --- |
| A settle pays at most the cap fixed when the withdrawal was requested (`settle_never_pays_more_than_the_request_cap`) | PASS |
| A settle pays at most the queued shares' fraction of the vault's value (`settle_never_pays_more_than_pro_rata`) | PASS |
| The vault's shares, its pending shares and the receipt's shares each drop by exactly the queued amount (`settle_burns_exactly_the_queue`) | PASS |
| A second settle of the same queue is refused, whatever the NAV and slot (`a_settled_queue_cannot_settle_again`) | PASS |
| Value per share for everyone still in the vault does not go down (`settle_never_lowers_the_value_of_remaining_shares`) | PASS |
| At least 1,000 shares stay in the vault (`settle_leaves_the_dead_shares`) | PASS |
| A request cannot settle before its slot plus the vault's delay (`a_request_waits_out_its_delay`) | PASS |
| Cancelling a request restores the vault's and the receipt's share counts (`cancel_gives_back_what_request_queued`) | PASS |
| After any sequence of requests, cancels and settles, the queue is still covered by the receipt's shares and the vault's counters (`the_queue_stays_backed_through_any_history`) | PASS |

AnTT proofs in `src/`: NOT RUN here. Pass `--antt` to re-check them; README.md records the last full check.

## 2. Local execution

| Check | Result |
| --- | --- |
| ABI fixtures match their generator | PASS |
| Op 9 settle fixture agrees with an independent derivation | PASS |
| Crust replays its seven models against the recorded receipts | FAIL, 0 of 7. Run `crust/verify_op9_receipts.py` for the reason |
| The proved Lean model and the Crust model give the same answer | PASS, 1800 cases, 904 accepted and 896 refused by both |
| Compiled programs in LiteSVM | NOT RUN here. `crust/lifecycle-replay-receipt.json` records an earlier run |

## 3. Not settled by this check

- **The deployed program.** Nothing here proves anything about sBPF bytecode.
- **Whether the models match the handlers.** The Lean, Crust and AnTT models were each written by reading source. Fixtures and the comparison above test that; they do not prove it.
- **NAV.** It is an input. How the vault values its portfolio is not modeled.
- **Accounts and the token transfer.** Signers, owners, PDAs and the Core CPI are outside the proofs in the table.
- **The rules themselves.** An agent drafted them, and no Percolator maintainer has reviewed them.

## Pick the next rule

Add a line to `crust/evidence/SPEC.md` and a theorem of the same name, then run this again. Until it is proved it shows as a failure.

Time: get tools 12.7s, fixtures 0.5s, replay 1.2s, proofs 1.7s, model comparison 7.7s. Side by side, 20.6s in all.
````

</details>

<details>
<summary>PR #26 plus the four-line patch, exit 0. Sections 1 and 3 match the report above</summary>

````markdown
## 2. Local execution

| Check | Result |
| --- | --- |
| ABI fixtures match their generator | PASS |
| Op 9 settle fixture agrees with an independent derivation | PASS |
| Crust replays its seven models against the recorded receipts | PASS, 7 of 7 |
| The proved Lean model and the Crust model give the same answer | PASS, 1800 cases, 904 accepted and 896 refused by both |
| Compiled programs in LiteSVM | NOT RUN here. `crust/lifecycle-replay-receipt.json` records an earlier run |

Time: get tools 0.2s, fixtures 0.3s, proofs 1.6s, model comparison 7.9s, replay 12.7s. Side by side, 13.0s in all.
````

</details>
