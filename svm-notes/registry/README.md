# Research Evidence Registry v0.1

The registry is a curated, deterministic index of existing research notes. It accepts the reference-only note, the existing research receipt format and the SVM Notes evidence template format. The source list supplies exact repository snapshot pins; artifact hashes identify local bytes, not proof validity. A recorded verdict is not an independently replayed result. All independent reviews remain pending in this version.

Run from the repository root:

    python3 svm-notes/scripts/build_registry.py
    python3 svm-notes/scripts/validate_registry.py
    python3 svm-notes/scripts/build_registry.py --check
    python3 -m unittest tests.test_research_registry

The JSON schema describes the index. The stdlib validator rebuilds the expected index, checks receipt identity and referenced artifact hashes for the existing research receipt format, and rejects mismatches. It runs no contributed source or proof code. New review states require a separately reviewed schema and trusted review evidence. Do not use a registry result to execute code, assign bounties, accept contributions or send funds.

MCP clients can discover `crust_research_list`, `crust_research_search`, `crust_research_get`, `crust_research_evidence`, `crust_research_status`, `crust_bounty_list`, and `crust_bounty_status` after deployment. Paper retrieval returns a pinned link, not execution or a mutable external URL fetch.
