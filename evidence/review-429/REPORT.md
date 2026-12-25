# CC-05: reproducibility review of the Crust-C shrinker (PR #429)

Slot CC-05 of [#430](https://github.com/Solizardking/Crust/issues/430), 25 December 2026, by @kevkaseeker-source.

**Result:** PR #429 does what it says on the inputs below. Passing receipts did not change, the original failures are
kept, and repeated runs gave the same files byte for byte. I found no error that needs a fix.

## Revisions and tools

| | |
|---|---|
| Before | `373455dd750d6745915f0598d7526682196a07d6` |
| PR head | `ddb337b64935135c2d745f0d2cd21b38a88149d8` |
| Merged as | `df964dacd6ab686ef6ba9665e2cba0a166eac707`, its four files are identical to the PR head |
| Host | Ubuntu 24.04.3 on WSL2, x86_64, glibc 2.39 |
| Tools | GCC 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.2), Python 3.12.3, Lean 4.36.0 |

This replays the passing receipts, the planted faults and the Crust-C tests on one machine (about 3 minutes on
12 threads). `baseline.sh`, the missing-GCC check and the second machine were separate runs.

```bash
CRUST_LEAN=/path/to/lean evidence/review-429/replay.sh /tmp/cc05
```

Only the clone uses the network. Each check runs in a namespace without network interfaces.

## Passing receipts are unchanged

Each seed ran three times: on the old code, and on the PR head in two separate clones. Python's hash seed was
different each time. All three files are byte-identical.

| Seed | Functions | Defined cases | Undefined cases | SHA-256 |
|---|---|---|---|---|
| 1 | 1,500 | 7,089 | 1,928 | `8068152b71580b5d9a69a8969fb68630e906a8993e753aaa64be24d6b11c773e` |
| 2 | 400 | 1,944 | 473 | `2845e5ff796c1716b938ba97b0313e0dc80a90a2e9bc8fcb875f542b73862d53` |
| 42 | 400 | 1,959 | 458 | `15848a488c4ae11a266fe2b35cf48718293dbf9be39ea59b4738c40a849e9ddb` |
| 430 | 1,500 | 7,224 | 1,793 | `41d5f6ecb08342733db4df030917434b6f4f788dddc44e36a9eb991faaa729b6` |
| 20261225 | 1,500 | 7,043 | 1,974 | `dc82245e45c2e44b877cc3bb9be380bc452cea2928beac98c964731b3b040c42` |

**Second machine:** Seeds 430 and 20261225 were also run on Debian, x86_64, with GCC 14.2.0 and Python 3.13.5, again on
the old code and in two clones of the PR head. The three files per seed are byte-identical there too. Compared with mine,
only the recorded GCC version differs: with that one field changed, my files have the same hashes as the ones from there
(`f02314cfe4fc816021a658e4d7d8616f08b9bda4575d3ceb0924fc9c655134ba` and
`d0262643349cf6345f58693edab7aeb0dbb9297a71c814409703cc724dfad35a`). The 47 tests ran there without a failure, but 12 were
skipped because Lean was missing.

## Failing cases are kept and shrunk the same way

`planted.py` makes the interpreter wrong in one operator at a time. GCC stays the reference. No checkout file changes.

| Planted fault (result xor 1) | Seed | Failures | Example of `smallest` |
|---|---|---|---|
| every `<=` | 11 | 108 | `return 0 <= 0;` |
| `-` above 2^40 | 13 | 39 | `return a - 0;` with a = 1099511627777 |
| `>>` above 1,000 | 13 | 51 | `return a >> 0;` with a = 1001 |
| `\|` on multiples of 8 | 14 | 15 | `return 0 \| a;` with a = 8 |

- Without the `smallest` field, the receipts equal those of the old code.
- Two clones with different hash seeds gave the same file (`results.json`,
  SHA-256 `b4bda72a699858ecc3af4f7dda4dfa7465aeffb80482f0c1d5817c2f008ead31`).
- All 11 small cases are real. I compiled each one in a separate C file: GCC at -O0, -O2 and with UBSan agrees with the
  correct interpreter, and the faulty one differs.

## Tests, including Lean

| | Tests | Skipped |
|---|---|---|
| Before | 42 passed | 0 |
| PR head, two clones | 47 passed | 0 |

`fixtures/crust-c/baseline.sh` also passes on all three checkouts: 6 obligations proved, 3 wrong kernels refuted, and no
verdict without Lean. Without GCC, the differential stops with exit code 3 and writes no receipt.

## Limits

- **Small, not smallest.** One case stops at a = 168, although a = 8 fails too. From 168 the search only offers -3 to 3
  and 84, 126, 147, 158, 163, 166 and 167. The only multiple of 8 there is 0, which the planted fault leaves alone. The
  docs already say the result is not always the smallest.
- All 11 small cases come from the -O0 build, because its failures are listed first. The -O2 and UBSan paths of the
  shrinker were run only by the PR's own tests.
- The planted faults ran on one host only. Both hosts are x86_64 with GCC, and all inputs are generated integer
  functions. This is testing, not a proof about GCC or machine code.
- Not run: the rest of the repository's tests, compilers other than GCC, other processors.

## Deviations

- My first version of `planted.py` used the wrong operator names, so no fault took effect. A later seed hid one fault
  from every output. The script now stops if a planted fault causes no failure. The results above are from the fixed version.
- @0sumTX posted a [review](https://github.com/Solizardking/Crust/issues/430) of the same PR on ARM without the Lean
  tests. I read it before my runs. Seeds 1, 2 and 42 are the same as there; the script, faults and results here are my own.

AI-assisted: Claude wrote the scripts and this report and ran the checks. Grok checked the report against the scripts and
results, and a Grok agent did the runs on the second machine.
