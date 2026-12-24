# SVMN-0333 · How much of a balance can rounding leave unallocated?

Status: author checks passed, independent review pending. [SVMN-B02](https://github.com/Solizardking/Crust/issues/333).

## Claim and scope

Split five fictional units with weights 3,333, 3,333 and 3,334 basis points.
Each recipient gets one whole unit. The fractional parts sum to exactly
two units: (6,665 + 6,665 + 6,670) / 10,000. Keep these two units separate.
Assigning them to the last recipient would preserve the total but violate
that recipient's floor rule.

## Model and assumptions

Let D = 10,000. A balance B is a nonnegative integer. There are n ≥ 1
ordered recipients with nonnegative integer weights summing to D.
Use exact, unbounded integers. For each weight w compute
q = floor(Bw/D) and r = Bw − Dq. The numerator r measures fractions
of one unit in ten-thousandths. No remainder is redistributed.

For a prefix of k recipients write W, Q and R for the sums of weights,
shares and remainder numerators. The invariant is

    BW = DQ + R,    0 ≤ R ≤ (D − 1)k,    k, W, Q ≥ 0.

It holds for the empty prefix. Each append adds Bw on the left and
Dq + r on the right, with 0 ≤ r < D. Thus by induction the invariant
holds for every finite prefix. At W = D and k = n, R = D(B − Q).
Consequently R is divisible by D and U = R / D satisfies

    Q + U = B,    0 ≤ U ≤ B,    U < n.

The strict bound is sharp: with 10,000 recipients of weight one and
B = 9,999, all shares are zero and U = n − 1.

## Reproduction

The source commit is 9077ce4f10342d807e972b3d482a2a8fafecb8a0.
From the PR checkout, enter this directory. With CPython 3.9.6 and the
z3-solver 4.13.4.0 wheel already in a local wheelhouse, run:

~~~sh
set -eu
tmp=$(mktemp -d)
python3 -m venv "$tmp/env"
py="$tmp/env/bin/python"
"$py" -m pip --disable-pip-version-check install --no-index --only-binary=:all: --find-links="$WHEELHOUSE" z3-solver==4.13.4.0
"$py" -I proof.py > "$tmp/proof.json"
cmp proof-results.json "$tmp/proof.json"
"$py" -I fixtures.py > "$tmp/fixtures.json"
cmp fixture-results.json "$tmp/fixtures.json"
~~~

The fixtures also run with just the standard library. See [EVIDENCE.json](EVIDENCE.json)
for the source and result digests. No random seed is used.

## Results

* **Model.** [proof.py](proof.py) asks Z3 for a counterexample to each of
  the empty prefix, per-recipient division, append and completion obligations.
  All four returned unsat. The induction argument above connects the checks.
  A timeout, unknown or satisfiable result exits with failure.
* **Fixtures.** [fixtures.py](fixtures.py) computes integer divmod and
  U = B − Q. A separate Fraction calculation checks each exact entitlement,
  floor and fraction. Six named and 50,733 generated cases passed, counting
  executions including overlaps. The sweep covers every two-way split for
  B = 0 through 4, every three-way split in tenths for B = 0 through 10,
  a balance above 2^256 and the sharp-bound case.
* **Controls.** Eleven invalid inputs were rejected. Two deliberately
  wrong outputs preserve both aggregate identities. The oracle catches
  a shift between shares and a swap of fractional remainders.
* **Limits.** No failed checks or timeouts observed in the recorded run.
  We trust Python, Z3 and the encoding. The proof covers the arithmetic
  model. Correspondence to the Python implementation is unproved.
  No compiled-program, fixed-width overflow, VM, deployment or live
  transaction claims are made.

## Independent review

Pending. A reviewer can rerun both commands and inspect the invariant
against the stated assumptions. The arithmetic oracle is part of this
submission and does not constitute external review.

OpenAI Codex generated the model, checker, fixtures, oracle, tests and
documentation, and ran the author checks. All data are synthetic.
