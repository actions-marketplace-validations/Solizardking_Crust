# Bounty DCO reconciliation: maintainer-added commits

Status: proposed maintainer procedure; no claim verification or payout is authorized by this document. Existing DCO policy remains unchanged.

## Case: crust-254-2 / PR #284

[Contributor report](https://github.com/Solizardking/Crust/pull/284#issuecomment-8078544199) states that the automated gate refuses a previously accepted slot because a maintainer added an unsigned commit.

GitHub commit metadata independently confirms:

- Contributor commit [411eb56233216b980bf819453383278560195622](https://github.com/Solizardking/Crust/commit/411eb56233216b980bf819453383278560195622): author mrbuho-O (numeric GitHub account 355083923); a Signed-off-by trailer is present.
- Maintainer commit [575d3f5b6f5652b65d4b0a4f6e108081c7c08012](https://github.com/Solizardking/Crust/commit/575d3f5b6f5652b65d4b0a4f6e108081c7c08012): author Solizardking (numeric GitHub account 108096810); receipt refresh and README, no Signed-off-by trailer.
- PR #284 is merged. Rewriting public history to add a trailer would be inappropriate.

Both verifiers currently require all commits on the PR to carry a valid DCO trailer, consistent with CONTRIBUTING.md. A missing maintainer trailer should not be attributed to the contributor, but the missing certification is still a real gap.

## Resolution before claims open

1. Preserve the accepted bounty ledger entry and the original eligibility policy. Do not mark it paid or ask the contributor to resubmit work.
2. The actual author of the unsigned commit must review the Developer Certificate of Origin and provide their own explicit, verifiable attestation for that exact commit. No agent can certify another person's rights or invent a signature.
3. Record that attestation with the exact commit, author ID and link to the public statement. Maintain an auditable case record. Do not treat an unsigned maintainer commit as automatically exempt.
4. Maintainers should determine, with policy review, whether documented retrospective certification of already-merged historical commits is acceptable. Any future automated adjudication must be narrow, fail closed, preserve checks for all contributor and third-party commits, and require independent review before deployment. Until then, show the case as a maintainer reconciliation pending, rather than a contributor failure or eligible payout.
5. Test any eventual approved policy on synthetic fixtures: valid signed commits, contributor unsigned, unrelated author unsigned, maintainer unsigned with no attestation, mismatched commit identity, and valid independently verified attestation. Keep the JavaScript and Python gate behavior aligned.
6. Require the normal authenticated claim workflow and human payment authorization. No payout until the claim portal is ready for all contributors.

Going forward, maintainers should sign their own commits before appending them to contributor branches. This document does not change claim code, DCO policy, historical commits, the ledger, or any payout state.
