# CL-01 independent replay — creasylol

Independent reproduction for CL-01 (#557, 0.25 SOL) of PR #556's fixed
piggy-bank program and synthetic state replay. Prepared with AI assistance
(Muse), disclosed per bounty rules.

## Pinned candidate

- PR #556 head: `0da10870f7006baf75f5c2c35e82e911b9ebaa64`
- PR #556 base: `f0f74ecd9f39f7bb2b7eb82e73f9c0f404c31685`
- Source `examples/programs/piggy_bank.crust` SHA-256:
  `e7d2d2b437a1d190371c30fa5f2c1dfb8e0480ee43f9fb880da5375ab27b4c59`
- Receipt ELF SHA-256:
  `8bd723dd56f475d969f7451ec06b06fdb3d383eddee01b564823468ef936e705`
- Candidate transcript SHA-256:
  `d81ac2aa6b23fa81c2394298ec7cef5944534a24ec221cf602afad801cd8adc3`
- Reference transcript SHA-256:
  `993bbf0f298a37f15f3d3ec53c0fdc059ec648053b61154ac62f7ffddff818b4`

## Environment

- Linux x86_64, kernel 7.0.0-58-generic, AMD EPYC 9D64, 4 CPUs, 7.8 GiB RAM
- Python 3.12.3, clean venv from `native/requirements-install.lock`
  (`pip install --require-hashes`): jsonalias 0.1.1, solders 0.29.0,
  typing_extensions 4.16.0, z3-solver 5.5.0.0 (z3 5.5.0)
- No network, wallet, RPC, real funds or credentials used by the client.

## Commands and raw results (all exit 0 unless noted)

```sh
python research/crust-client/client.py replay   # twice
python research/crust-client/client.py check
python research/crust-client/test_client.py -v
python research/crust-client/transcripts.py candidate
python research/crust-client/transcripts.py reference
python research/crust-client/transcripts.py compare cand.json ref.json \
  --candidate-sha256 d81ac2aa6b23fa81c2394298ec7cef5944534a24ec221cf602afad801cd8adc3 \
  --reference-sha256 993bbf0f298a37f15f3d3ec53c0fdc059ec648053b61154ac62f7ffddff818b4
python research/crust-client/test_transcripts.py -v
```

- Replay run 1 and run 2 byte-identical, SHA-256
  `9877a457256d792d1dc13e70507d5f785139e7aabac6d6c72bb3d63fd34008f4`,
  and identical to the checked-in `research/crust-client/receipt.json`
  (see `replay.json` in this folder).
- ELF 840 bytes, SHA-256 as pinned above; proof status `proved`,
  2/2 rules proved.
- 6/6 transitions agree with the independent integer reference:
  amounts 60, 50, 40, 0, 1, 18446744073709551615 against cap 100 —
  3 accepted (60→60, 40→100, 0→100), 3 refused (50, 1, u64 max)
  with account bytes preserved (data SHA-256 unchanged on refusal).
  Final account `{cap: 100, saved: 100}`.
- `check`: `PASS: the fixed local replay matches the receipt`
- `test_client.py`: 4 tests OK (reproducible CLI, receipt check,
  reference, replay).
- Fresh candidate/reference transcripts byte-identical to the checked-in
  pins above (see copies in this folder).
- `compare`: `PASS: 6 declared synthetic account transitions match`
- `test_transcripts.py`: 4 tests OK (match, bad pin, divergent state
  with fresh pin, missing transition).
- Negative control: receipt altered to `elf_bytes: 841` →
  `check --receipt altered.json` exits 1,
  stderr `receipt differs from a fresh local replay`.

## Discrepancies

None. Every pinned digest, count and outcome reproduced exactly.

## Limitations

Local LiteSVM only; signature verification disabled in the SDK test VM;
not a ledger replay, consensus implementation, network client or
validator; no real funds, wallet, RPC, network connection or mainnet
deployment. The Python orchestration is not native Crust and neither
client nor runtime is formally verified by this result. Transcript
comparison verifies declared data, not producer authenticity.

## Licensing

Crust language/compiler/SDK/examples/tests/docs are Apache-2.0
(`LICENSE`, `LICENSING.md`, `REUSE.toml`); brand/website/Studio are
proprietary and untouched here. This evidence folder is submitted
under Apache 2.0, no third-party code/data/assets, no credentials.
