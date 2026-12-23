# Contributing to Crust

**Welcome, Crustaceans. 🦞** Crust is an independent, Solana-first
programming language. Proposals and public feedback are welcome from builders
everywhere, regardless of their preferred chain or experience level.

## Everyone can participate

- Use [public issues](https://github.com/Solizardking/Crust/issues/new/choose)
  to share ideas, non-sensitive bug reports, documentation suggestions, or
  proposed synthetic fixtures.
- Describe the expected behavior and why it matters. Small, actionable ideas
  help maintainers review changes.
- Do not include credentials, real payment intents, private source, or
  sensitive vulnerability details in a public issue. Use SECURITY.md for
  private reporting.

The language and tools are open source under Apache 2.0. [LICENSING.md](LICENSING.md)
says which files that covers.

You keep the copyright in what you contribute, and you license it under Apache 2.0,
the same license everyone else gets. Add a `Signed-off-by` line to each commit
(`git commit -s`) to confirm the [Developer Certificate of Origin](https://developercertificate.org/):
that you wrote the change or have the right to submit it. If your employer may own your work, get their permission
first. List any third-party code and its license in the pull request. Open an issue
before changing a proprietary file, because that needs a separate agreement.

Follow the [community conduct guide](CODE_OF_CONDUCT.md).

## For authorized collaborators

1. Use a branch; do not push directly to main.
2. Read [language semantics](docs/language.md), [interop boundaries](INTEROP.md),
   [P0](P0.md), and [P1](P1.md).
3. Start with a minimal synthetic fixture and explain the expected behavior.
4. Preserve exact protection requirements, amount units, evidence categories,
   deterministic semantics, and the independent checker boundary.
5. Include tests, discuss any specification change, and open a small PR.
6. Report exactly what was checked and what remains unverified.

Run locally from the root (Python 3.10+):

    python3 -m unittest -v
    python3 -m unittest discover -s conformance/tests -p 'check_*.py' -v
    python3 -m studio

For the PQ lane, install the pinned dependency in an isolated environment and
run the Shield tests and detached demo in DEVELOPER-PREVIEW.md. For proof
changes, replay the exact pinned Lean toolchain using P0.md and P1.md, audit
axioms, and retain the relevant logs/digests for review.

## Contribution priorities

- Compiler diagnostics, documentation, accessibility, and examples.
- Typed language/stdlib conformance cases and deterministic receipt replay.
- Negative fixtures for independent PQ, encryption, finality, and boundary requests.
- Chain-specific fixture vocabularies and reviewed proof obligations.

No production keys, signatures for real payment intents, secrets, private
witnesses, live transactions, or sensitive chain evidence in examples or tests.
Keep external network actions opt-in. A successful fixture, hash, RPC identity
response, or generated Lean artifact is not a deployed-code correctness claim.

Security-sensitive findings should follow [SECURITY.md](SECURITY.md), not an
ordinary issue. Review the [release gates](RELEASE-CHECKLIST.md) before publishing additional source, downloads, or a hosted preview.
