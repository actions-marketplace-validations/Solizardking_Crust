# IMP-04 • Offline catalog verification

For [issue #767](https://github.com/Solizardking/Crust/issues/767), based on
`4eb7e4fb808dda5a05a5eca9357ffd7f845b2acd`. Independent fictional fixtures only.
No Imperial affiliation. Linux x86_64, Python 3.12.16, Crust 0.1.0, Git 2.56.1.

## Public surface

The only Imperial tools are `crust_imp_schema(schema_id)` and
`crust_imp_evidence(lane)`. Both advertise read-only, closed-world access.
Neither offers account, credential, wallet, routing, signing or order operations.
The patch leaves Studio, Clerk OAuth and Axiom telemetry untouched.

A known schema returns the parsed document and the SHA-256 of its original bytes,
including any repository annotations. The shared PERPS-01 document comes directly
from `research/crust-perps/schemas/accounting-record.schema.json`.
Evidence returns only the requested row's id, result and summary. A successful
lookup can report a failed experiment. Its digest covers the complete evidence
file read to select that row.

| Input or condition | Result |
| --- | --- |
| Invalid schema id type, blank or over 64 characters | error / invalid_schema_id |
| Unlisted schema or absent row for a known lane | not_found |
| Unlisted lane | error / unknown_lane |
| Unreadable bundle, wrong schema tag or duplicate requested row | unavailable |
| Extra or missing arguments, unregistered Imperial tool | Rejected before lookup by the local argument checker or preview dispatcher |

Freshness is always `bundled_snapshot` with both live flags false. Missing mock
metadata leaves the documentation date null. Missing evidence leaves its digest
null. No network fallback exists. Identity and row checks assume trusted local
files. They do not perform full JSON Schema validation or authenticate the bundle.

## Reproduction from the repository root

| Command | Local outcome |
| --- | --- |
| `python3 research/imperial-crust/python/check_sums.py` | Pass on committed snapshot |
| `python3 research/imperial-crust/python/replay.py` | Pass, five lanes |
| `python3 research/imperial-crust/python/replay.py --check` | Pass |
| `python3 research/imperial-crust/tests/test_imp.py -v` | Pass, 11 tests |
| `python3 tools/mcp_plugin_sync.py` | Pass |
| `python3 tools/skill_sync.py` | Pass |
| `python3 scripts/check_research_snapshot_pins.py` | Pass, local pins only |
| Live services, hosted deployment, trading and external review | Not run |

Check SHA256SUMS **before** regenerating in a disposable checkout.
Replay rewrites local timings in JSON and HTML. The replay comparison ignores
latency, while the manifest checks exact bytes. The manifest records the catalog,
tests and evidence hashes. The shared PERPS-01 schema SHA-256 was
`106e6b18e7825e18eeb41b5fb2b844dce0b377e1885ac8de88f1f542a939e65f`.

OpenAI Codex assisted with implementation, regression tests, local command
execution, diff review and this report. These are agent-run results. No
independent human verification is claimed. No third-party material was added.
