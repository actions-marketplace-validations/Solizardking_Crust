"""Original local fixtures and a test-only encoder independent of Crust."""
import hashlib
import json
import struct

from compiler.codegen_py import generate_python
from .decoder import MODULE, SOURCE, Snapshot, check_fixture, decode, native

A = bytes(range(32))
B = bytes(range(32, 64))
C = bytes(range(64, 96))
MAX = (1 << 64) - 1
CASES = {
    "skipped": Snapshot(0, 0, 0, 0, 0, (), (), 40),
    "single": Snapshot(0x0102030405060708, MAX, 0, 0, 0, (MAX,), (A,)),
    "descending": Snapshot(23, 100, 1, 0, 1, (60, 25, 15), (C, A, B)),
    "tied": Snapshot(24, 90, 2, 1, 2, (30, 30, 30), (A, B, C)),
    "padded": Snapshot(25, 100, 0, 0, 0, (80, 20), (B, A), 19),
}


def encode(x):
    head = struct.pack("<QQHHHH", x.epoch, x.total_stake, len(x.stakes),
                       x.supermajority_index, x.ag_slow_index, x.ag_fast_index)
    return (head + struct.pack(f"<{len(x.stakes)}Q", *x.stakes)
            + b"".join(x.addresses) + bytes(x.padding))


def compiled():
    # Only the checked, repository-local function module is compiled.
    namespace = {}
    exec(generate_python(MODULE, {}), namespace)
    return lambda name, *args: namespace[name](*args)


def report():
    result = {"source_sha256_lf": hashlib.sha256(SOURCE.encode()).hexdigest(), "cases": {}}
    backend = compiled()
    for name, expected in CASES.items():
        raw = encode(expected)
        for run in (native, backend):
            actual = decode(raw, run)
            check_fixture(actual)
            if actual != expected or encode(actual) != raw:
                raise ValueError(f"fixture mismatch: {name}")
        result["cases"][name] = {
            "bytes": len(raw), "count": len(expected.stakes),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "both_backends_round_trip": True,
        }
    return result


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
