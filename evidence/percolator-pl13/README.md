# PL-13 · Offline Percolator evidence manifest

Two fictional tile counters emit the same 54 bytes. Only one run supplies a
mock proof log. Does the other run inherit its result? The replay keeps
outcomes under the run ID, even if artifact digests coincide.

## Replay

From the repository root, run `python3 -I -B evidence/percolator-pl13/replay.py`.
It reads only the local manifest and named files. No installation, network,
compiler, prover or repository checkout beyond this directory is required.
The reference environment was CPython 3.12.16 (standard library), Linux
x86_64, glibc 2.41. To compare the complete report and run the controls:

```sh
cd evidence/percolator-pl13
python3 -I -B replay.py > actual.json
cmp actual.json expected.json
python3 -I -B test_replay.py -v
```

The expected UTF-8/LF report has SHA-256
`f62bf3a047e8d8b8075d299a469632d0e6f3c4770009de8b574b6f7dfa0ffb63`.
Three files match. The following **reported** results are invented.

| Run | Build | Promise | Compiler certificate | Link to bytes |
| --- | --- | --- | --- | --- |
| upstream | passed | passed | failed (wrong tile count) | skipped |
| fork | passed | skipped (no log) | skipped (no certificate) | skipped |

The replay measures each file independently and preserves those declarations,
including all reasons. Reverse the runs and the sorted report stays identical.
Change `12` to `13` in a temporary copy of `fork.txt` and only its digest
comparison fails. The tests also cover a size-only discrepancy, a missing
file, a symlink and invalid manifests.

## Portable format

Pass a manifest path as the optional argument. [manifest.json](manifest.json)
is a complete example. The v1 profile uses a UTF-8 JSON object with exactly
`format` (`pl13/v1`), `fixture` (boolean) and a nonempty `runs` array.
Duplicate keys and unknown fields are errors. Each run has:

- A unique `id` (lowercase letters, digits, underscores and hyphens, starting
  with a letter or digit), `repository` (owner/repo), `revision` (40 lowercase
  hex digits), a nonempty `toolchain` map from tool names to exact numeric
  `x.y.z` versions, and a nonblank `environment` description.
- Nonempty `artifacts`. Each has a unique sibling `file` within that run
  (lowercase ASCII letters, digits and internal dots, underscores or hyphens),
  unsigned integer `bytes` and raw-file `sha256` (64 lowercase hex digits).
  Use regular files in a stable local directory. No subpaths or symlinks.
- `checks` with all four keys shown in the example. Each has a `status` of
  `passed`, `failed` or `skipped`. The last two require a nonblank `reason`;
  a pass has only a status. Checks belong to the whole run.

Exit 0 means all file sizes and digests matched, even if a reported step failed.
Exit 1 means a file was unavailable or mismatched. Both emit a per-run JSON
report. Exit 2 means invalid input or an unreadable manifest.

## Provenance and limits

The revision labels come from [Crust #930, pinned source baseline](https://github.com/Solizardking/Crust/blob/bc577f871f83f7e7b54c0c74fb2014ababec3f26/docs/percolator-lean-assurance-wave-2.md).
The tool pin describes this synthetic example only. Neither revision was
built. No upstream code, proof, certificate or result was imported.
Source labels are checked for shape only. A matching file cannot authenticate
its origin, establish a Lean theorem, certify a compiler or connect a promise
to deployed bytes. `proof_validity` always stays `not_evaluated`.
Independent review remains necessary.

This standalone [#932](https://github.com/Solizardking/Crust/issues/932)
fixture does not alter the shared evidence schema or catalog. Original files
under [Apache-2.0](../../LICENSES/Apache-2.0.txt). OpenAI Codex assisted with
design, implementation, fixtures, documentation and local testing.
