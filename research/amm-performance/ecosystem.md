# Crust AMM ecosystem research

Proposed independent compatibility research; not a partnership, integration, funded bounty, production deployment, or audit. Part of [continuous AMM performance research](README.md) and the [AMM Arena](https://github.com/Solizardking/Crust/pull/646).

## Research lanes

| Lane | Public reference | Initial deliverable |
|---|---|---|
| Pump | [Official public documentation](https://github.com/pump-fun/pump-public-docs) | Document synthetic bonding curve accounting terminology, compare ordinary quote and lifecycle evidence with the pinned public specification. |
| Jupiter | [Developer documentation](https://dev.jup.ag/) | Demonstrate fictional quote results and deterministic rounding in a small offline reference comparison. |
| Meteora | [Developer documentation](https://docs.meteora.ag/) | Compare benign synthetic liquidity-position accounting and fee calculation examples. |
| Raydium | [CPMM reference](https://github.com/raydium-io/raydium-cp-swap) | Preserve the existing Crust quote benchmark receipts and extend ordinary synthetic arithmetic conformance. |

Check each reference's version, licensing and scope before implementing. Do not claim compatibility with actual deployed programs based on these experiments. No transaction signing, wallet access, real funds, RPC, deployment, live testing, adversarial exploitation, or automatic outreach. Any external collaboration invitation or funded bounty is separately approved.

## Common acceptance criteria

- Pin exact public specification and source revisions, compiler revision and runtime versions, license and measurement methodology.
- Use inert synthetic fixtures and independent ordinary-arithmetic reference comparisons. Report correctness, missing features and limitations before performance.
- Include reproducible commands, artifact digests, sample count and raw results. Label model-level checks versus compiled-code evidence.
- Publish independent review before broad compatibility claims. Do not compare CU across different workloads or VMs.
- Provide a short, constructive summary to share with upstream maintainers if the owner approves.

## AMM Arena baseline provenance update

Primary upstream results at [35110d3](https://github.com/RattleSolana/rattlec/blob/35110d3c13d1686f3be198c75ee42656a5c41c5f/benchmarks/results.json) report Rattle 545 CU and 7,992 bytes. The later [f3051535](https://github.com/RattleSolana/rattlec/blob/f30515352763d2b5f4cd2679c99a8e0f5185b220/benchmarks/results.json) results file was independently retrieved on Dec 25: SHA-256 b83c54de6bb258360afa50dd85d424c99eb669ac5ddbe6895f75e28e36c21bb2, and reports Rattle 512 CU and 7,480 bytes. The other three published AMM rows agree. They are distinct repository snapshots, not contradictory numbers for one pinned snapshot. Neither result has been independently rebuilt here.

The native Crust candidate in #646 reports 401.84 CU and 5,424 bytes in a different VM; do not rank it until the frozen runtime comparison reproduces the reference workload.

## Public research showcase

A future educational Arena page can display pinned baseline rows, locally measured candidates, scope badges, simple fictional reserve/quote visualizations and receipt links. Only label a result independently reproduced after matching runtime and fixtures. All data must be safely synthetic or explicitly published evidence. No trading or execution controls.

Build faster. Prove more. Trust less.
