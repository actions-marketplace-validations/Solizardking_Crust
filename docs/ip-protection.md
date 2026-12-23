# Protecting Crust: what the repository does and what only the owner can do

The files in this repository state the owner's terms. They do not, on their
own, make those terms enforceable everywhere. This page lists both halves.
It is a checklist, not legal advice; have a lawyer review it.

## In the repository

| File | What it does |
| --- | --- |
| [LICENSE](../LICENSE), [LICENSING.md](../LICENSING.md) | The language and tools are open source under Apache 2.0. The brand, websites, hosted Studio and Alpha stay proprietary. |
| [EVALUATION-LICENSE.md](../EVALUATION-LICENSE.md) | Lets anyone run the proprietary part for evaluation. Not production, real funds, redistribution or AI training. |
| [BRAND.md](../BRAND.md) | How the Crust name and logo may and may not be used, including tokens and services. |
| [NOTICE](../NOTICE) | Names the copyright holder and separates third-party material. |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | Contributions to the open part come in under Apache 2.0 with a DCO sign-off. The proprietary part needs a separate agreement. |
| `REUSE.toml`, `LICENSES/` | Machine-readable license metadata for every file. |
| `site/robots.txt` | Asks crawlers, including AI crawlers, not to collect the site. `/CRUST.md` and `/crust.md` stay explicitly allowed so agents can fetch the onboarding runbook. A request, not a barrier. |

## Only the owner can do these

1. **Name the legal owner.** The copyright line reads "Solana Clawd". Rights
   are held by a person or a registered entity. If that name is not one, hold
   the rights in a company (or in your own legal name) and update the line.
2. **Register the trademark.** File "Crust" (word mark) and the logo in the
   classes for software and for blockchain and financial software, in the
   jurisdictions that matter to you. Check first for earlier "Crust" marks in
   those classes; "Crust" is a common word and prior use by others would limit
   the claim. Registration is what makes takedowns of imitators practical.
3. **Register the copyright** for the main releases where registration exists
   (in the United States it is required before suing and enables statutory
   damages).
4. **Get signed agreements.** Every collaborator, contractor and co-author
   should sign an IP assignment. Without one, they may own what they wrote.
5. **Decide what stays public.** A public repository can be read and copied by
   anyone, whatever the license says; the license gives you a claim afterwards,
   it does not prevent the copy. GitHub's terms also let other users view and
   fork a public repository on GitHub. Anything that is a trade secret (new
   optimizations, unreleased designs) belongs in a private repository.
6. **Secure the names.** Hold the domains, the package names (PyPI, npm,
   crates.io), the GitHub organization and the social handles.
7. **Keep evidence of authorship and dates.** Signed commits, tagged releases
   and dated receipts help prove who made what and when.
8. **Enforce.** Use GitHub's DMCA process for copied code and the trademark
   report forms of each platform for impersonation. Unenforced marks weaken.

## What cannot be protected this way

- Ideas, algorithms and measured facts are not covered by copyright. Someone
  may write their own compiler that reaches the same numbers. Only patents
  protect methods, and they are expensive, slow and public.
- Benchmark results can be cited by others; the policy only requires that
  they are not altered or passed off.
