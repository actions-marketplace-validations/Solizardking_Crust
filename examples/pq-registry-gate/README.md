# svm-000003: post-quantum authorization from the registry's own records

**Local only, experimental, unaudited. Do not deploy or fund.**

svm-000001 states a rule: before a cutover slot a request needs both an Ed25519 and a
post-quantum signature, and from the cutover the post-quantum one is enough. Its first gate used
made-up accounts. This one runs the rule against the real registry format and a real signature check.

| Program | What it does | Source |
|-|-|-|
| Registry | Stores a commitment to a wallet's post-quantum keys | The exact bytes on Solana devnet, SHA-256 `b8630c65…518c` ([`registry/`](registry/)) |
| Verifier | Checks an ML-DSA-44 signature and that the key opens the commitment, then writes a verdict | [`verifier/src/lib.rs`](verifier/src/lib.rs) |
| Gate | Reads the verdict, the registry record and the clock, and returns 0 or an error | [`program.crust`](program.crust), compiled by `sbpf-pq-registry-gate` |

## Two choices to know about

**The cutover is a constant in the gate's bytes.** No account, instruction or key can move it.
Changing it means deploying another gate. The value here, slot 1,000,000, is a test value.

**Keys set at or after the cutover do not count.** The registry lets a wallet change its key with an
Ed25519 signature alone. Without this rule, whoever breaks Ed25519 could put in their own
post-quantum key and use it. A test removes the rule and shows exactly that attack succeeding. The
cost: after the cutover, keys cannot be added or rotated for this gate, and a forger can still
delete a record and lock its owner out.

## Results

| Check | Kind | Result |
|-|-|-|
| `crust prove` | Lean, about the model | 8 of 8 obligations, one of them "accepted exactly when…" |
| `verify/pq_registry_gate.py` | Z3, about the gate's bytes | 18 paths; no input disagrees with the source or a hand-written rule |
| `native/pq_registry_gate.py` | Executed in LiteSVM | 44 cases, all as expected |
| Cost | Measured | Gate at most 352 CU. Verifier at most 1,346,816 CU over 10,000 random keys, 96% of a transaction's limit |

The verifier needs a transaction to itself, and six small ones before it to upload the key and
signature.

| Exit | Meaning |
|-|-|
| 0 | authorized |
| 1 | wrong number, size or kind of accounts or data |
| 6100 | no genuine verdict or record, or Ed25519 missing before the cutover |
| 6101 | the verdict is for another intent |
| 6102 | the record belongs to another wallet |
| 6103 | the verified key is not the registered one |
| 6104 | the intent's last slot has passed |
| 6105 | the key was set at or after the cutover |

## What it does not show

- That the ML-DSA code is right. It is the `solana-ml-dsa` 0.1.0 crate, which is not independently audited. It was not run against the NIST vectors here.
- Protection against replay. A verdict works until its last slot; the caller must consume the nonce.
- That the caller asked the right question. It must compute the intent digest from the action it performs, never accept one.
- A post-quantum wallet. Fees and transactions are still signed with Ed25519.

## Run it

```sh
python3 scripts/pq_registry_gate_tools.py        # pinned Solana tools, Linux x86-64
pip install -r requirements-pq.txt z3-solver==5.5.0 solders==0.29.0
examples/pq-registry-gate/check.sh               # also needs Lean 4.36.0
```

[Evidence record](../../evidence/records/pq-registry-gate.json) ·
[Questions for a reviewer](../../docs/pq-stack-review.md)
