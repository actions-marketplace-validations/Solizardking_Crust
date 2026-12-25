"""CC-05: planted arithmetic faults, run from inside one Crust checkout.

usage: python3 planted.py OUT.json     (cwd = checkout; only this process is patched, no file changes)

Each fault changes the interpreter only. GCC stays the reference. For every `smallest` entry the
case is checked again without crust_c.differential: own C file, all three builds.
"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.getcwd())
from crust_c import differential, semantics
from crust_c.frontend import lower_text

real = semantics.Interpreter._binop

def fault(op, when):
    def binop(self, fn, expr, env, depth):
        value = real(self, fn, expr, env, depth)
        return value ^ 1 if expr["op"] == op and when(value) else value
    return binop

FAULTS = {                                  # name: (patch, seed, functions)
    "less_equal_inverted": (fault("le", lambda v: True), 11, 200),
    "minus_above_2_40": (fault("sub", lambda v: v > 1 << 40), 13, 300),
    "right_shift_above_1000": (fault("shr", lambda v: v > 1000), 13, 300),
    "or_multiple_of_8": (fault("or", lambda v: v > 0 and v % 8 == 0), 14, 300),
}

def recheck(small):
    """Values GCC and the unpatched interpreter give for the small case."""
    src, args = small["source"], small["args"]
    ir = lower_text("#include <stdint.h>\n" + src + "\n")
    healthy = semantics.evaluate(ir, "f", args) % (1 << 64)
    lit = lambda v: "INT64_MIN" if v == -(1 << 63) else f"{v}{'ULL' if v >= 0 else 'LL'}"
    text = ("#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n" + src +
            "\nint main(void) { printf(\"%\" PRIu64, (uint64_t)f(" +
            ", ".join(lit(args[n]) for n in sorted(args)) + ")); }\n")
    got = {}
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp, "x.c"); c.write_text(text)
        for name, flags in {"O0": ["-O0"], "O2": ["-O2"], "ubsan": ["-O0", "-fsanitize=undefined",
                            "-fno-sanitize-recover=undefined"]}.items():
            subprocess.run(["gcc", "-std=c11", "-w", *flags, "-o", tmp + "/x", str(c)], check=True)
            run = subprocess.run([tmp + "/x"], capture_output=True, text=True)
            got[name] = run.stdout if not run.returncode and not run.stderr else "stopped"
    return {"healthy_interpreter": str(healthy), "gcc": got,
            "defined_and_real": set(got.values()) == {str(healthy)} and healthy != small["interpreter"]}

report = {}
for name, (patch, seed, functions) in FAULTS.items():
    with mock.patch.object(semantics.Interpreter, "_binop", patch):
        receipt = differential.run(seed=seed, functions=functions, undefined_sample=0)
    fails = receipt["result"]["failures"]
    if not fails:
        sys.exit(f"{name}: planted fault never showed in an output, so this run says nothing")
    report[name] = {"receipt": receipt, "smallest": [
        {"from": f["source"], "from_args": f["args"], "build": f["build"], "smallest": f["smallest"],
         "recheck": recheck(f["smallest"]) if f["smallest"] else None} for f in fails if "smallest" in f]}
    print(name, "failures", receipt["result"]["failure_count"], flush=True)
Path(sys.argv[1]).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
