"""Cross-check the Rust library, Crust interpreter and Crust Python backend."""
import hashlib
import subprocess
from collections import Counter

from compiler.interp import CrustTrap, call
from geometry import SHAPES
from pixels import MODES

SCALARS = ("min_shift", "count_transitions")
THRESHOLDS = ("threshold_mut", "threshold")
GEOMETRY = ("rotate90", "rotate270", "rotate180_mut", "rotate180",
            "flip_horizontal_mut", "flip_horizontal", "flip_vertical_mut", "flip_vertical")
ALL = SCALARS + THRESHOLDS + GEOMETRY


def patterns(n):
    # Distinct lanes, saturated and alternating bytes and one-hot basis images.
    candidates = [0, 256**n - 1, int.from_bytes(bytes(range(1, n + 1)), "little"),
                  int.from_bytes(bytes([0, 255] * 4)[:n], "little")]
    candidates.extend(255 * 256**i for i in range(n))
    return sorted(set(candidates))


def cases():
    for name in SCALARS:
        for b in range(256):
            yield name, (b,)
    for name in GEOMETRY:
        for w, h in SHAPES:
            for raw in patterns(w * h):
                yield name, (raw, w, h)
    for name in THRESHOLDS:
        for mode in range(len(MODES)):
            # Exhaust every possible sample/cutoff pair in eight-byte batches.
            for cutoff in range(256):
                for base in range(0, 256, 8):
                    raw = int.from_bytes(bytes(range(base, base + 8)), "little")
                    yield name, (raw, 8, cutoff, mode)
            for n in range(9):
                for raw in patterns(n):
                    for cutoff in (0, 1, 127, 254, 255):
                        yield name, (raw, n, cutoff, mode)


def invalid():
    for name in SCALARS:
        yield name, (256,)
    for name in GEOMETRY:
        for args in [(0, 3, 3), (0, 9, 0), (0, 0, 9), (1, 0, 1), (256, 1, 1)]:
            yield name, args
    for name in THRESHOLDS:
        for args in [(0, 9, 0, 0), (1, 0, 0, 0), (256, 1, 0, 0),
                     (0, 1, 256, 0), (0, 1, 0, len(MODES))]:
            yield name, args


def compare(oracle, module, backend):
    requests = "".join(f"{name} {' '.join(map(str, args))}\n" for name, args in cases()).encode()
    answers = subprocess.run([str(oracle)], input=requests, check=True, stdout=subprocess.PIPE).stdout
    counts = Counter()
    for (name, args), row in zip(cases(), answers.splitlines(), strict=True):
        rust = tuple(map(int, row.split()))
        interpreted = call(module, name, *args)
        compiled = backend[name](*args)
        dims_i = dims_c = 0
        if name in GEOMETRY:
            dims_i = call(module, name + "_shape", *args[1:])
            dims_c = backend[name + "_shape"](*args[1:])
        if rust != (interpreted, dims_i) or rust != (compiled, dims_c):
            raise AssertionError((name, args, rust, (interpreted, dims_i), (compiled, dims_c)))
        counts[name] += 1

    trapped = Counter()
    for name, args in invalid():
        for invoke, trap in ((lambda: call(module, name, *args), CrustTrap),
                             (lambda: backend[name](*args), backend["CrustTrap"])):
            try:
                invoke()
            except trap:
                continue
            raise AssertionError(("invalid ABI accepted", name, args))
        trapped[name] += 1
    if set(counts) != set(ALL):
        raise AssertionError("incomplete differential suite")
    return dict(matched=dict(counts), total=counts.total(), mismatches=0,
                abi_traps=dict(trapped), trap_total=trapped.total(),
                input_sha256=hashlib.sha256(requests).hexdigest(),
                rust_output_sha256=hashlib.sha256(answers).hexdigest())
