# Percolator Evidence Check · macOS arm64

**Reproduced twice.** All 9 rules passed, all 7 receipts matched and both models agreed on 1,800 cases (904 accepted, 896 refused). The first run took **24.639 s** including tool fetches. A clean rerun with cached tools took **6.560 s**.

**One result needs a label.** I changed only the English in R-6 from 1,000 to 1,001. The report printed “At least 1,001 shares stay in the vault” with **PASS**. The same model settled down to exactly **1,000**. I would label the column “Named theorem checked” and put the numeric floor next to the result, read from `deadShares`.

[Assignment #259](https://github.com/Solizardking/Crust/issues/259#issuecomment-8013112740) · [Source at fceb99c](https://github.com/Solizardking/percolator-crust/tree/fceb99c1284a0ecb1b16f02372f13e649ba22f12) · [Original output](#original-output)

## Four independent edits

Each row started from the same pin in a separate clean clone with a copy of the verified `.evidence/` cache. I made exactly one edit per clone and ran `python3 crust/evidence_check.py --out report.md` from its root.

| Edit | Exit | What the reviewer sees | Wall time |
| --- | ---: | --- | ---: |
| A · Require one extra slot | 1 | **Caught by model comparison.** All nine proofs still pass. | 7.020 s |
| B · Increase fixture payout by one | 1 | **Caught by derivation and replay.** Replay stops on the first receipt. | 3.982 s |
| C · Rename R-8 in the spec only | 1 | **Caught by rule lookup.** R-8 says `no theorem has this name`. | 7.147 s |
| D · Raise the floor in the prose only | 0 | **Missed.** The R-6 row repeats the edited number with PASS. | 6.663 s |

### One small example explains A and D

Queue one share out of 1,001. The queue unlocks at slot 7. All other checks allow settlement. Each successful result below is shown as **(shares left, payout)**.

| Model | Slot 6 | Slot 7 | Slot 8 |
| --- | --- | --- | --- |
| Original Crust and Lean | refused | **(1000, 1)** | (1000, 1) |
| A · Lean with the extra wait | refused | **refused** | (1000, 1) |
| D · Lean with edited English | refused | **(1000, 1)** | (1000, 1) |

R-7 only rules out early settlement. An extra wait still satisfies it. The differential test catches that change. In D the checker looks up the same Lean theorem and prints the text from the edited spec. The model still defines the floor as 1,000.

<details>
<summary>Run the three-slot example and the R-8 cancellation check</summary>

From the root of each copy, with Lean 4.36.0 on PATH, run the following in Bash. This keeps the tracked model intact.

```bash
trial=$(mktemp -d)
cp crust/evidence/VaultQueue.lean "$trial/Boundary.lean"
cat >> "$trial/Boundary.lean" <<'LEAN'

open VaultQueue
def demo : State := ⟨1001, 1, 1, 1, 7, 1, 0⟩
#eval [6, 7, 8].map fun t => (settle demo 1001 t 0).map fun (s, p) => (s.total, p)
#eval (request ⟨1001, 0, 1, 0, 21, 99, 0⟩ 1 1001 5 2).bind cancel
LEAN
lean "$trial/Boundary.lean"
```

I also ran the pinned checker's `crust_model` on the same three settle inputs. It returned `None` at slot 6 and `[1000, 0, 0, 0, 0, 0, 1]` at both 7 and 8.

</details>

<details>
<summary>Exact edits, first divergence and fixture diagnostics</summary>

- **A** · In `crust/evidence/VaultQueue.lean`, append `∧ s.unlock ≠ slot` to the end of the `settle` guard before `then`. The original `s.unlock ≤ slot` stays in place. The first reported divergence was at slot 457, exactly equal to unlock. Here is the raw comparison row.

```text
| The proved Lean model and the Crust model give the same answer | FAIL, settle (42692575, 14950889, 14950889, 14950889, 457, 18446744073709551615, 112) (2041477996276930430, 457, 161): Crust [27741686, 0, 0, 0, 0, 0, 714923166810125651], Lean None |
```

- **B** · In `tools/fixtures/op9/settle-positive.json`, change `expected.payout` from 1800 to 1801. The live share is `2500 × 40000 / 50000 = 2000`, capped at 1800. The report says 0 of 7 matched. Running the two commands below separately gave exit 1 each. The first explained `fixture says 1801, derivation says 1800`. The second stopped at `replay_op9.py` with `ValueError: payout mismatch`. Six receipts were never reached. Showing “stopped at Op 9” would save a diagnostic step.

```bash
python3 tools/check_op9_fixture.py --check
python3 crust/verify_op9_receipts.py --crust-home .evidence/crust-d435a917441a --out-dir replay-check
```

- **C** · In `crust/evidence/SPEC.md`, append `_TEST` to `cancel_gives_back_what_request_queued` only. The other eight rules passed, and both models still agreed on all 1,800 cases.
- **D** · In the same file on a clean copy, replace `at least 1,000 shares` with `at least 1,001 shares`. Keep the theorem name. The exact output was as follows.

```text
| At least 1,001 shares stay in the vault (`settle_leaves_the_dead_shares`) | PASS |
```

</details>

## Reading the nine rules

I compared [the spec](https://github.com/Solizardking/percolator-crust/blob/fceb99c1284a0ecb1b16f02372f13e649ba22f12/crust/evidence/SPEC.md) with [the Lean statements](https://github.com/Solizardking/percolator-crust/blob/fceb99c1284a0ecb1b16f02372f13e649ba22f12/crust/evidence/VaultQueue.lean). I found no contradiction in the original nine under their hypotheses. I would make the timing and starting state explicit.

| Rule | Reading or suggested wording |
| --- | --- |
| R-1 | A successful settle pays at most the receipt's stored exit cap. The request sets that cap. |
| R-2 | The pro-rata bound uses NAV at settlement and the pre-burn share count. Integer rounding is consistent with the bound. |
| R-3 | All three decreases equal the receipt's pre-settle pending amount. |
| R-4 | An immediate second settle on the returned state fails for any NAV, slot and lockup. A later new request is a separate queue. |
| **R-5** | “At the supplied NAV, deducting only this payout leaves value per remaining share at least as high as immediately before settlement.” The theorem checks `nav × totalAfter ≤ (nav − pay) × totalBefore`. R-6 keeps the denominator positive. Future valuation changes are outside this comparison. |
| R-6 | The original 1,000 is inclusive. The example above reaches it exactly. |
| R-7 | The delay sets an earliest possible slot. Add a positive example for equality with every other guard satisfied, including deposit lockup. |
| **R-8** | “Immediately cancelling a successful request restores total shares, total pending and receipt shares, and clears receipt pending.” The example above starts with synthetic unlock/cap values 21 and 99. Both come back as zero, so state-wide equality would be too strong. |
| R-9 | Start with “From a backed state”. The induction assumes `Backed s` and preserves it across each operation, including refusals. |

**One rule to add.** For a successful settle, require the payout to equal the smaller of the stored cap and the rounded-down live share. R-1 and R-2 each give an upper bound. A zero payout would meet both bounds even in the example above where the expected payout is one.

## Reproduction and time

Native Apple M1 Pro, macOS 27.3 (26C62), arm64. Python 3.14.9 in a fresh venv without pip, Git 2.54.0 (Apple Git-157), Lean 4.36.0 (`611c117bfaf7`, arm64 Darwin). I previously replayed Crust for [#243](https://github.com/Solizardking/Crust/issues/243#issuecomment-8012497128). This run used a fresh percolator-crust checkout. I used OpenAI Codex for command execution, test design, reading the outputs and drafting this report.

On 23 December 2026 UTC, **6 min 35 s** elapsed from opening the instructions to the first generated report. The complete write-up with verified examples was ready at 23:41:07 UTC, **11 min 39 s** from opening, before PR publication.

| UTC interval | Activity | Elapsed |
| --- | --- | ---: |
| 23:29:28–23:30:13 | Read brief and request slot | 45 s |
| 23:30:13–23:33:54 | Await activation | 3 min 41 s |
| 23:33:54–23:35:38.564 | Notice activation, clone and prepare tools | 1 min 44.6 s |
| 23:35:38.564–23:36:03.204 | First command, external monotonic clock | 24.639 s |
| 23:36:03–23:39:49 | Controls, rerun, diagnostics, review and fork setup | ~3 min 46 s |
| 23:39:49–23:41:07 | Draft and verify this write-up | ~1 min 18 s |

The system Python was 3.9.6 and Lean was absent from PATH. I used a separate Python 3.14 environment and the official Lean Darwin aarch64 release (34.21 s download within setup, archive SHA-256 verified). I put both bin directories first on PATH. The two repositories were the main point to clarify. I ran this in **percolator-crust** and submitted the Markdown in **Crust**. The latter checkout warned about `site/CRUST.md` and `site/crust.md` on a case-insensitive volume. Both point to the same blob. The check itself needed no retries.

```bash
git clone --depth=1 --revision=fceb99c1284a0ecb1b16f02372f13e649ba22f12 https://github.com/Solizardking/percolator-crust.git source
cd source
git rev-parse HEAD
git status --porcelain
python3 crust/evidence_check.py --out report.md
printf 'exit %s\n' "$?"
```

The first run fetched Crust `d435a917441abc7323a6ace64787cc5f73b56006` and Anton `f975a1a3316682ebb0b4ca323fcbc5a78383d8e7`. Both clean runs started with empty Git status and ended with only `?? report.md`. Their reports match byte for byte up to the final timing line.

Local synthetic inputs only. I skipped optional AnTT, LiteSVM, deployed code, account handling, token transfers and NAV calculation. No wallet, keys, RPC or transactions were used.

## Original output

<details>
<summary>Full first report.md · exit 0 · 2,929 bytes</summary>

SHA-256 `0a8ef0594effb761d51f6a1d27ca088184c29e870508293576057b574bf3a211`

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
| ABI fixtures match their generator | PASS |
| Op 9 settle fixture agrees with an independent derivation | PASS |
| Crust replays its seven models against the recorded receipts | PASS, 7 of 7 |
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

Time: get tools 17.7s, fixtures 0.1s, proofs 2.7s, model comparison 5.6s, replay 6.7s. Side by side, 24.5s in all.
````

</details>
