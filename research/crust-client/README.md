# Crust Solana Client — research preview P0

Inspired by the independent [lean-solana-client](https://github.com/Solizardking/lean-solana-client)
research project. This first slice connects the native Crust compiler, its program
proof checker, and the local SDK VM through a deterministic client command.
It is not a validator, RPC implementation, full ledger replay, or consensus client.

## Replay it

From the Crust repository root, with the existing Crust Python environment
and the pinned packages in `native/requirements-install.lock`:

```sh
crust python research/crust-client/client.py replay
crust python research/crust-client/client.py check
crust python research/crust-client/test_client.py
```

A checkout can instead run these scripts using a Python environment containing
the pinned packages. No network, wallet, RPC endpoint, real funds or account
credentials are used by the client. Its only program is the existing
`examples/programs/piggy_bank.crust` accounting fixture.

## Evidence

- Compiler produces an 840-byte sBPF ELF.
- 2/2 declared rules proved by the existing Crust program checker.
- 6/6 fixed transitions agree with an independent Python integer reference:
  three accepted and three refused; refused transitions preserve account bytes.
- Two fresh CLI runs are byte-identical; `check` replays the fixture instead of
  trusting a hash alone, and the test suite rejects an altered receipt.
- See `receipt.json` for exact scope, source and ELF SHA-256 and state digests.

The SDK uses a local LiteSVM instance with signature verification disabled.
The Python orchestration is not written in native Crust, and the Crust source
compiles to sBPF rather than a host validator binary. Neither the client nor
the runtime is formally verified by this result.

## Roadmap (proposed; not implemented)

| Phase | Deliverable | Evidence gate |
|---|---|---|
| P0 | Fixed local execution client | Reproducible receipt and reference agreement |
| P1 | Offline client fixture decoding and typed instruction/account adapters | Byte-for-byte parity on pinned public fixtures |
| P2 | Offline block/entry transcript validation | Pinned Agave reference, deterministic replay and explicit unsupported cases |
| P3 | Native host Crust runtime experiments | Checked bounded arithmetic and host portability, measured separately |
| P4 | Read-only observation interface | Independent review, strict inputs, explicit trust assumptions; no voting |
| P5 | Local multi-node replay research | Agave reference state agreement; separate review before any network expansion |

No mainnet voting, ledger ingestion, peer messaging, signing, deployment, or
production validator claims are part of this preview. Each phase needs its
own reproducible evidence and independent review before being released.

See [LEAN-REFERENCE.md](LEAN-REFERENCE.md) for the pinned Lean research transfer and the implemented synthetic transcript comparison.
