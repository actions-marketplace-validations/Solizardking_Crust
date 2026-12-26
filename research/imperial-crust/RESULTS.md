# Local results (2026-12-26)  <!-- pragma: allowlist secret -->

Independent author run. Not an Imperial measurement and not a live-API check.

## Tool versions

| Tool | Version |
| --- | --- |
| Python | 3.12.3 |
| Crust CLI | 0.1.0 |
| Host | Linux x86_64 |

Z3 was not required for this pack. `crust program` proofs were not run.

## Commands

```sh
python3 -m compiler check research/imperial-crust/crust/normalize.crust
python3 -m compiler check research/imperial-crust/crust/costs.crust
python3 -m compiler check research/imperial-crust/crust/wide_fee.crust
python3 -m compiler compile research/imperial-crust/crust/normalize.crust --target ir-json --out /tmp/normalize.ir.json
python3 -m compiler compile research/imperial-crust/crust/costs.crust --target python --out /tmp/costs.compiled.py
./crust compile research/imperial-crust/crust/wide_fee.crust --target sbpf-wide-expr --out /tmp/wide_fee.so
./crust eval research/imperial-crust/crust/normalize.crust presence_code '[true, false]' --value-only
python3 research/imperial-crust/python/replay.py
python3 research/imperial-crust/python/replay.py --check
python3 research/imperial-crust/tests/test_imp.py -v
./crust eval research/imperial-crust/crust/costs.crust trading_fee_micro '[1000000, 1]' --value-only  <!-- pragma: allowlist secret -->
python3 research/crust-perps/litesvm_replay.py
python3 tools/mcp_plugin_sync.py
python3 tools/skill_sync.py
```

## Pass / fail / not-run

| Check | Result |
| --- | --- |
| Official docs fetch (`docs.imperial.trade`, `llms.txt`, `developers/api.md`) | pass |
| Guessed `/trade/*.md` paths recorded as not-found bodies | pass |
| Live Imperial API / OpenAPI fetch | not-run (intentionally) |
| `compiler check` on three `.crust` files | pass |
| IR / Python compile of `normalize.crust` and `costs.crust` | pass |
| Native `sbpf-wide-expr` compile of `wide_fee.crust` (1544 bytes) | pass |  <!-- pragma: allowlist secret -->
| Native ELF SHA-256 determinism on second compile | pass |
| IR SHA-256 determinism on second compile | pass |
| `crust eval` of `presence_code` | pass (returned 2) |
| `crust eval` of `muldiv` fee/funding kernels | pass (`trading_fee_micro(1000000, 1)` returned 100) |  <!-- pragma: allowlist secret -->
| IMP-02 parity vs independent decimal reference | pass (3/3 fictional markets) |
| IMP-03 fee/funding vs independent integer reference | pass (5/5 fictional costs) |
| Public worked examples on fictional records ($1 fee, $4.80 funding) | pass |
| Missing vs null distinction | pass |
| MCP mock schema/evidence lookup, freshness, forbidden tools | pass |
| Hosted read-only `crust_imp_schema` / `crust_imp_evidence` | pass |
| `mcp_plugin_sync` and `skill_sync` | pass |
| Replay `--check` hash agreement (latency fields ignored) | pass |
| Original showcase left `bounties/ledger.json` unchanged | pass (later owner-approved funding added IMP-01..05 at 0.25 SOL each) |
| Clerk OAuth / Axiom telemetry unchanged | pass |
| LiteSVM runtime replay of the wide-expr ELF | pass (`solders==0.29.0`; 1544-byte ELF; success CU 36; div-by-zero CU 31; lowered PERPS fee/funding kernels also replayed; see `research/crust-perps/receipts/litesvm.json`) |  <!-- pragma: allowlist secret -->
| Independent third-party review | not-run |

## Limitations

See `showcase/evidence.json` and `SOURCES.md`. Fixture units are original Crust units. Historical adapter integer encodings remain unverified. Local latency is not exchange latency.
