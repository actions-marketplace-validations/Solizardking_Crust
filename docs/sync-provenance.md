# Imported research snapshots: provenance

This repository carries imported snapshots of three research repositories. [`research-snapshot-pins.json`](../research-snapshot-pins.json) also pins [Solizardking/clawd-clean-room](https://github.com/Solizardking/clawd-clean-room) at `79debaaaef8d2e4feb952385dcc9650aa77c294b` (merge of #1, tree `cee88676c765b79a7c9dacb893792bbdfd6802cf`). That repository is not imported as a subtree; the pin records the Clean Room revision named by [`research/clean-room/README.md`](../research/clean-room/README.md). Each was added with
full history the way [#301](https://github.com/Solizardking/Crust/pull/301) imported
`crust-svm/`: a `git subtree`-style merge commit (without squash) whose second parent is the
upstream commit, with the `git-subtree-dir`, `git-subtree-mainline` and `git-subtree-split` trailers.
The original imported trees were byte-identical to the pinned upstream commits. The current `crypto-notes/` checkout is a curated subset; retained files and subtrees are unchanged. Crust-SVM and Percolator remain exact snapshots.

| Folder | Source repository | Branch | Pinned commit | Upstream tree | License |
| --- | --- | --- | --- | --- | --- |
| `crust-svm/` | [Solizardking/crust-svm](https://github.com/Solizardking/crust-svm) | `main` | `227bdf925efd327585ab422a1485e68c552bdb52` | `bbe89bc3577974ab47f483ea88f4c663bf420e2c` | Apache-2.0 (`crust-svm/LICENSE`) |
| `crypto-notes/` | [Solizardking/crypto-notes](https://github.com/Solizardking/crypto-notes) | `main` | `0a48c5bb0e06e9c346c5635406d912532f75fbc8` | `739aa1662a9209304fb601d53178476b79103959` | MIT or CC0-1.0 (`crypto-notes/LICENSE-MIT`, `crypto-notes/LICENSE-CC0`) |
| `percolator-crust/` | [Solizardking/percolator-crust](https://github.com/Solizardking/percolator-crust) | `crust` | `f77efb26c50f09b6c74dbe256d1351c25029c7a7` | `dd2ec64ccf889ed162d174ef1bd73ad316705525` | Apache-2.0 (`percolator-crust/LICENSE`) |

- `crust-svm/` remains pinned to `227bdf9`, the commit #301 imported; this cleanup does not update it.
- `crypto-notes` `0a48c5b` is the merge of #10, "Candidate research note: SIMD 0772 post-quantum
  finality evidence (draft)". The draft is in
  [`crypto-notes/research/simd-0772-pq-finality-evidence/`](../crypto-notes/research/simd-0772-pq-finality-evidence/README.md).
- `percolator-crust` `661d3f2` is the merge of #29, "Round 3 (proposed, not funded): R3-01 joint
  invariant reference model and R3-02/03/04 briefs", on the `crust` branch. The snapshot is pinned
  one commit later, at `f77efb2`, the merge of #30, "Update the Percolator research page links and
  reproducible demo", which changes only `site/build.py` and `site/index.html`. See
  [`percolator-crust/research/round-3/`](../percolator-crust/research/round-3/r3-01/README.md) and
  [`percolator-crust/docs/round-3/`](../percolator-crust/docs/round-3/README.md).

To check that a folder matches its pinned commit:

```sh
git rev-parse HEAD:crypto-notes        # 540e651a29a21249f9e4e0ede3d3a2e955bf63bc
git rev-parse HEAD:percolator-crust    # dd2ec64ccf889ed162d174ef1bd73ad316705525
git rev-parse HEAD:crust-svm           # bbe89bc3577974ab47f483ea88f4c663bf420e2c
```

## Status and scope

- The source repositories stay the canonical homes for their own issues and pull requests.
- The imported material is research: drafts, models, fixtures and receipts. It is not an audit,
  and nothing here claims mainnet readiness or production security. The Crust launchpad stays
  experimental and unaudited.
- Round 3 slot status lives in the Crust bounty board ([BOUNTIES.md](../BOUNTIES.md), issue
  [#321](https://github.com/Solizardking/Crust/issues/321)). The Round 3 documents inside
  `percolator-crust/docs/round-3/` were written as a proposal before the slots opened, and say so.
- Nested `.github/` folders in the two full snapshots are kept unchanged for fidelity; crypto-notes' nested workflows are available upstream, not in the subset. GitHub
  only runs workflows from the top-level `.github/workflows/`, so they do not run here. Some of
  them use unpinned action tags (`actions/checkout@v4`, `actions/setup-python@v5`).
- The Crust Research Lab (`crust lab`) leaves the three imported folders out, as it already did
  for `crust-svm/`. Check them with their own scripts, for example
  `crypto-notes/research/simd-0772-pq-finality-evidence/check.sh`.
- Licensing follows #301: `REUSE.toml` annotations give each imported folder its upstream license,
  and the root `NOTICE` points to the license files inside each folder.

## Curated crypto-notes checkout

The full corpus remains available at [the pinned upstream revision](https://github.com/Solizardking/crypto-notes/tree/0a48c5bb0e06e9c346c5635406d912532f75fbc8) and in the original import ([#325](https://github.com/Solizardking/Crust/pull/325)). The working tree now retains 381 files (1,751,270 blob bytes): all SVM notes, Solana PQ readiness notes, research (including SIMD 0772), the original README and licenses, and supporting scripts, templates and tools. The numbered general cryptography corpus and nested workflows are referenced rather than checked out here. This is not a history rewrite: a full-history clone can still fetch the original objects. Use a shallow checkout when only the current tree is needed.

[research-snapshot-pins.json](../research-snapshot-pins.json) records the exact retained source tree/blob IDs. The read-only checkout CI checks them and the selected root tree against the manifest. To independently compare source objects, consult the pinned upstream Git tree, not a moving branch. The upstream source commit and tree were independently compared using GitHub Git data during preparation.
