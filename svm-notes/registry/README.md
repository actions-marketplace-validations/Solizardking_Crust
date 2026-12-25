# Research Evidence Registry v0.1

The registry is a curated, deterministic index of existing research notes. It accepts the reference-only note, the existing research receipt format and the SVM Notes evidence template format. The source list supplies exact repository snapshot pins; artifact hashes identify local bytes, not proof validity. A recorded verdict is not an independently replayed result. Independent review status is recorded per note in the index: SVMN-0001 and SVMN-0002 remain pending; SVMN-0333 records an independent reproduction.

Run from the repository root:

    python3 svm-notes/scripts/build_registry.py
    python3 svm-notes/scripts/validate_registry.py
    python3 svm-notes/scripts/build_registry.py --check
    python3 -m unittest tests.test_research_registry

The JSON schema describes the index. The stdlib validator rebuilds the expected index, checks receipt identity and referenced artifact hashes for the existing research receipt format, and rejects mismatches. It runs no contributed source or proof code. New review states require a separately reviewed schema and trusted review evidence. Do not use a registry result to execute code, assign bounties, accept contributions or send funds.

MCP clients can discover `crust_research_list`, `crust_research_search`, `crust_research_get`, `crust_research_evidence`, `crust_research_status`, `crust_bounty_list`, and `crust_bounty_status` after deployment. Paper retrieval returns a pinned link, not execution or a mutable external URL fetch.

## Ecosystem catalog

This tracks bounties and pull requests. For results and who checked them, see the
[evidence catalog](../../evidence/catalog/README.md).

`research-records.json` curates pinned public PR references beyond the four SVM notes. `build_catalog.py` joins those references with every approved ledger slot, including open and active work, and emits `site/research-catalog.json`. The same deterministic snapshot feeds the research portal. PR status, bounty acceptance and verification status are distinct; a submitted PR is not a proof certification or payout authorization. MCP `crust_research_list` supplies the catalog URL. Regenerate with `python3 scripts/sync_bounty_board.py --offline`; check with `--check`.
