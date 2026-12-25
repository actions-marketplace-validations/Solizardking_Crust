# Security reporting and supported scope

Crust is an experimental preview, not a production wallet, settlement service,
or cryptographic enforcement engine. Report concerns involving compiler trust
boundaries, receipt semantics, unsafe defaults, local Studio, dependency
provenance, or accidental exposure privately to the repository owner through an
authorized private channel. Use GitHub private vulnerability reporting only if
the owner has enabled it; otherwise contact the owner privately.

Do not post sensitive vulnerability details, real credentials, wallet keys,
private witnesses, exploit material, or private source in public issues. Provide
a concise impact summary, affected revision, expected behavior, and a safe
synthetic test where appropriate. Do not test third-party systems or send live
transactions to demonstrate a finding.

The current preview has no production support or SLA. Acknowledge only reviewed
findings and timeframes; coordinate a disclosure decision with the owner before
publication. The read-only EdgeNet probe checks a pinned genesis response, not
consensus, transaction validity, or a production feature gate.

For an independent security review, start with the [audit guide](docs/audit-guide.md): scope, trust boundaries, build steps and the owner self-review.
