# AI assistance disclosure

This pack was produced with AI assistance, and the disclosure is deliberately specific about
what that means for the evidence in it.

- **Written with AI assistance.** The specification, the Crust model, the native program, the
  independent reference, the fixtures and the check scripts were drafted with an AI coding
  assistant working in a sandbox with network access to GitHub and PyPI, under a human-directed
  plan.
- **What is machine-checked.** The claims in `README.md` are not prose assertions: they are the
  output of two commands that anyone can rerun.
  `run_reservations.py --check` recomputes every fixture through the repository's own Crust
  interpreter and through `reference_reservations.py` and fails on any disagreement.
  `check_program_reservations.py --check` rebuilds the program twice and fails unless it is
  proved, unless the two builds are byte-identical, or unless each broken variant is refused
  with the rule it was built to break.
- **What the AI did not do.** No claim in this pack rests on the assistant's recollection. The
  numbers in `README.md` are copied from `results_reservations.json` and
  `proof_results_reservations.json`, which are produced by the commands above. The toolchain
  pins in `SOURCES.md` were read from the checkout, not remembered.
- **What remains author-reported.** That the fixtures are representative of anything, and that
  the refusal codes are a sensible design, are design choices, not measured facts. A reviewer
  who disagrees with a status code is disagreeing with the specification, and the right fix is
  to change `NOTES.md` and re-pin.
- **Commits.** Every commit in the pull request carries a `Signed-off-by` line (DCO). The
  GitHub account that signs them is the one the slot was activated for.
