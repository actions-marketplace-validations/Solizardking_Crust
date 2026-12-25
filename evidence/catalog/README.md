# Evidence catalog

Every result that Crust has recorded, what it doesn't show, and who checked it. Browse it at
[crust.trade/evidence](https://crust.trade/evidence). That page, the [research page](https://crust.trade/research.html),
the [Crust-C page](https://crust.trade/c) and the MCP tool `crust_evidence` all read this one catalog, so they can't
disagree.

| Level | What it means |
| --- | --- |
| Reproduced | Someone other than the author reran it and got the same result |
| Reviewed | Someone else reviewed it or reran part of it, but nobody has repeated the whole result |
| Author's run only (`recorded`) | The author pinned a receipt, and nobody else has recorded a rerun |
| Prototype | Designs, drafts and work waiting for review |

A level is worked out from the checks in the record. You can't write one in, and an author can't check their own work.
Many reruns were done by the Crust maintainer, who also pays the bounties. Each check names who did it, so you can decide
how much weight to give it. No level is a security audit.

## Add or change a result

1. Edit [`records.json`](records.json). Give the exact commit, a public link and an honest `limit`. For a rerun, add a check
   with outcome `same_result`. If any part of it wasn't repeated, use `partial`. For reading without rerunning, use `review`.
2. Never reuse or renumber an ID.
3. Publish it as a new version, then refresh the pages:

```sh
python3 scripts/evidence_catalog.py --release "Added the rerun of EV-0001" --pins
python3 scripts/sync_bounty_board.py --offline
```

The build fails if the records changed without a new version. `--pins` hashes each receipt in this repository at its pinned
commit, so it needs full Git history. Receipts and links in other repositories aren't checked by a script.

## Use it

The published file is [crust.trade/evidence-catalog.json](https://crust.trade/evidence-catalog.json), with the schema
`crust/evidence-catalog/v1`. Keep `version` and `records_sha256` when you cite it. Older versions are in this file's Git
history. A field may be added to v1, but removing one or changing its meaning needs v2.

This is an index. The [`solana-evidence/v1` format](../README.md) describes a single piece of evidence in full.
