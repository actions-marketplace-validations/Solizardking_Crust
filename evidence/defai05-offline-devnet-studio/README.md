# DEFAI-05 — Human-controlled offline Devnet Studio

This directory is a local-only, offline-first planning demo for the Crust DEFAI-05 scope. It demonstrates a pinned Devnet planning profile, a disconnected synthetic wallet boundary, explicit action and illustrative-fee review, bounded integer bookkeeping, a human seal step, and an unsigned JSON export.

**It is not a wallet, staking client, transaction builder, Devnet integration, investment tool, or production-ready product.** The browser UI makes no RPC calls, does not connect to a wallet, and cannot sign or broadcast. No real account, key, stake, validator, SOL balance, or reward is read or changed.

## Scope and honest boundaries

- The cluster lock is a documentation reference, not a live `getGenesisHash` response. The selected Devnet example hash can become stale because Devnet can reset. Its source is the [official `getGenesisHash` documentation](https://solana.com/docs/rpc/http/getgenesishash). The UI requires the exact local `cluster-lock.json`; it will refuse an altered or unknown lock instead of silently adopting it.
- The Stake Program ID is the official built-in program ID, pinned to the [official Solana Stake Program repository](https://github.com/solana-program/stake/blob/main/README.md). The four `genesisHashWord*` fields are four big-endian 64-bit words derived from the 32-byte hash so the generated Crust IDL can encode them without treating a digest as a public key.
- The wallet fixture has no public key, credentials, signer, adapter, or connection method. `fixtureId: 1` is a local discriminator, not a wallet address.
- The review checkboxes are local user-interface gates only. They do not authenticate a person's identity or create cryptographic authorization. The Crust model intentionally has no signer account and treats `preview_acknowledged` as an input value, not proof of who supplied it. Do not reuse this model as deployed authorization logic.
- The fee fixture is exactly **5,000 lamports per planned action**. It is synthetic test data, not a current Solana fee quote. Rent exemption, account funding, balances, epochs, activation/deactivation state, vote-account state and rewards are not modelled.
- `total_lamports` is the sum of the amounts entered in the plan. It is **not** a net stake balance or a prediction of how much SOL will remain after a sequence of actions.
- The four action names (`stake`, `delegate`, `deactivate`, `withdraw`) are planning labels. Their explanatory text is not an account-meta list or a real Stake Program instruction. The model stores a bounded action kind, amount and matching fee preview; it does not implement Solana staking semantics.
- `open_plan` validates an already-populated synthetic `StakePlan` fixture and is read-only. `append_action` and `seal_plan` are modelled local state transitions. The browser does not call the Crust program or a chain.
- The Base64 field is Base64 of the exact JSON plan only. It is not transaction bytes, instruction data, a signature, or a signed message.
- The LiteSVM check is a local emulator replay of the compiled program. It uses zeroed placeholder signature bytes with signature verification disabled; no keypair or cryptographic signature is generated. It tests program guards and account rollback, not signature authentication.

## Contents

| Path | Purpose |
| --- | --- |
| `index.html`, `styles.css`, `app.js`, `planner.js` | Local browser interface and dependency-free planner logic |
| `cluster-lock.json` | Exact offline Devnet planning reference and safety flags |
| `wallet-fixture.json`, `fee-fixture.json` | Synthetic, disconnected wallet and fee fixtures |
| `stake_plan.crust` | Native Crust model for opening, appending and sealing a plan |
| `proof-build/` | Generated `.so`, IDL and Crust proof receipt for the exact source |
| `proof-build/ui-preview.png` | Edge screenshot of the initial lock-required UI state |
| `fixtures/` | Deterministic sealed example plan and Base64 of the same JSON |
| `refusal-replay.json` | Local LiteSVM accepted/rejected cases and post-state evidence |
| `test/` | Planner, browser-flow, export, policy and proof-artifact tests |
| `scripts/` | Example generation, proof replay and LiteSVM replay commands |
| `AI_DISCLOSURE.md`, `LIMITATIONS.md`, `SOURCES.md` | AI disclosure, scope limitations and protocol references |
| `TOOLCHAIN.lock.json`, `SHA256SUMS.txt` | Pinned local toolchain and bundle integrity hashes |
| `SUBMISSION_CHECKLIST.md` | Local results and still-pending human/maintainer steps |

## Model and proof

The Crust account invariants pin the cluster tag, four genesis words, Stake Program ID, wallet fixture ID and plan limits. They also bound action count, total planned amounts, illustrative fees and preview parity. The `sealed` field is monotonic (`sealed >= old(sealed)`), and the append instruction requires an unsealed plan.

The last locally generated proof receipt records:

- Crust proof status: `proved`.
- All **48** listed rule obligations and the bytecode obligation: `proved`.
- Source and ELF SHA-256 values: in `proof-build/defai05_stake_plan.proof.json`.
- The proof claim covers only the exact Crust source/compiled bytes and named model rules. It is not a security audit, a validator/runtime guarantee, or proof of a deployed program.

`scripts/replay-proof.py` calls Crust's independent receipt checker, which recompiles and re-proves the source before comparing the saved receipt. A changed source, binary or rule verdict must fail the replay.

`scripts/replay_litesvm.py` loads the proof-pinned ELF and IDL, seeds one synthetic program-owned account locally, validates `open_plan`, exercises action and fee guards, appends the checked-in example actions, seals the plan, and confirms that rejected instructions leave account bytes unchanged. The checked replay has **18 cases** (4 accepted, 14 rejected); all 14 rejected calls preserve the account bytes. The replay report records the exact source/ELF hashes and limitations.

The dependency-free Node suite has **30 tests** covering the UI flow, lock and wallet fixtures, input-review invalidation, arithmetic and tamper guards, CSP/network restrictions, LiteSVM evidence, proof/IDL consistency and the hash manifest.

## Reproduce locally

Run these commands from the Crust repository root on Windows PowerShell. Use Python 3.12 and Node 24 (the code itself uses standard-library Python and Node APIs); no RPC endpoint, Solana CLI, paid service, VPS, or wallet is needed.

```powershell
python -m venv .venv
\.venv\Scripts\python.exe -m pip install --require-hashes -r native\requirements-install.lock

node evidence\defai05-offline-devnet-studio\scripts\create-example.cjs

\.venv\Scripts\python.exe .\crust check .\evidence\defai05-offline-devnet-studio\stake_plan.crust
\.venv\Scripts\python.exe .\crust program .\evidence\defai05-offline-devnet-studio\stake_plan.crust --out-dir .\evidence\defai05-offline-devnet-studio\proof-build
\.venv\Scripts\python.exe .\evidence\defai05-offline-devnet-studio\scripts\replay-proof.py

$env:PYTHONPATH = (Resolve-Path 'sdk\python').Path
\.venv\Scripts\python.exe .\evidence\defai05-offline-devnet-studio\scripts\replay_litesvm.py

\.venv\Scripts\python.exe .\evidence\defai05-offline-devnet-studio\scripts\make-hashes.py
node --test evidence\defai05-offline-devnet-studio\test\*.test.cjs
\.venv\Scripts\python.exe .\evidence\defai05-offline-devnet-studio\scripts\make-hashes.py --check
\.venv\Scripts\python.exe .\evidence\defai05-offline-devnet-studio\scripts\build_evidence_record.py
\.venv\Scripts\python.exe .\scripts\check_evidence.py .\evidence\records\defai05-offline-devnet-studio.json
```

The pinned dependency lock is verified with pip hashes. `SHA256SUMS.txt` covers every file in this bundle except the manifest itself; `scripts/make-hashes.py --check` rejects missing, modified or unlisted files. The repository-level evidence record then hashes the artifacts it describes. The LiteSVM runtime package is `solders==0.29.0`; its `with_sigverify(False)` emulator setting is explicitly recorded in `refusal-replay.json`.

## Open the interface

Open `index.html` in a browser. Select the supplied `cluster-lock.json` file using the cluster-lock picker. Draft creation stays disabled until that local file matches every pinned field. Add an action, review its amount and static fee, review the cumulative preview, tick the final acknowledgement, and seal the plan. Export is enabled only after sealing.

The retained screenshot in `proof-build/ui-preview.png` shows the initial state before the local lock file is selected; it is not evidence of a live cluster connection or an executed transaction.

Changing an action type or amount clears the per-action review acknowledgement. Selecting a different or invalid cluster-lock file resets the draft and disables creation. The browser Content Security Policy uses `connect-src 'none'` and loads only local scripts and styles.

## AI assistance and contribution disclosure

AI assistance (OpenAI ChatGPT) was used to help draft and implement code, tests, documentation and evidence scripts. The source, build, proof, replay and test commands are recorded in this directory. No hosted Studio proprietary source or third-party staking SDK was copied into this contribution. The code in this directory is attributed to `wondxpt` and marked Apache-2.0 in the repository `REUSE.toml`, subject to the upstream contribution terms and DCO.

This local work has not been reviewed or accepted by the Crust maintainer. A passing local proof and replay are not a substitute for the issue's required independent maintainer review. No payment or deployment is claimed.
