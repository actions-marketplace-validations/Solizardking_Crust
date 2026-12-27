# IMP-05 • Static paper-only evidence view and independent replay

For [issue #768](https://github.com/Solizardking/Crust/issues/768), activated
for franklin52448-max on 2026-12-26. Based on upstream `main`
`f9087a724fdcc89e3e0cd7ee014b336be28b769a`. Independent fictional fixtures
only. No affiliation or partnership with Imperial. No live quotes, orders,
wallets, signing, or personalized recommendations. Linux x86_64,
Python 3.12.3, Git 2.43.0.

## What this adds

`python/check_evidence.py` — a stdlib-only independent checker that imports
nothing from this pack, so it audits the committed static evidence view
(`showcase/index.html` + `showcase/evidence.json`) without trusting the
replay code that produced it. It verifies:

- evidence schema tag, `affiliation: none`, `live_trading: false`, and the
  no-affiliation / no-orders / paper-only statements in the static view;
- all five lane results are `pass`;
- all 12 `source_pins` hashes match the files on disk;
- compiler receipt hashes (IR, compiled Python, wide-fee ELF bytes + hash)
  match `receipts/`;
- market schema completeness per record (present vs null vs absent counted
  independently from `fixtures/markets.json`: MKT-AAA 8/0, MKT-BBB 2/6,
  MKT-CCC 6/2), zero mismatches, and every record hash prefix shown in the
  static view;
- cost records match `fixtures/costs.json` order, zero mismatches, hash
  prefixes shown;
- every `SHA256SUMS` manifest entry matches exact bytes, and all 41 required
  entries must be present (an emptied manifest fails);
- `normalized_sha256` and `display_sha256` are recomputed independently
  from the fixtures and compared in full, not only by showcase prefix;
- missing showcase, fixture, receipt or manifest files are FAIL lines
  with exit 1, never tracebacks.

It prints a deterministic digest with measured `latency_ns` excluded, so
repeat runs are byte-identical. `--root <pack-dir>` audits a copy, which is
how the tamper test below was run.

## Reproduction from the repository root

| Command | Local outcome |
| --- | --- |
| `python3 research/imperial-crust/python/check_sums.py` | Pass, 41 entries OK |
| `python3 research/imperial-crust/python/replay.py --check` | Pass, `replay check ok` |
| `python3 research/imperial-crust/python/replay.py` | Pass, five lanes, `mcp_evidence_status ok` |
| `python3 research/imperial-crust/tests/test_imp.py -v` | Pass, 11 tests |
| `python3 research/imperial-crust/python/check_evidence.py` | Pass (output below) |
| Checker run twice, outputs diffed | Pass, identical |
| Tamper test: copy pack, change one fixture price, `check_evidence.py --root <copy>` | Pass, exit 1 with source-pin and manifest FAIL lines |
| Live Imperial API, orders, wallets, trading, deployment | Not run (paper-only by design) |

Note: `replay.py` rewrites measured local latency into the showcase, so
evidence/HTML hashes change after a replay; `--check` and the checker's
stable digest ignore latency. Check `SHA256SUMS` before regenerating.

## Exact results

```text
evidence check ok
costs 5
evidence_sha256 9db9e311eabbff9e8645319435ac5d3139f12f98a89d13dbbb112a2b9192a8ce
manifest_entries 41
markets 3
source_pins 12
stable_digest 3db650cfded8617b638a84bb8a780ebcec9bbd286bf82d2cf437659dd560a87f
```

SHA-256 pins: `showcase/evidence.json`
`9db9e311eabbff9e8645319435ac5d3139f12f98a89d13dbbb112a2b9192a8ce`,
`showcase/index.html`
`2a8f9087406058580cc5d0e3a33671543c52567d25e29fd85c8074a5f8c9da86`,
`receipts/wide_fee.so` (1544 bytes, recompiled locally, hash reproduced)
`4086b66a5e3f7d7335d4ecb3ed6e3b15f8f4deda54304d55c05c9de05bd77b56`.

## Limitations

- The checker recomputes normalized/display values from committed fixtures
  with its own integer arithmetic; it does not authenticate the bundle.
- Current `main` compiler output differs from the pack's pinned receipts, so
  this update also regenerates `receipts/costs.compiled.py`,
  `receipts/normalize.compiled.py`, `showcase/evidence.json` and
  `showcase/index.html` via `replay.py`; disclosed here and in the PR.
- Latency figures are local fixture processing time, not exchange latency.
- Official Imperial OpenAPI field scales were not fetched from the live API;
  historical adapter integer encodings remain unverified.
- Results were produced in a sparse checkout of current upstream `main`.

## Disclosure

Muse AI assistance was used to write the checker, run the commands above,
and draft this report. Results are agent-run; no independent human
verification is claimed. No third-party material was added.

Signed-off-by: franklin52448-max <franklin52448@gmail.com>
