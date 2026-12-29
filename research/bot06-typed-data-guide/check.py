"""BOT-06 offline check: fictional byte-label exercises, host backends only.

Run from the repository root:
    PYTHONPATH=. python3 -B research/bot06-typed-data-guide/check.py

No network, credentials, funds, transactions, or deployment. Compares the
Crust interpreter and generated Python against an independent reference,
plus compile-time and runtime refusal controls. Deterministic output.
Add --write-receipt to regenerate receipt.json and SHA256SUMS.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

from compiler import interp
from compiler.codegen_py import generate_python
from compiler.errors import CompileError

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / "byte_label.crust").read_text()


def reference(fn, args):
    if fn == "label":
        return tuple(args)
    if fn == "pick":
        return args[0][args[1]]
    if fn == "same":
        return args[0] == args[1]
    if fn == "first":
        return args[0]
    if fn == "last":
        return args[2]
    raise AssertionError(fn)


def main():
    module = interp.load_module(SOURCE)
    generated = {}
    exec(generate_python(module, {}), generated)

    comparisons = 0
    # Exercise 1-4 sweep: every value of the first byte, fixed others.
    for i in range(256):
        record = (i, 0, 255)
        for fn, args in [
            ("label", (i, 0, 255)),
            ("pick", (record, 0)),
            ("pick", (record, 1)),
            ("pick", (record, 2)),
            ("same", (record, record)),
            ("same", (record, (255, 0, i))),
            ("first", (i, 0, 255)),
            ("last", (i, 0, 255)),
        ]:
            expected = reference(fn, args)
            assert interp.call(module, fn, *args) == expected, (fn, args)
            assert generated[fn](*args) == expected, (fn, args)
            comparisons += 2

    # Boundary lengths 1 and 64 (the documented host range).
    boundary = 0
    for n in (1, 64):
        src = (
            f"fn read(a: [u8; {n}], i: u64) -> u64 {{ a[i] }} "
            f"fn same(a: [u8; {n}], b: [u8; {n}]) -> bool {{ a == b }}"
        )
        m = interp.load_module(src)
        env = {}
        exec(generate_python(m, {}), env)
        values = tuple(range(n))
        for i in range(n):
            assert interp.call(m, "read", values, i) == i
            assert env["read"](values, i) == i
            boundary += 2
        assert interp.call(m, "same", values, values) is True
        assert env["same"](values, values) is True
        boundary += 2

    # Compile-time refusals: wrong width, byte literal > 255, bad lengths.
    compile_refusals = {
        "wrong width": "fn f() -> [u8; 3] { [1, 2] }",
        "byte literal 256": "fn f() -> [u8; 2] { [1, 256] }",
        "length 0": "fn f() -> [u8; 0] { [] }",
        "length 65": "fn f(a: [u8; 65]) -> u64 { a[0] }",
    }
    for name, src in compile_refusals.items():
        try:
            interp.load_module(src)
        except CompileError:
            pass
        else:
            raise AssertionError(f"expected CompileError: {name}")

    # Runtime traps on both host backends: byte > 255, index out of bounds.
    traps = 0
    for fn, args in [("label", (256, 0, 1)), ("pick", ((7, 0, 255), 3))]:
        for run in (lambda: interp.call(module, fn, *args),
                    lambda: generated[fn](*args)):
            try:
                run()
            except Exception as exc:  # CrustTrap on both backends
                assert "invalid fixed byte array" in str(exc) or \
                    "byte index out of bounds" in str(exc), exc
                traps += 1
            else:
                raise AssertionError(f"expected trap: {fn} {args}")

    # The exact outputs printed in the README exercises.
    assert interp.call(module, "label", 7, 0, 255) == (7, 0, 255)
    assert interp.call(module, "pick", (7, 0, 255), 2) == 255
    assert interp.call(module, "same", (7, 0, 255), (7, 0, 255)) is True
    assert interp.call(module, "first", 7, 0, 255) == 7
    assert interp.call(module, "last", 7, 0, 255) == 255

    result = {
        "comparisons": comparisons,
        "boundary_comparisons": boundary,
        "compile_refusals": len(compile_refusals),
        "runtime_traps": traps,
    }
    print(f"host comparisons (interpreter + generated Python): {comparisons}")
    print(f"boundary length 1/64 comparisons: {boundary}")
    print(f"compile-time refusals: {len(compile_refusals)}")
    print(f"runtime traps (both backends): {traps}")
    print("BOT-06 offline check: PASS")

    if "--write-receipt" in sys.argv:
        files = ["README.md", "byte_label.crust", "check.py",
                 "test_guide.py"]
        receipt = {
            "schema": "bot06/typed-data-guide/v1",
            "issue": 1038,
            "pins": {
                "host_feature_pr": 1033,
                "host_feature_merge": "1c1123863810c5d9bf85380430d35f7efec25607",
                "sbpf_correspondence_pr": 1036,
                "sbpf_correspondence_merge":
                    "06ecbc76a315c1c45dee950e452594600ba4b461",
            },
            "results": result,
            "backends": ["interpreter", "generated-python"],
            "not_run": [
                "generated Rust host replay (no rustc in this environment)",
                "sBPF program build or VM execution (host guide only; "
                "see #1036 for the instruction-local correspondence)",
                "Lean/model proof (host feature is outside spec grammar)",
                "live Crust Bot session (not required by #1038; no bot "
                "run is claimed)",
                "repo-wide test suite (additive package only)",
            ],
            "file_sha256": {
                name: sha256((HERE / name).read_bytes()).hexdigest()
                for name in files
            },
        }
        (HERE / "receipt.json").write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        sums = files + ["receipt.json"]
        (HERE / "SHA256SUMS").write_text("".join(
            f"{sha256((HERE / name).read_bytes()).hexdigest()}  {name}\n"
            for name in sums))
        print("receipt.json and SHA256SUMS written")


if __name__ == "__main__":
    main()
