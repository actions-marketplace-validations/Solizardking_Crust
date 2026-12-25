"""Send calls recorded on the official Clarity VM to Crust's compiled counter, and compare every step.

    python3 compare_traces.py trace.json [trace.json ...]     run from a Crust checkout, with PYTHONPATH=.

Each step must match twice: Clarity against the rule written below, and Crust against Clarity.
Crust's amounts are 64-bit, so a larger one cannot be sent to it. Those calls are counted apart.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

from compiler.program_sbpf import compile_program
from tests.test_program import RealVm
from verify.program import prove_program

SOURCE = Path("examples/programs/piggy_bank.crust")
CONTRACT = Path(__file__).with_name("capped-counter.clar")
U64_MAX = 2**64 - 1
CAP = 100


def rule(saved, amount):
    """What a call should do: (accepted, saved afterwards). `step` in CappedCounter.lean is the same rule."""
    ok = amount <= U64_MAX and saved + amount <= CAP
    return ok, saved + amount if ok else saved


class Crust:
    """The compiled program in LiteSVM, with one open account."""
    def __init__(self, build):
        self.vm = RealVm(build.elf)
        self.tags = {i.name: struct.pack("<Q", i.tag) for i in build.program.instructions}
        self.account = {"key": b"c" * 32, "data": bytes(build.program.accounts["Piggy"].size), "owner": RealVm.ID,
                        "signer": True, "writable": True, "lamports": 10**9, "fixed": False}
        if not self.send("open", CAP):
            raise SystemExit("could not open the counter")
        self.account["signer"] = False

    def send(self, name, amount):
        code, state = self.vm.send([self.account], self.tags[name] + struct.pack("<Q", amount))
        self.account["data"] = state[0][0]
        return code == 0

    def saved(self):
        return struct.unpack_from("<Q", self.account["data"], 16)[0]


def compare(build, traces):
    counts = {"calls": 0, "accepted": 0, "refused": 0, "sent_to_crust": 0, "above_64_bits": 0}
    rows = []
    for number, trace in enumerate(traces):
        counters, saved = {}, {}
        for step in trace["steps"]:
            if step["kind"] != "call":
                continue
            name, amount = step["contract"], int(step["args"][0][1:])
            before = saved.get(name, 0)
            ok, after = rule(before, amount)
            seen = step["result"] == "(ok true)", int(step["observe"]["vars"][name]["saved"][1:])
            where = f"trace {number}, {name.split('.')[1]}, saved {before}, amount {amount}"
            if seen != (ok, after) or (not ok and step["result"] != "(err u1)"):
                raise SystemExit(f"Clarity differs from the rule: {where}: {step['result']}, {seen[1]}")
            if amount <= U64_MAX:
                crust = counters.setdefault(name, None) or Crust(build)
                counters[name] = crust
                got = crust.send("save", amount), crust.saved()
                if got != seen:
                    raise SystemExit(f"Crust differs from Clarity: {where}: Crust {got}, Clarity {seen}")
                counts["sent_to_crust"] += 1
            else:
                counts["above_64_bits"] += 1
            counts["calls"] += 1
            counts["accepted" if ok else "refused"] += 1
            saved[name] = after
            rows.append([number, name.split(".")[1], str(amount), ok, after])
    return counts, rows


def main():
    traces = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]
    if not traces:
        raise SystemExit(__doc__)
    source = SOURCE.read_text(encoding="utf-8")
    build, proof = compile_program(source), prove_program(source)
    if proof["status"] != "proved" or proof["bytes"]["status"] != "proved":
        raise SystemExit("the Crust program is not proved")
    counts, rows = compare(build, traces)
    print(json.dumps({
        "schema": "crust/clarity-counter-comparison/v1",
        **counts, "mismatches": 0, "seeds": [t["seed"] for t in traces], "epoch": sorted({t["epoch"] for t in traces}),
        # The traces also hold clock times, so only the calls and their outcomes are hashed.
        "outcomes_sha256": hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
        "contract_sha256": hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
        "crust": {"source_sha256": proof["source_sha256"], "elf_sha256": proof["elf_sha256"], "elf_bytes": proof["elf_bytes"],
                  "bytes_proof": proof["bytes"], "rules_proved": [f"{r['instruction']}: {r['rule']}" for r in proof["rules"]],
                  "toolchain": proof["toolchain"]}}, indent=2))


if __name__ == "__main__":
    main()
