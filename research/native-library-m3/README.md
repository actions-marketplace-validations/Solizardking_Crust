# M3: actual instruction-local byte-array correspondence

Builds on the merged host feature #1033, parent 1c1123863810c5d9bf85380430d35f7efec25607. Unlike #1034's scalar canary, the fictional label instruction really contains typed ByteArray and ByteIndex AST nodes. The ordinary sBPF backend evaluates each byte once, checks it is in 0..255, stores separate immutable local stack words, and implements indexed reads with finite selection branches. The independent source meaning in verify/program.py evaluates an immutable tuple and selects by index; it does not call codegen. Out-of-range values and indices return the existing arithmetic error. No account ABI changes.

For this exact source, Z3 5.5.0 proved the source-to-compiled-byte correspondence (27 paths, 329 queries) and four written rules on a 592-byte ELF. SHA-256: 12dfb895abae14c9e7d4c73807b3322f4408f79214b8d0ebaf42a3ccd7813b57. The local SDK VM, solders 0.29.0, executed 512 ordinary cases (47–48 CU) and four refusal fixtures, preserving account data on rejection. Two separate runs produced identical receipts (duration excluded). 25 compiler/array tests and 18 existing program language/standalone tests passed. A separate scalar label still proved two rules. This is an actual typed-array program correspondence result, not a Lean model theorem, or a theorem about the compiler for every program.

## Reproduce (pinned installed dependencies)
From the repository root:
```sh
PYTHONPATH=.:sdk/python python3 -m research.native-library-m3.replay > /tmp/m3-receipt.json
cmp research/native-library-m3/receipt.json /tmp/m3-receipt.json
PYTHONPATH=.:sdk/python python3 -m unittest research.native-library-m3.test_typed_instruction -q
```

Scope: instruction-local immutable literal bindings and scalar indexed reads in the ordinary non-optimized sBPF backend only (lengths 1–64; actual proof fixture length 2). Array arguments/account fields, array-producing function calls, records, strings, array equality, standalone/fast/optimized programs and generalized source-to-machine proofs are not supported in this slice. Trusts the existing modeled sBPF semantics, solver, input layout and runtime rollback; no loader or chain assurance. No live accounts, network, signing, deployment, or funds. Local VM uses only test fixtures. Independent execution and hosted CI remain pending.
