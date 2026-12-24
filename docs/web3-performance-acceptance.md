# Web3.js performance and hardening acceptance

The experimental compatibility lane is optional. Keep the stable SDK dependency-free and do not change wallet or signing behavior.

## Measurements

| Metric | Method | Acceptance |
| --- | --- | --- |
| Client size | Compare identical, minimal consumer imports under pinned minification settings; report raw, minified and gzip bytes | Smaller on the same workload; no removed behavior |
| Encoding time | Fixed synthetic counter payloads; warm up, repeat on the same host and report median and p95 | Identical output bytes; publish both wins and losses |
| Allocations | Record runtime/heap measurements under a pinned JS engine | No unsupported memory claims |
| Safety | Review schema/type validation, dependency integrity, default-deny unsupported features, and scope labels | Remain fail-closed; no production credentials or live operations |
| On-chain CU | Separate local program workload, same ELF and VM conditions | SDK changes alone are not an on-chain CU reduction |

Avoid bundling the entire experimental SDK when a reviewed small import suffices. Compression here is for distribution assets and evidence reports, not changing protocol encodings or claiming arbitrary transaction-size reductions. Do not loosen validation, strip evidence, or substitute narrower features to win a size comparison.

## First milestone

Use a harmless synthetic numeric serialization fixture with a fixed corpus, checked integer bounds, deterministic expected bytes and no network. Compare outputs before measuring timing. The existing Crust SDK and experimental dependency have not been benchmarked here. No claim of web3.js v4 compatibility until exact package metadata, lockfile and tests are independently validated.

Later, a reviewed local same-ELF benchmark can evaluate compiler changes separately from client optimizations; production changes require independent release review.
