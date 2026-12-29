# M1: actual fixed-byte-array function types

Refs #1026. The normal function grammar now accepts `[u8; N]` (1–64 bytes), literal construction and indexed reads. Typed AST and JSON IR carry distinct array and indexing nodes. The interpreter and generated Python implement immutable tuples; generated Rust uses fixed-size arrays and checked conversion/indexing. Program/sBPF and spec/Lean targets are deliberately not supported. This is an original fictional label example, not an on-chain codec or protocol implementation. Records, bounded strings, full compiler regressions, independent review, and instruction-target lowering remain open.

From the repository root:

    python3 -B -m compiler check research/native-library-m1/inert_record.crust
    python3 -B -m compiler compile research/native-library-m1/inert_record.crust --target ir-json --out /tmp/m1ir.json
    python3 -B -m compiler compile research/native-library-m1/inert_record.crust --target python --out /tmp/m1gen.py
    python3 -B -m unittest discover -s research/native-library-m1 -v
    PYTHONPATH=. python3 -B research/native-library-m1/host_replay.py

Observed 1,024 ordinary assertions each on the interpreter, generated Python, and generated Rust host executable (rustc 1.100.0); 5 targeted tests and all 17 compiler tests passed. No sBPF executable or formal proof, no complete runtime coverage or production readiness claim. Rust replay requires an existing rustc installation.

Independent source review identified a scalar-string detection compatibility issue; it is corrected by checking typed AST fields, not string literal contents. The fixed-array IR nodes are additive experimental extensions to crust/ir/v1; downstream consumers require separate verification before stable release.
