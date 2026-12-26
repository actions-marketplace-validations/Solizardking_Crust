"""CL-04: compare a Crust port of Agave's commission split with the pinned Rust original.

    python3 evidence/cl04-host-arithmetic/run.py check      # writes correctness.json
    python3 evidence/cl04-host-arithmetic/run.py bench      # writes benchmark.json

Needs Python 3.10+ and rustc. Everything is local: no network, no keys, synthetic numbers only.
"""
import argparse
import hashlib
import json
import multiprocessing
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compiler.codegen_py import generate_python  # noqa: E402
from compiler.codegen_rust import generate_rust  # noqa: E402
from compiler.errors import CompileError  # noqa: E402
from compiler.interp import CrustTrap, call, load_module  # noqa: E402

SEED = 20261225
U64_MAX = (1 << 64) - 1
AMOUNTS = [0, 1, 9_999, 10_000, 10_001, (1 << 32) - 1, 1 << 32, (1 << 32) + 1, (1 << 63) - 1, 1 << 63,
           U64_MAX // 10_000 * 10_000 - 1, U64_MAX // 10_000 * 10_000, U64_MAX - 1, U64_MAX]
CHOSEN_BPS = [0, 1, 2, 99, 100, 1_234, 3_333, 5_000, 6_667, 9_900, 9_999, 10_000, 10_001, 65_535]
CONTROLS = ["floors_both", "remainder_to_stakers", "no_clamp"]
RUSTC = ["rustc", "--edition", "2021", "-C", "opt-level=3", "-C", "codegen-units=1"]
PORT = (HERE / "commission_split.crust").read_text(encoding="utf-8")


def groups():
    rng = random.Random(SEED)
    return {
        "every commission from 0 to 10001 and 65535, each with 14 amounts":
            [(b, a) for b in [*range(10_002), 65_535] for a in AMOUNTS],
        "every amount from 0 to 20000, each with 14 commissions":
            [(b, a) for b in CHOSEN_BPS for a in range(20_001)],
        "every other u16 commission, one seeded amount each":
            [(b, rng.randrange(U64_MAX + 1)) for b in range(10_002, 65_535)],
        "seeded pairs, commission 0 to 10000, amount of a random bit length":
            [(rng.randrange(10_001), rng.getrandbits(rng.randrange(1, 65))) for _ in range(200_000)],
    }


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def write_cases(path, cases):
    path.write_text("".join(f"{b} {a}\n" for b, a in cases), encoding="ascii", newline="\n")


def build(folder):
    """Generate Rust from every Crust file, copy the reference and compile one host program."""
    (folder / "port.rs").write_text(generate_rust(PORT), encoding="utf-8", newline="\n")
    for name in CONTROLS:
        source = (HERE / "controls" / f"{name}.crust").read_text(encoding="utf-8")
        (folder / f"{name}.rs").write_text(generate_rust(source), encoding="utf-8", newline="\n")
    for name in ("host.rs", "reference.rs"):
        (folder / name).write_bytes((HERE / name).read_bytes())
    subprocess.run([*RUSTC, "-A", "dead_code", "-o", "host", "host.rs"], cwd=folder, check=True)
    return folder / "host"


def line(voter, staker, split):
    return f"{voter} {staker} {int(split)}"


def interpreted(cases):
    """The outputs of the reference interpreter and of the generated Python, for one slice of the cases."""
    module, python = load_module(PORT), {}
    exec(generate_python(module, {}), python)
    out = {"interpreter": [], "python": [], "interpreter_muldiv": [], "python_muldiv": []}
    for bps, on in cases:
        for suffix in ("", "_muldiv"):
            voter, staker = "voter_part" + suffix, "staker_part" + suffix
            for name, run in (("interpreter", lambda f, *a: call(module, f, *a)), ("python", lambda f, *a: python[f](*a))):
                try:
                    out[name + suffix].append(line(run(voter, bps, on), run(staker, bps, on), run("was_split", bps)))
                except (CrustTrap, python["CrustTrap"]):
                    out[name + suffix].append("trap")
    return out


def compare(cases, want, got):
    wrong = [i for i, (w, g) in enumerate(zip(want, got, strict=True)) if w != g]
    result = {"cases": len(want), "mismatches": len(wrong)}
    if wrong:
        i = wrong[0]
        result["first"] = {"commission_bps": cases[i][0], "amount": cases[i][1], "reference": want[i], "got": got[i]}
    return result


def unsupported():
    """The exact refusal for each construct of the original that host Crust does not have."""
    found = {}
    for path in sorted((HERE / "unsupported").glob("*.crust")):
        source = path.read_text(encoding="utf-8")
        entry = {}
        for stage, run in (("check", load_module), ("rust backend", generate_rust)):
            try:
                run(source)
                entry[stage] = "accepted"
            except CompileError as exc:
                entry[stage] = str(exc)
        found[path.stem] = entry
    return found


def check(jobs):
    parts = groups()
    cases = [c for part in parts.values() for c in part]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        host = build(tmp)
        subprocess.run([*RUSTC, "--test", "-A", "dead_code", "-o", "upstream", "reference.rs"], cwd=tmp, check=True)
        upstream = subprocess.run([tmp / "upstream"], capture_output=True, text=True)
        write_cases(tmp / "cases.txt", cases)
        subprocess.run([host, "compare", tmp / "cases.txt", tmp], check=True)
        text = {p.stem: p.read_text() for p in tmp.glob("*.txt")}
        generated = sha((tmp / "port.rs").read_bytes())
    native = {name: value.splitlines() for name, value in text.items() if name != "cases"}
    want = native["reference"]
    size = -(-len(cases) // (jobs * 4))
    with multiprocessing.Pool(jobs) as pool:
        slices = pool.map(interpreted, [cases[i:i + size] for i in range(0, len(cases), size)])
    python = {name: [x for s in slices for x in s[name]] for name in slices[0]}

    port = {
        "native, u64 only": native["crust_split"], "native, muldiv": native["crust_muldiv"],
        "interpreter, u64 only": python["interpreter"], "interpreter, muldiv": python["interpreter_muldiv"],
        "generated Python, u64 only": python["python"], "generated Python, muldiv": python["python_muldiv"],
    }
    result = {
        "schema": "crust/cl04-correctness/v1",
        "seed": SEED,
        "groups": {name: len(part) for name, part in parts.items()},
        "cases": len(cases),
        "distinct_cases": len(set(cases)),
        "sha256": {
            "commission_split.crust": sha(PORT),
            "reference.rs": sha((HERE / "reference.rs").read_bytes()),
            "generated Rust": generated,
            "cases": sha(text["cases"]),
            "reference output": sha(text["reference"]),
        },
        "upstream_unit_test_on_the_copy": "passed" if upstream.returncode == 0 else upstream.stdout,
        "lamports_not_conserved_by_reference":
            sum(sum(map(int, w.split()[:2])) != on for w, (_, on) in zip(want, cases)),
        "port": {name: compare(cases, want, got) for name, got in port.items()},
        "controls": {name: compare(cases, want, native["control_" + name]) for name in CONTROLS},
        "unsupported": unsupported(),
    }
    (HERE / "correctness.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, r in {**result["port"], **{"control " + k: v for k, v in result["controls"].items()}}.items():
        print(f"{name:32} {r['cases']:>8} cases {r['mismatches']:>8} mismatches")
    good = (upstream.returncode == 0 and not result["lamports_not_conserved_by_reference"]
            and all(r["mismatches"] == 0 for r in result["port"].values())
            and all(r["mismatches"] > 0 for r in result["controls"].values()))
    print("ok" if good else "FAILED")
    return 0 if good else 1


def summary(values, calls):
    per_call = sorted(v / calls for v in values)
    q1, median, q3 = statistics.quantiles(per_call, n=4)
    return {"median": round(median, 3), "q1": round(q1, 3), "q3": round(q3, 3),
            "min": round(per_call[0], 3), "max": round(per_call[-1], 3)}


def bench(rounds):
    cases = groups()["seeded pairs, commission 0 to 10000, amount of a random bit length"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        host = build(tmp)
        write_cases(tmp / "cases.txt", cases)
        before = os.getloadavg()[0]
        raw = json.loads(subprocess.run([host, "bench", tmp / "cases.txt", str(rounds)],
                                        capture_output=True, text=True, check=True).stdout)
        host_sha = sha(host.read_bytes())
    calls, read_ns = raw.pop("calls_per_round"), raw.pop("input_read_ns")

    # The two Python paths are thousands of times slower, so they get fewer calls. Same cases, from the start.
    module, python = load_module(PORT), {}
    exec(generate_python(module, {}), python)
    few = cases[:2_000]
    slow = {"interpreter": lambda f, *a: call(module, f, *a), "generated_python": lambda f, *a: python[f](*a)}
    slow_raw = {name: [] for name in slow}
    for i in range(rounds + 1):
        for name in (list(slow) if i % 2 else list(slow)[::-1]):
            run, start = slow[name], time.perf_counter_ns()
            for bps, on in few:
                run("voter_part", bps, on), run("staker_part", bps, on), run("was_split", bps)
            if i:
                slow_raw[name].append(time.perf_counter_ns() - start)

    cpu = next((x.split(":")[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines()
                if x.startswith("model name")), "unknown") if Path("/proc/cpuinfo").exists() else platform.processor()
    result = {
        "schema": "crust/cl04-benchmark/v1",
        "machine": {"os": platform.platform(), "cpu": cpu, "logical_cpus": os.cpu_count(),
                    "load_average_before": round(before, 2), "python": platform.python_version(),
                    "rustc": subprocess.run(["rustc", "--version"], capture_output=True, text=True).stdout.strip(),
                    "rustc_flags": RUSTC[1:]},
        "host_program_sha256": host_sha,
        "rounds": rounds,
        "native": {"calls_per_round": calls, "input_read_ns": read_ns,
                   "ns_per_call": {name: summary(v, calls) for name, v in raw.items()}, "raw_ns": raw},
        "python": {"calls_per_round": len(few),
                   "ns_per_call": {name: summary(v, len(few)) for name, v in slow_raw.items()}, "raw_ns": slow_raw},
    }
    text = json.dumps(result, indent=2)
    (HERE / "benchmark.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    for part in ("native", "python"):
        for name, s in result[part]["ns_per_call"].items():
            print(f"{name:18} median {s['median']:>10} ns   q1 {s['q1']:>10}   q3 {s['q3']:>10}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "bench"])
    parser.add_argument("--jobs", type=int, default=min(3, os.cpu_count() or 1))
    parser.add_argument("--rounds", type=int, default=41)
    args = parser.parse_args()
    raise SystemExit(check(args.jobs) if args.command == "check" else bench(args.rounds))
