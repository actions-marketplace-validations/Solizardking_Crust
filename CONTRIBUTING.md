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

## Send a change

You don't need permission or a written agreement to change the open source part.

1. Fork the repository and use a branch. For a large change, open an issue first so we can agree on the approach.
2. Read [language semantics](docs/language.md), [interop boundaries](INTEROP.md),
   [P0](docs/P0.md), and [P1](docs/P1.md).
3. Start with a minimal synthetic fixture and explain the expected behavior.
4. Preserve exact protection requirements, amount units, evidence categories,
   deterministic semantics, and the independent checker boundary.
5. Include tests, discuss any specification change, and open a small PR.
6. Sign off each commit with `git commit -s`.
7. Report exactly what was checked and what remains unverified.

If this is your first time here, do the [five-minute guide](docs/FIVE-MINUTES.md) and send a
[first program report](https://github.com/Solizardking/Crust/issues/new?template=first-program.yml). That is a useful contribution too.

Run locally from the root (Python 3.10+):

    python3 -m unittest -v
    python3 -m unittest discover -s conformance/tests -p 'check_*.py' -v
    python3 -m studio

To run what CI runs, in one command, see the [acceptance checks](RELEASE-CHECKLIST.md#1-acceptance-checks).

For the PQ lane, install the pinned dependency in an isolated environment and
run the Shield tests and detached demo in DEVELOPER-PREVIEW.md. For proof
changes, replay the exact pinned Lean toolchain using docs/P0.md and docs/P1.md, audit
axioms, and retain the relevant logs/digests for review.

## Contribution priorities

For new Crust research and bounty implementations, make the primary deliverable native `.crust`
source with reproducible Crust compiler/checker receipts appropriate to that target. An existing
Lean model may serve as a clearly labeled reference or independent checker; it is not a substitute
for the requested native artifact. Do not treat a model-level result as a Bitcoin, Solana or other
chain execution guarantee. Existing accepted work and explicitly scoped independent-checker tasks
retain their original terms.

- Compiler diagnostics, documentation, accessibility, and examples.
- Typed language/stdlib conformance cases and deterministic receipt replay.
- Negative fixtures for independent PQ, encryption, finality, and boundary requests.
- Chain-specific fixture vocabularies and reviewed proof obligations.

No production keys, signatures for real payment intents, secrets, private
witnesses, live transactions, or sensitive chain evidence in examples or tests.
Keep external network actions opt-in. A successful fixture, hash, RPC identity
response, or generated Lean artifact is not a deployed-code correctness claim.

Security-sensitive findings should follow [SECURITY.md](SECURITY.md), not an
ordinary issue. Only the owner publishes releases, following the [release checklist](RELEASE-CHECKLIST.md).

## Optional contributor recognition on X

At bounty acceptance, maintainers should invite the contributor to opt in to an X shout-out (or decline silently). The pull request template includes the optional step. Use the separate [official X developer group thread](https://github.com/Solizardking/Crust/issues/873) for group invitations; consent to one is not consent to the other.

We love celebrating the developers and researchers behind Crust. If you would like us to tag your X account in public contribution updates, reply from your own GitHub account in [the opt-in recognition thread](https://github.com/Solizardking/Crust/issues/700) with your X handle and explicit opt-in. You may choose GitHub-only recognition or withdraw permission there at any time.

Maintainers must not infer a handle from a GitHub username or tag anyone without their explicit opt-in. Record only the public handle, GitHub account identity and opt-in comment reference; honor corrections and withdrawals before future posts. Recognition is optional and never affects bounty eligibility, acceptance, rewards, or the claim process. Do not share wallet addresses, private contact details or other personal information in the recognition thread.

