# Crust Solana Client — research preview P0

Inspired by the independent [lean-solana-client](https://github.com/Solizardking/lean-solana-client)
research project. This first slice connects the native Crust compiler, its program
proof checker, and the local SDK VM through a deterministic client command.
It is not a validator, RPC implementation, full ledger replay, or consensus client.

## Five-minute local replay

This path uses only the checked-in synthetic piggy-bank fixture. It does not use a
wallet, RPC endpoint, network peer, credentials, signing, deployment, or real funds.

### Prerequisites

- A clean checkout of this repository.
- Python 3.10 or newer. The independent CL-05 reproduction used CPython 3.11.15.
- `uv`, or `pip` with support for `--require-hashes`.
- A platform for which the pinned `solders==0.29.0` and `z3-solver==5.5.0.0`
  wheels are available. macOS arm64 is independently reproduced; the maintainer
  also independently reproduced the earlier evidence on Linux x86-64. Windows and
  macOS x86-64 remain untested by CL-05.

From the repository root, create an isolated environment and install the exact
hash-pinned dependencies:

```sh
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python --require-hashes \
  -r native/requirements-install.lock
export PATH="$PWD/.venv/bin:$PATH"
```

If `python3` already points to Python 3.10+ and `uv` is unavailable, the equivalent
install is:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install --only-binary=:all: --require-hashes \
  -r native/requirements-install.lock
```

Run the replay, verify the checked-in receipt by recomputing it, then run both test
suites:

```sh
./crust python research/crust-client/client.py replay
./crust python research/crust-client/client.py check
./crust python research/crust-client/test_client.py
./crust python research/crust-client/test_transcripts.py
```

Expected final lines:

```text
PASS: the fixed local replay matches the receipt
....
----------------------------------------------------------------------
Ran 4 tests in ...

OK
```

The complete observed commands, outputs, timings, platform matrix, friction notes,
and current-main rerun are in [CL-05-EVIDENCE.md](CL-05-EVIDENCE.md).

## Reading the receipt

`client.py replay` prints the freshly computed JSON receipt. The important fields are:

- `scope`: the claim boundary; here it is one fixed synthetic accounting fixture.
- `source_sha256` and `elf_sha256`: pins for the input source and compiled artifact.
- `proof_status` and `rules_proved`: results from the existing Crust program checker.
- `steps`: accepted/refused transitions and state-data digests after each step.
- `reference_agreement`: transitions matched against the independent integer model.
- `limitations`: explicit statements of what this result does not establish.

`client.py check` does not trust the checked-in JSON by hash alone. It reruns the
local fixture and compares the complete observed object with `receipt.json`. A
non-zero exit and `receipt differs from a fresh local replay` mean the current
checkout or environment does not reproduce the pinned receipt.

## Troubleshooting

- `crust: proofs need the pinned Z3 solver`: install the lock file exactly as shown
  above, inside the active environment.
- `ModuleNotFoundError` for `solders`, `z3`, or `jsonalias`: confirm that `.venv/bin`
  is first on `PATH`, then rerun the hash-pinned install.
- `crust: 'crust python' needs an installed checkout`: run `./crust` from the
  repository checkout, not a standalone single-file release.
- A receipt mismatch is evidence to investigate, not a reason to overwrite
  `receipt.json`. Record the checkout revision, dependency versions, full output,
  and the first differing field.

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

## Observed DX improvement candidates

These are proposals, not implemented CLI features:

1. Add `crust client doctor` to report Python compatibility, missing pinned
   dependencies, platform/wheel support, and the exact install command.
2. Add `crust client replay` and `crust client check` aliases so a newcomer does
   not need to know the internal Python script path.
3. Add `crust client receipt explain [receipt.json]` to summarize claim scope,
   source/artifact pins, transition counts, proof status, and limitations before
   showing raw JSON.
4. On a receipt mismatch, print the first differing JSON path and both values while
   retaining the current non-zero exit. The existing generic message proves failure
   but makes first-time diagnosis slower.

Each proposal follows a friction point seen in the clean-checkout reproduction:
manual environment discovery, internal-path commands, an undocumented receipt
schema, and an undifferentiated mismatch error.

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
