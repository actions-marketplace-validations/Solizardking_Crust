# BS-01 · Read-only epoch snapshot layout

[Issue #949](https://github.com/Solizardking/Crust/issues/949) asks whether
a decoder can recover the documented fields from original, fictional bytes.
Start with the 64-byte single-entry case. Its epoch bytes are 08 07 06 05
04 03 02 01, its weight is the largest u64, and its address is the byte
sequence 00 through 1f. Both evaluators must recover those values and
the test encoder must reproduce all 64 bytes.

## Reproduce offline

Run from the repository root with Python 3.10+ and the standard library.
Recorded locally with CPython 3.12.10 on Windows.

    python -m compiler check research/bs01/snapshot.crust
    python -m unittest -v research.bs01.test_snapshot
    python -m research.bs01.replay

The first command checks the native module. The tests compare the replay
against [receipt.json](receipt.json). The last command prints sorted JSON
with the LF-normalized Crust source SHA-256, raw fixture SHA-256 values,
lengths and round-trip results. No downloads, account files or credentials.

## Pinned references

- [Blueshift Epoch Stakes README, a14dd59be23ca8c1610836f0a4c4910ffab7b1e6](https://github.com/blueshift-gg/epoch-stakes-program/blob/a14dd59be23ca8c1610836f0a4c4910ffab7b1e6/README.md#account-layout)
  is the layout specification. No upstream code or account bytes were copied.
- [Crust M0, PR #948 head b5e8bbe0abae3a8706acc1e65eb81169ce406ffd](https://github.com/Solizardking/Crust/blob/b5e8bbe0abae3a8706acc1e65eb81169ce406ffd/research/epoch-weights/README.md)
  provides context only. Its weight model is not the wire format.
- [Crust compiler and interpreter base 057b134e656a28384d29345cb352e1174ee8c093](https://github.com/Solizardking/Crust/tree/057b134e656a28384d29345cb352e1174ee8c093/compiler).

## Layout

Offsets are zero-based. There is no discriminator. All integers are unsigned
little-endian. The two arrays are separate and paired by position.

| Offset | Bytes | Meaning |
| ---: | ---: | --- |
| 0 | 8 | epoch |
| 8 | 8 | total_stake |
| 16 | 2 | count n |
| 18 | 2 | supermajority_index, first cumulative weight strictly above two thirds |
| 20 | 2 | ag_slow_index, first reaching 60% |
| 22 | 2 | ag_fast_index, first reaching 80% |
| 24 | 8n | descending stakes |
| 24 + 8n | 32n | opaque addresses, ascending byte order for tied weights |
| 24 + 40n | remaining capacity | zero bytes |

The skipped previous-epoch fixture is entirely zeroed. Count zero alone
does not establish why an account is empty.

## Evidence and limits

The Crust module decodes integer bytes and calculates checked offsets.
The Python host supplies immutable bytes, checks length before iteration,
rejects nonzero padding and returns tuples. The test harness builds
fixtures with Python struct, runs the Crust interpreter and generated
Python backend, compares every field to its expected value and re-encodes
only in tests. A separate literal byte vector guards against mistakes
shared with the encoder.

| Case | n | Total bytes | Zero padding | Both evaluators |
| --- | ---: | ---: | ---: | --- |
| skipped | 0 | 64 | 40 | exact |
| single | 1 | 64 | 0 | exact |
| descending | 3 | 144 | 0 | exact |
| tied | 3 | 144 | 0 | exact |
| padded | 2 | 123 | 19 | exact |

The optional fixture checks cover totals, nonzero stakes, distinct
addresses, ordering and the skipped example. The decoder preserves all
three index fields verbatim. It does not recompute thresholds or attest
that values are valid on a network. Arbitrary byte vectors used to test
integer widths and maximum count are structural tests only.

Tests cover every truncation of the descending case, oversized declared
count, each padding position, and a 65,535-entry generated-backend
round trip. A successful round trip establishes agreement for these
fixtures only. No ownership, PDA, runtime stake or consensus validation,
upstream program execution, RPC, real accounts, transaction signing,
deployment or on-chain publishing. Independent educational work with
no upstream affiliation or endorsement.

## AI disclosure

OpenAI Codex assisted with implementation, fixtures, documentation and
testing. A separate Codex reviewer checked the code and fixture results.
That review was AI-assisted. Human maintainer review is requested.
