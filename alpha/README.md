# Crust Alpha: replay-verified linear training

A Crust-owned, offline training/transcript checker. The v0 runner is Python;
this does not add a new theorem-proving kernel or native vector backend.
Its default model is a linear regressor with intercept and 1–16 features,
integer samples and Q10 weights, cyclic sample order, and floor rounding.
Rates, data and order are bound to the run ID. Checkpoint encoding is
canonical little-endian. The verifier starts from zero weights and
checks each segment before a worker can resume. The 80-step fixture produces
a 57-byte checkpoint (receipt separate), with fitted slope 2042/1024 and
intercept 1045/1024. CI pins its final checkpoint digest on both operating systems.

```sh
python3 -m alpha alpha/example.json train --steps 30 --out-dir /tmp/crust-a
python3 -m alpha alpha/example.json --segment /tmp/crust-a/checkpoint.bin /tmp/crust-a/receipt.json train --steps 50 --out-dir /tmp/crust-b
python3 -m alpha alpha/example.json --segment /tmp/crust-a/checkpoint.bin /tmp/crust-a/receipt.json --segment /tmp/crust-b/checkpoint.bin /tmp/crust-b/receipt.json verify
python3 -m unittest tests.test_alpha
lean alpha/Transition.lean
```

The runtime receipt verifies by replay, with the complete public dataset
available. SHA-256 is a content identifier; a hash alone is not evidence of
correct execution, identity, or privacy. Lean 4.36.0 independently checks
the mathematical integer-step model: concatenation/resume equivalence and
soundness of accepted model traces. It does not certify the Python
interpreter, signed bounds checks, checkpoint decoder or executable.
The example ran in separate Linux processes, not on two physical machines.

## Worker handoff and catalog

Serial handoffs are supported: each contributor receives the public data,
ordered chain and parent checkpoint and independently replays it before
continuing. For parallel workers, start a separate synchronous mini-batch
profile. Every worker uses the same parent and produces per-shard gradient
sums and sample counts, not independently updated weights. Bind a frozen,
ordered shard manifest to the round; reject duplicates, missing shards,
and wrong parents before applying one globally rounded update. This is
not implemented in v0.

OnChainAI.fund can list a public, synthetic example with the run ID,
checkpoint/receipt digests, source revision, proof scope and replay command.
Keep private datasets and unreviewed traces out of public artifacts.
Network publication and chain anchoring are not part of this prototype.

## Measured comparison gate

The supplied Boros poster reports 24.80 μs (20 binary64 SGD steps,
32×16 input, 8 outputs) and 17.88 μs (64×64 matrix multiply), on one
Intel i5-14400 thread, median of 18 rounds, proofs disabled. These are
reference claims, not results reproduced here. Q10 integer training
cannot claim a speed win over those binary64 workloads.

For a matched lane, pin the exact Boros revision, fixtures, initialization,
loss normalization, update schedule, compiler flags and floating-point
rounding/FMA policy. Begin with scalar accumulation. For tiles of 1–16
columns, prove each lane equals the scalar left fold in the same product
and addition order, and handle short tails. Check bitwise equality before
timing. Measure kernel time, checkpoint save/load, full independently
checked resume, verification cost and receipt size separately. Add
macOS ARM64 ↔ Linux x64 checkpoint exchange and run negative controls
with changed data, arithmetic, receipts and segment order. No speed
or complete kernel verification claim until those lanes pass.

The reference matrix kernel now supports tiles of 1–16 columns, including
partial tiles, for signed integer matrices up to 64×64. The Lean
`lanes_scalar` theorem checks ordered accumulation independently of lane
count. It is a mathematical model, not evidence for a SIMD executable.

Compare against [the pinned Boros source](https://github.com/Solizardking/boros/tree/8a1a3046e514e5c82c04922dce43e2f266b74713).
Besides linear training, its published scope includes explicit backprop
through ReLU, momentum checkpointing, signed handoff, and the Optdigits
classifier. Match those workloads separately; the first milestone above
does not substitute for them.
