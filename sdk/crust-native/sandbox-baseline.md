# Crust Sandbox: first comparison milestone

The goal is a restricted execution path for Crust arithmetic with inspectable
outputs, not a general-purpose Python compatibility layer.

Monty is a restricted Python runtime for AI-written code. Crust is a typed
language with checked arithmetic and separate verification tools. This
milestone reuses Crust's existing first-party tree interpreter on a fixed
synthetic source file. It is explicitly not an isolation boundary or a
replacement for Monty in untrusted-code applications.

## Replay

From the repository root, using Python 3.10+:

```sh
python3 -m compiler check sdk/crust-native/arithmetic.crust
python3 sdk/crust-native/sandbox-baseline.py
```

The runner checks the exact 49-pair boundary corpus, recomputes independently
expected integer results, compares all 98 credit/debit outcomes against the
existing interpreter, and emits deterministic SHA-256 identifiers for the
source, typed IR and fixture bytes. Neither the digest nor a passing replay
constitutes a proof of isolation, arbitrary code correctness, or deployment
authorization. It only reads the committed fixtures and executes the trusted
arithmetic module.

## Fair comparison plan

Use the identical corpus for any future Monty comparison, with explicit
checked-u64 semantics on both sides, including rejected overflow and
underflow cases. Pin source, runtime and dependency revisions. Report cold
initialization, warmed execution and per-case results separately, using
the same hardware, repeated samples and scope. Do not compare a warmed
interpreter against a cold process or compare unrestricted Python integers
against checked u64 operations.

Actual Monty execution and timing are not part of this milestone. A future
general-purpose execution interface needs separate review of its isolation,
resource limits, supported types, refusals and trust boundaries. No external
function dispatch, file/network access, agent runtime, wallet or execution
authorization is added here.

Reference: https://github.com/pydantic/monty
