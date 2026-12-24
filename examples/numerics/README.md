# Crust numerical equivalence research

Inspired by [NoCompiler](https://github.com/nocompiler-dev/NoCompiler) and its [equivalence specification](https://github.com/nocompiler-dev/NoCompiler/blob/main/docs/specification/equivalence.md). No code copied, and no upstream proof or benchmark is attributed to Crust.

Crust's exact program verification remains unchanged, especially for balances, authorization and financial calculations. Approximation is opt-in research for synthetic scientific/numerical computations only. This preview does not rewrite machine code, run arbitrary binaries, or provide a compiler or GPU backend.

Initial canary: `python3 examples/numerics/approx_demo.py`. It demonstrates an explicit domain, exact rational arithmetic, a simple analytical error bound and sampled values. The receipt labels machine verification, floating-point verification and GPU execution as false. The 257 sampled inputs passed in a local run; these samples are not a proof. The analytical argument applies to exact rationals on the stated interval, not a floating-point implementation.

Next research gates: explicit numerical formats and rounding semantics, separate input-domain and error contracts, independent checker review, and actual hardware/runtime measurements on benign toy workloads. Include unsuccessful cases and unsupported behaviors. No AI agent is authorized to rewrite or execute arbitrary binaries. Keep any future host/device claims separate and do not treat real arithmetic bounds as IEEE floating-point guarantees.

The CUDA Rust research fork is a possible future comparison environment; no CUDA integration is claimed.
