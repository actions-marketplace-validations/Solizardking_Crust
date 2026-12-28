# Submission checklist

## Local implementation and evidence

- [x] Deliverable isolated under the repository's open-source `evidence/` path.
- [x] Crust source model compiles.
- [x] All 48 rules in the saved Crust proof receipt are `proved`.
- [x] Receipt is replayed against the exact source and compiled bytes.
- [x] IDL contains the three plan lifecycle instructions and no signer declaration.
- [x] Static browser interface uses local files only and denies browser network connections by CSP.
- [x] Local lock file is read and must match every pinned value before a draft can be created.
- [x] Synthetic wallet, fixed fee fixture and rent omission are explicit.
- [x] 18 LiteSVM accepted/rejected cases and account rollback checks pass; 30 Node tests pass, including tamper, bounds, no-network, no-signer, export and browser-flow cases.
- [x] AI assistance and protocol references are disclosed.
- [x] SHA-256 manifest is included.

## External steps (not completed by this local package)

- [ ] Contributor reviews all changes and personally confirms the DCO attestation before any `Signed-off-by` commit.
- [ ] Confirm to the issue owner that DEFAI-05 is the sole active assignment and address any other queued alternatives, as requested in the activation comment.
- [ ] Maintainer performs the required independent review after a PR is submitted.
- [ ] Maintainer accepts the PR and confirms any bounty claim through the official portal when available.

No PR, public comment, email, deployment or bounty claim is made by this local work stage. A passing local test suite does not substitute for contributor attestation or maintainer review.
