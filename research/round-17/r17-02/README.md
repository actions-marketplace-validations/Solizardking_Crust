# R17-02 — checksum and version provenance table

Slot `R17-02` (issue #713), activated for `@singohitam22` on 2026-12-26.
One slot, 0.25 SOL commitment (unpaid, not escrowed), deadline
2027-01-06.

Citation-only provenance record for the pinned published documents of
`aeyakovenko/percolator-lean` at the Round 17 pin
`54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd` and at the later published
HEAD `8504f03c9fceba94c1f2bf6dcb0d2b74b3236329`, plus
`aeyakovenko/percolator-cli` at
`9aa6ff63b80e403426ba4390a1e23ddefb0c7159`. No upstream document is
redistributed here; each is cited by repository, pinned revision,
document path, byte size and document SHA-256. Published documents
only: no live deployment comparison, no cluster or RPC queried, no
transactions, keys, wallets, signing or funds, and no issues, PRs or
comments on the upstream repositories. Independent documentation
work, not an audit and not an official affiliation with Percolator or
its authors.

Revision note: the first submission (`e4f25c7f`) bundled full copies
of the pinned upstream documents. Per maintainer review on PR #776,
those copies are removed and replaced by this citation-only record;
the report is kept to documentary provenance.

## Deliverable

- [`citations.csv`](citations.csv) — 15 cited documents:
  `repository, revision, revision_label, document_path, bytes,
  document_sha256, upstream_license`. Labels: `round-17-pin`
  (`54c7ebe…`), `later-published-head` (`8504f03c…`), `cli-pin`
  (`9aa6ff63…`). Upstream attribution: percolator-lean and
  percolator-cli are Apache License 2.0 (their `LICENSE` files at the
  pinned revisions); nothing of theirs is redistributed in this
  submission beyond the short quoted pin wording below and the
  transcribed pin/hash values in `provenance.csv`.
- [`provenance.csv`](provenance.csv) — 82 rows, one row per pin or
  manifest entry (`repository, revision, revision_label, file, line,
  kind, name, value`), each row labeled by revision and citing a
  document in `citations.csv`.
- [`check.py`](check.py) — offline checker (Python standard library
  only) verifying the local citation record and receipt
  reproducibility:

```sh
python3 check.py             # verify + print receipt
python3 check.py --self-test # negative control
```

Observed output (Python 3.12.3), run twice with identical receipt:

```text
check passed: 15 citations, 82 provenance rows, all internally consistent
receipt sha256: c4512e5875c840a6a10dce8d1143c9529a25b8070ef520db7a02619b96e5cfd2
self-test passed: corrupting one cited document hash makes verification fail, as required
```

The negative control replaces one cited document hash with a wrong
but well-formed 64-hex digest (`"0" * 64`) in memory and confirms
verification then fails against the receipt pinned in `check.py`, so
a plausible wrong digest is caught, not only a malformed one.

## What the table records

Per percolator-lean revision, from the cited documents:

- `lean-toolchain` (the toolchain pin), `lakefile.toml` (package
  name, version, `defaultTargets`, and the `lean-svm` requirement's
  git URL and `rev`), `lake-manifest.json` (manifest version,
  `packagesDir`, `lakeDir`, `fixedToolchain`, package name, and the
  single package's `url`, `type`, `rev`, `inputRev`, `manifestFile`,
  `configFile`, `inherited`), and the `lean-svm` pin as stated in
  `README.md`.
- The published size/hash manifest entries: at `54c7ebe…` the 9
  entries of `Percolator/Verify/TypedCertifiedIndex.lean`; at
  `8504f03c…` the 9 entries of `programs.json`.
- An explicit absence row where a manifest does not exist at that
  revision: `programs.json` is not present at `54c7ebe…`, and
  `Percolator/Verify/TypedCertifiedIndex.lean` is not present at
  `8504f03c…` (confirmed by a 404 from the contents API at the
  pinned revision and by the recursive tree listing).

For percolator-cli at `9aa6ff63…`: the README's document-pin
reference ("The programs are percolator-lean `54c7ebe`", line 12) and
the 5 published `sha256 of the file` values in its Addresses table
(lines 67–73). Program addresses from that table are not reproduced.

## Documentary observations

- `lean-toolchain` is the same document at both revisions
  (identical byte size and document SHA-256 in `citations.csv`):
  `leanprover/lean4:v4.36.0`.
- The `lean-svm` pin differs between revisions
  (`e7a6bbd86d6be449ee9e404d8f8128a804ef06ad` at `54c7ebe…`,
  `f2dc7945dbd2af8a30c18a4a1fa6e33911d49995` at `8504f03c…`), and at
  each revision the `lakefile.toml` rev, the `lake-manifest.json`
  rev/inputRev and the README "pinned at" wording agree with each
  other.
- The published size/hash manifest is recorded in different
  documents at the two revisions (Lean source index at `54c7ebe…`,
  `programs.json` at `8504f03c…`), as the absence rows record.
- The percolator-cli README at its pin names percolator-lean
  `54c7ebe`, the earlier of the two revisions tabled here.
- `AUDIT.md` and `OPS.md` at both revisions were read and searched;
  they state no additional pin, size or hash values beyond prose
  references to the manifests above.

## Sources and fetch commands

Documents were fetched as documents at the exact revisions with the
GitHub contents API (raw), e.g.:

```sh
gh api -H 'Accept: application/vnd.github.raw' \
  'repos/aeyakovenko/percolator-lean/contents/lean-toolchain?ref=54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd'
gh api -H 'Accept: application/vnd.github.raw' \
  'repos/aeyakovenko/percolator-lean/contents/programs.json?ref=8504f03c9fceba94c1f2bf6dcb0d2b74b3236329'
gh api -H 'Accept: application/vnd.github.raw' \
  'repos/aeyakovenko/percolator-cli/contents/README.md?ref=9aa6ff63b80e403426ba4390a1e23ddefb0c7159'
```

The same pattern fetched the remaining cited documents; recursive
tree listings at both percolator-lean revisions confirmed which
files exist at each revision. Anyone can refetch a cited document at
its pinned revision and compare its SHA-256 with `citations.csv`.

Artifact hashes for this deliverable itself:

```text
ad4615df25226556cb7cf10b67667b48b35f709d7c0f3af56f3a67155a5d019a  check.py
230e66d081c8dd7b5fb25ed5581287be0de6ef4ccd33c596209080b4dfc0e5ed  citations.csv
bd6561bb486dfc4ec0046167a89de853d86f103ba799a29b5bbea049610dd7ad  provenance.csv
```

Toolchain used here: Python 3.12.3 (standard library only), git
2.43.0, `gh` CLI for the pinned-document fetches. The Lean toolchain
named in the table is a recorded pin, not a tool run for this slot.

## Status report

| Check | Status |
|---|---|
| Build | not run |
| Runtime replay (LiteSVM/Agave) | not run |
| Scoped proof | not run |
| Lean exact-ELF proof | not run |
| Deployment | not run |

A hash in this record is a citation of a published document, not a
proof, and no Lean model theorem is claimed here.

## Limits

- Only the cited documents were read, strictly as documents at the
  pinned revisions. Other files in those repositories were not read,
  so pins stated only there would not appear.
- Published sizes/hashes are transcribed, not reproduced: no program
  was compiled and no artifact was hashed.
- The checker verifies the local citation record's internal
  consistency and receipt reproducibility only; it does not fetch or
  re-hash upstream documents.
- Nothing here establishes which bytes, if any, are deployed, and no
  deployment inference is drawn from any document revision.
- Line numbers refer to the documents as fetched at the pinned
  revisions.

## Disclosures

AI assistance: Muse (Singo, a Meta AI agent) assisted with drafting,
the checker and verification; the contributor checked every cited
pin, command and hash against the pinned documents before
submission. Every commit carries a DCO `Signed-off-by` line. No
payout address or payout details are posted here; claims go only
through https://crust.trade/claim. Star/fork of `Solizardking/Crust`
confirmed: fork `singohitam22/Crust`.
