# Developer preview v0.1: release checklist

## Proposed release model

The language and tools are open source under Apache 2.0. The websites, hosted
Studio, brand and packaged releases are not. See [LICENSING.md](LICENSING.md). Prepare
an independently reviewed public Studio/onboarding surface. Public issues may
collect ideas and non-sensitive feedback; code contributions and distribution of
approved documentation, examples, or other software require owner-approved terms. The owner must approve the exact distribution grant,
contribution terms (including contributor rights and IP handling), audience, and
artifact manifest before any public source/download or repository visibility
change. This checklist is not a grant of rights or a legal agreement.

The Studio in this repository is a **local, authorized preview**, not a public
hosting configuration. It binds only to 127.0.0.1, has no wallet or live policy
adapter, serves a fixed asset list, and does not execute arbitrary source. Its
EdgeNet button only invokes the fixed read-only genesis probe on explicit user
action. Do not expose the local server directly to the internet.

## Engineering gates

- [ ] Review exact release commit; require all offline CI jobs green.
- [ ] Re-run compiler, stdlib, P0/P1, Studio and conformance tests.
- [ ] Replay pinned Lean models and generated artifacts, retain logs and axiom review.
- [ ] Review compiler/parser limits, dependency versions, reproducibility and
      public service isolation if offering hosted compilation.
- [ ] Inspect desktop and mobile Studio flows: positive, wrong amount, replay,
      unavailable protection, interface-only targets, optional Shield failure,
      read-only EdgeNet available/unavailable.
- [ ] Record that the proof console generates obligations but does not run Lean.
- [ ] Review third-party dependencies, notices, attribution and distribution terms.
- [ ] Audit the exact public bundle, metadata, source maps, bundled source,
      fixtures, links and assets; remove restricted content and credentials.
- [ ] Obtain owner sign-off on **specific** public files, terms, and contribution
      intake; review reporting/support and privacy policies.
- [ ] Record release revision, artifact hashes, test outcomes and known limitations.
- [ ] Verify anonymous desktop/mobile access only after explicit owner approval.

## Not a release claim

No sBPF/EVM execution, Bitcoin UTXO/header validation, Sapling shielded
verification, transaction signing or submission, encryption, custody, chain
settlement, or compiler correctness proof is available. A detached demo signature
is not PQ transaction authorization. Additional distribution rights and hosted access do not follow from passing these
gates; they need separate approval.
