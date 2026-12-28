# Scope boundaries and limitations

This deliverable intentionally implements only the approved offline and unsigned planning slice.

## Not implemented or not verified

- No live Devnet or other RPC calls. The Genesis Hash is a static documentation example; it is not a claim about the current Devnet state.
- No wallet adapter, wallet connection, private key, seed phrase, signer, signature bytes or signing operation.
- Human-review acknowledgements are not authenticated. They are local UI state and model input values only; there is no cryptographic identity, signer check, role check or authorization policy. This is deliberate for the offline mock and is not safe as deployed authorization logic.
- No transaction construction or transaction export from the browser, no signing, no broadcast and no live funds. A separate local LiteSVM replay is run with zeroed placeholder signature bytes and signature verification disabled; it is not a real signed transaction or chain broadcast.
- No current network fee quote. The 5,000-lamport per-action amount is fixed synthetic fixture data.
- No rent-exemption estimate, stake-account reserve, funding calculation or rent-inclusive total.
- No live account/authority/validator checks, epoch timing, warmup/cooldown calculations, deactivation state or withdrawal eligibility checks.
- No production deployment, Solana validator runtime or public Devnet/testnet/mainnet test. The only program execution check is the explicitly scoped local LiteSVM replay.
- No independent maintainer review or bounty payment/claim confirmation.

## Important modeling details

The plan's four action codes are labels for a reviewable queue, not executable Solana instructions. The Crust source verifies bounds and lifecycle invariants over a synthetic plan record. The generated ELF is a Crust compiler output for that model; it has not been deployed or run on a Solana validator.

The genesis hash is decoded to four big-endian `u64` words because the Crust compiler serializes its `key` type in the IDL as a `pubkey`. Treating the digest as a public key would be semantically misleading. The four integer words are compared against the locally selected lock file and the Base58 display value is checked by tests.

The file lock check is an integrity comparison against constants shipped with the page. It does not authenticate the file's origin, query a remote cluster or prove that a node is connected to Devnet. Since the app does not connect to any node, it cannot be used to execute a plan.
