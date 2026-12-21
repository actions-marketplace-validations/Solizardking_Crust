"""Crust Verify: proof front ends for generated kernels and sBPF programs.

``verify.artifact`` checks a shipped ELF against an ABI profile.
``verify.cu_report`` is the static ELF disassembly and compute-unit profiler
used by ``crust cu-report``. It does not execute the program.
"""
