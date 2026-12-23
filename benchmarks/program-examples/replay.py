#!/usr/bin/env python3
"""Two Crust programs beside Rust that the Solana Foundation publishes, in one local VM.

    python3 benchmarks/program-examples/replay.py BUILD_DIR [--out PATH]

BUILD_DIR holds one folder per rival with its .so inside; build.sh makes it. Every program gets the same 200
inputs, and the effect is checked each time. Local only: no network, key or deployment.
"""
import argparse
import hashlib
import json
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from compiler.program_sbpf import compile_program  # noqa: E402
from native.launchpad_replay import Vm, seed  # noqa: E402

HERE = Path(__file__).resolve().parent
COMMIT = "5848801eaa95a325ea8950054644a2d25eb2064b"
ANCHOR = lambda name: hashlib.sha256(name.encode()).digest()[:8]
# program -> how its instruction starts, and what its account data starts with
COUNTERS = {"crust": (ANCHOR("global:increment"), ANCHOR("account:Counter")),
            "pinocchio": (b"\0", b""), "pinocchio, logs removed": (b"\0", b""),
            "native Rust": (b"\0", b""), "native Rust, logs removed": (b"\0", b""),
            "Anchor": (ANCHOR("global:increment"), ANCHOR("account:Counter")),
            "Anchor, logs removed": (ANCHOR("global:increment"), ANCHOR("account:Counter"))}
TRANSFERS = {"crust": ANCHOR("global:transfer_sol_with_cpi"), "assembly": b"", "pinocchio": b"\0", "native Rust": b"\0",
             "Anchor": ANCHOR("global:transfer_sol_with_cpi"), "Anchor, logs removed": ANCHOR("global:transfer_sol_with_cpi")}
SHORT = {"assembly": "asm", "pinocchio": "pino", "native Rust": "native", "Anchor": "anchor"}
FIXED = {"counter": {"Anchor": "BmDHboaj1kBUoinJKKSRqKfMeRKJqQqEbUj1VgzeQe4A"},
         "transfer": {"Anchor": "4fQVnLWKKKYxtxgGn7Haw8v2g2Hzbu8K61JvWKvqAi7W"}}


def load(folder, which, name):
    if name == "crust":
        source = HERE / ("counter.crust" if which == "counter" else "transfer_sol.crust")
        return compile_program(source.read_text(encoding="utf-8")).elf
    base, _, quiet = name.partition(", ")
    path = Path(folder) / f"{which[0]}-{SHORT[base]}{'-nolog' if quiet else ''}"
    found = sorted(path.glob("*.so"))
    return found[0].read_bytes() if found else None


def address(which, name):
    """Anchor programs only answer at the address they declare."""
    from solders.pubkey import Pubkey
    fixed = FIXED[which].get(name.partition(", ")[0])
    return bytes(Pubkey.from_string(fixed)) if fixed else seed(name)


def measure(folder, which, names, once):
    rows = {}
    for name in names:
        elf = load(folder, which, name)
        if elf is None:
            print(f"skipped {which}: {name} was not built", file=sys.stderr)
            continue
        vm = Vm({})
        program, rng = address(which, name), random.Random(1)
        vm.vm.add_program(vm.pk(program), elf)
        vm.put(bytes(vm.trader.pubkey()), b"", bytes(32), 10**15)
        units = [once(vm, program, name, rng) for _ in range(200)]
        rows[name] = {"mean_cu": round(sum(units) / len(units), 1), "worst_cu": max(units), "elf_bytes": len(elf),
                      "elf_sha256": hashlib.sha256(elf).hexdigest()}
    return rows


def count(vm, program, name, rng):
    start, tag = COUNTERS[name]
    value = rng.randrange(1 << 63)
    vm.put(seed("counter"), tag + struct.pack("<Q", value), program, 10**9)
    code, units = vm.send([vm.ix(program, start, (seed("counter"), False, True))])
    if code or struct.unpack("<Q", vm.get(seed("counter"))[0][-8:])[0] != value + 1:
        raise SystemExit(f"{name}: wrong result {code}")
    return units


def pay(vm, program, name, rng):
    amount, to = rng.randrange(1, 10**9), seed("recipient")
    vm.put(to, b"", bytes(32), 10**9)
    code, units = vm.send([vm.ix(program, TRANSFERS[name] + struct.pack("<Q", amount), (vm.trader.pubkey(), True, True),
                                 (to, False, True), (bytes(32), False, False))], [vm.trader])
    if code or vm.get(to)[1] != 10**9 + amount:
        raise SystemExit(f"{name}: wrong result {code}")
    return units


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("builds")
    ap.add_argument("--out")
    args = ap.parse_args()
    out = {"schema": "crust/program-examples/v1", "rivals": f"solana-developers/program-examples@{COMMIT}", "network": "local",
           "inputs": 200, "counter": measure(args.builds, "counter", COUNTERS, count),
           "transfer_sol": measure(args.builds, "transfer", TRANSFERS, pay)}
    text = json.dumps(out, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
