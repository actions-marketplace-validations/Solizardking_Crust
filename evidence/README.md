# Evidence records

To see every result and who checked it, start with the [evidence catalog](catalog/README.md). This page is about the
file format for a single record.

One format for Crust and PQai: [`evidence-v1.schema.json`](evidence-v1.schema.json),
`solana-evidence/v1`. Crust keeps a byte-identical copy.

A record says what was checked, how, against which files, and what it doesn't show. It
never grants permission: `authorization` is always `false`, and the schema rejects
anything else.

| Kind | What it can show | What it can't |
|---|---|---|
| `lean_theorem` | A statement about a model holds | That compiled code matches the model |
| `bytecode_proof` | Named rules hold for exact program bytes, under stated assumptions | Anything outside those rules |
| `signature_conformance` | A verifier agrees with named vectors in one named profile | Security, or another profile |
| `artifact_correspondence` | Two artifacts were tied together by a stated check | That either is correct |
| `local_replay`, `static_cost`, `measured_cost` | One run or count | The network's cost |
| `rpc_receipt` | What a devnet RPC returned | Independent proof of inclusion |
| `provenance` | Where something came from | Its quality |

```sh
python3 scripts/check_evidence.py          # schema, file hashes and rules
python3 scripts/check_evidence.py --hash   # after an artifact changes on purpose
```

`source_commit` is the commit the work started from. The file hashes say exactly what
was checked.
