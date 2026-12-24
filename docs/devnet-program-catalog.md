# Crust devnet program catalog

An opt-in catalog of published deployment receipts, not a crawler of all Solana programs. Solana executable accounts do not reliably identify their source language. A complete list requires developer registration and provenance evidence; never claim exhaustiveness.

A record identifies the program, network, source or public evidence, expected artifact digest, and evidence status. It does not grant access or verify authorship, and proof receipts are not deployment attestations. Use three separate claims: deployment reported, executable observed, artifact correspondence independently checked. Keep a check timestamp and exact status; don't silently promote a reported claim. For upgradeable programs, the historical receipt is not evidence of the current bytes.

First UI: a read-only list with source links, digest, search and status. The seed is a historical owner-reported devnet receipt; the listing has not performed a fresh RPC or hash check. Accept only publisher-approved public data; never ingest keys, private source, personal files, or RPC credentials. No wallets, signing, scans, automated vulnerability triage or transactions.

Later, a reviewed submission process can accept explicit opt-in registrations, check network identity, record a narrowly scoped exact artifact review, and update the public evidence status. Protect metadata against impersonation and expose stale records clearly. No blanket claim that every compiled program is safe.
