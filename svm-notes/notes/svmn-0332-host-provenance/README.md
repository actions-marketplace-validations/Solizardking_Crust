# SVMN-0332: Can identical host objects come from different source bytes?

**Status** · Linux/GCC reproduced the qualitative result. Independent replay of the exact macOS receipt is still pending.

**Scope** · [SVMN-B01, issue #332](https://github.com/Solizardking/Crust/issues/332), host objects only.

## Claim and scope

Yes, for this fixture. Using Apple clang on arm64 macOS, I appended one
comment to a 253-byte C file. The source grew to 297 bytes. The compiler
produced the same 400 object bytes in each case. A reviewer who only kept the object would lose that distinction.

This is a build observation. It says nothing about the correctness of the
arithmetic, the compiler or an executable on a VM.

## Model and assumptions

[cartons.c](cartons.c) takes a host C `unsigned` item count in
`[0, UINT_MAX]` and uses unsigned division and remainder by six for full
cartons and loose items. The corpus consists of files. The experiment
only compiles them, without linking, executing or sampling input counts.

[replay.py](replay.py) starts a fresh compiler process in a separate empty
directory for each row. Each sees the same relative names `cartons.c` and
`cartons.o`, the fixed arguments in the receipt, a process umask of 022
and a small environment (`LC_ALL=C`, `TZ=UTC`, `SOURCE_DATE_EPOCH=0`,
`PATH=os.defpath`). Debug info is off. There are no headers or paths in
the source. No source or object bytes are stripped or rewritten. The
comment variant appends the ASCII bytes below with one trailing LF.

```c
/* Same cartons, different source bytes. */
```

The trusted inputs include the checkout, Python, the selected compiler,
its dependencies and the host. The compiler digest covers its resolved
executable. A matching digest alone does not identify every dependency.

## Reproduction

The [evidence record](EVIDENCE.json) follows the repository's
`crust/svm-note-evidence/v1` template. The first commit pins the three
inputs. The second adds the observations, avoiding a self-reference.
From the repository root at the PR head, with the input commit available,
run the following in one shell.

```sh
cd svm-notes/notes/svmn-0332-host-provenance
pin=fdb778de1e2d1905089df0dc237ad356e0ca0c80
git diff --exit-code "$pin" -- cartons.c replay.py test_replay.py
python3.13 -B -m unittest -v test_replay
python3.13 -IB replay.py --archive
```

The first check compares the pinned files with the checkout. Archive mode
checks the four listed file digests, parses the receipt, binds both source
variants and compares the revision labels. It cannot establish that the
objects existed. For that, rebuild. The recorded run used CPython 3.13.18,
Apple clang 21.0.0 (clang-2100.1.1.101), target `arm64-apple-darwin25.4.0`.

```sh
scratch="$(mktemp -d)"
compiler="$(xcrun --find clang)"
python3.13 -IB replay.py --cc "$compiler"
python3.13 -IB replay.py --cc "$compiler" --capture "$pin" > "$scratch/local.json"
cmp receipt.json "$scratch/local.json"
```

On another host, use a trusted compatible C compiler, for example GCC on Linux.
It checks the archive, tests repeatability on that host and reports whether
the comment changed the object. Exact agreement with the archived compiler
and object digests is a separate test. A different result for the comment
is a valid observation to report.

```sh
python3 -IB replay.py --local --cc gcc
```

Python 3.9+ and the standard library suffice. No network access, wallets,
deployment, signing or VM are needed. The compiler writes temporary
objects which are compared directly and discarded. To share a differing
run, capture it to a new file and attach its stderr and exit status.
`--capture` uses the supplied commit label, so check the pin first.

### Receipt format

[receipt.json](receipt.json) uses the versioned `crust/host-object-receipt/v1`
format. The reader in [replay.py](replay.py) defines its closed field sets.

| Field | Required meaning |
| --- | --- |
| `schema` | Exact version string above |
| `source_commit` | 40 lowercase hex digits identifying the input commit |
| `toolchain` | Compiler executable SHA-256, version line, target triple and ordered argument list |
| `builds.first`, `builds.repeat`, `builds.comment` | Each has a `source` and an `object` with byte count and lowercase SHA-256 over the raw bytes |

A UTF-8 JSON reader checks field pairs before forming a dictionary at
**every** depth. Keys are compared after decoding escapes. Even equal
duplicate values are ambiguous and rejected. Unknown or missing receipt
fields, non-integer numeric tokens, non-finite values and boolean sizes
are rejected. Object member order is irrelevant when parsing. The archived
JSON file's own digest also fixes the spelling and layout of its bytes.
The reader runs no commands from either JSON file.

## Results

The table and digests describe the author's Apple clang run only.

| Build | Source bytes | Source SHA-256 prefix | Object bytes | Object SHA-256 prefix | Byte comparison with first object |
| --- | ---: | --- | ---: | --- | --- |
| First | 253 | `1de9158160f2` | 400 | `af25c23b54b9` | Reference |
| Repeat | 253 | `1de9158160f2` | 400 | `af25c23b54b9` | Equal |
| Comment | 297 | `20ff529270ca` | 400 | `af25c23b54b9` | Equal |

Full digests are in the receipt. All nine reader tests passed. The tests
include a nested duplicate written with a Unicode escape, a changed source
paired with an unchanged object, and a synthetic unequal object which
remains representable as evidence. A well-formed receipt can describe a
failed comparison.

An unequal repeat or an exact replay mismatch returns 1. Malformed
receipts, tool errors and timeouts return 2. No failed builds were observed
in the recorded run. No executable checks, formal proofs, or on-chain
claims were attempted.

## Independent review

The [review report](https://github.com/Solizardking/Crust/pull/356#issuecomment-8043407701)
covers the originally submitted revision
[`6ca00eca`](https://github.com/Solizardking/Crust/commit/6ca00eca0084f392d5071da968d0ccdee07bc007).
The three inputs and `receipt.json` are unchanged since that revision.

| Check | Independent evidence | Limit |
| --- | --- | --- |
| Four file digests, nine reader tests, archive validation | All matched or passed | Archive validation reads the saved object metadata without rebuilding the objects. |
| Comment-only change on Linux/GCC | Distinct source bytes produced equal object bytes within that build environment. | The comparison is between the Linux objects. It establishes no equality with the macOS object, its size or its digest. |
| Exact Apple clang 21.0.0 replay on arm64 macOS | Pending | Only the author has reported matching the recorded toolchain and all three build records. |

The Linux/GCC report supplies no exact compiler version, target triple or
object digests. Its scope is the observed relationship between source and
object bytes. The `reproduction` counts in [EVIDENCE.json](EVIDENCE.json)
remain the author's local test counts.

For an independent exact replay, use the pinned inputs and the macOS
commands above. Please record the compiler identity and target, the result
of the default check **without** `--local`, and the exit status of `cmp`.
If toolchain identity differs, report that difference separately. Overall
review and maintainer acceptance remain pending.

**AI disclosure** · AI tools assisted with the design, implementation,
testing and writing. The recorded counts and digests come from local runs.
