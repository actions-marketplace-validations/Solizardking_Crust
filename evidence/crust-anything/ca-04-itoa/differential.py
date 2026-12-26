#!/usr/bin/env python3
"""Deterministic Rust/Crust differential for the CA-04 itoa lowering.

Rust side: a throwaway cargo project in a temp dir depending on the pinned
itoa checkout by path (offline; itoa has no active dependencies on the
default profile). It formats each input with the real `itoa::Buffer` and
prints the string. `divmod100` is private, so its reference is plain
`value / 100` / `value % 100` arithmetic in the same program.

Crust side: the generated itoa.crust evaluated with this repo's compiler
interpreter. For each integer input the Crust offset chain
(fmt_offset_* -> write_offset_*) must equal MAX_STR_LEN - len(formatted),
which is exactly the offset the Rust `write` bodies return to
slice_buffer_to_str. Digit bytes themselves are not compared because
Crust cannot express the buffer writes (see README.md).

Inputs are synthetic and deterministic: exhaustive u8/i8, boundaries
(0, powers of ten +/- 1, type min/max) and a fixed-seed LCG sample for
the wider types, plus exhaustive divmod100 over its whole precondition
domain 0..10000 and explicit trap cases.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
from compiler import interp  # noqa: E402

MAX_STR_LEN = {"u8": 3, "u16": 5, "u32": 10, "u64": 20, "usize": 20,
               "i8": 4, "i16": 6, "i32": 11, "i64": 20, "isize": 20}
UNSIGNED_OF = {"i8": "u8", "i16": "u16", "i32": "u32", "i64": "u64",
               "isize": "u64", "usize": "u64"}
RANGES = {
    "u8": (0, 2**8 - 1), "u16": (0, 2**16 - 1), "u32": (0, 2**32 - 1),
    "u64": (0, 2**64 - 1), "usize": (0, 2**64 - 1),
    "i8": (-2**7, 2**7 - 1), "i16": (-2**15, 2**15 - 1),
    "i32": (-2**31, 2**31 - 1), "i64": (-2**63, 2**63 - 1),
    "isize": (-2**63, 2**63 - 1),
}

RUST_MAIN = r"""
use std::io::{self, BufRead};
fn main() {
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        let line = line.unwrap();
        let mut it = line.split_whitespace();
        let ty = it.next().unwrap();
        let v: i128 = it.next().unwrap().parse().unwrap();
        let mut buf = itoa::Buffer::new();
        let s: String = match ty {
            "u8" => buf.format(v as u8).to_owned(),
            "u16" => buf.format(v as u16).to_owned(),
            "u32" => buf.format(v as u32).to_owned(),
            "u64" => buf.format(v as u64).to_owned(),
            "usize" => buf.format(v as usize).to_owned(),
            "i8" => buf.format(v as i8).to_owned(),
            "i16" => buf.format(v as i16).to_owned(),
            "i32" => buf.format(v as i32).to_owned(),
            "i64" => buf.format(v as i64).to_owned(),
            "isize" => buf.format(v as isize).to_owned(),
            "divmod" => format!("{} {}", v / 100, v % 100),
            _ => panic!("unknown type"),
        };
        println!("{}", s);
    }
}
"""


def cases_for(t):
    lo, hi = RANGES[t]
    if t in ("u8", "i8"):
        return list(range(lo, hi + 1))
    vals = {lo, hi, 0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000}
    if lo < 0:
        vals |= {-1, -9, -10, -99, -100, -999, -1000, -9999, -10000}
    for k in range(1, 20):
        for d in (-1, 0, 1):
            for s in (1, -1):
                v = s * (10**k + d)
                if lo <= v <= hi:
                    vals.add(v)
    # Fixed-seed LCG sample, deterministic across runs/platforms.
    x = 0x5DEECE66D
    span = hi - lo + 1
    for _ in range(200):
        x = (x * 6364136223846793005 + 1442695040888963407) % (2**64)
        vals.add(lo + x % span)
    return sorted(vals)


def build_rust_ref(itoa_src, workdir):
    proj = Path(workdir) / "ref"
    (proj / "src").mkdir(parents=True)
    (proj / "Cargo.toml").write_text(
        '[package]\nname = "itoa-ref"\nversion = "0.0.0"\nedition = "2021"\n\n'
        f'[dependencies]\nitoa = {{ path = "{itoa_src}" }}\n')
    (proj / "src/main.rs").write_text(RUST_MAIN)
    env = dict(os.environ, CARGO_NET_OFFLINE="true")
    subprocess.run(["cargo", "build", "--release", "--offline"],
                   cwd=proj, env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proj / "target/release/itoa-ref"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--itoa-src", required=True)
    args = ap.parse_args()
    itoa_src = str(Path(args.itoa_src).resolve())

    crust_src = (HERE / "itoa.crust").read_text()
    module = interp.load_module(crust_src)
    check = subprocess.run(
        [sys.executable, "-m", "crustcli", "check", str(HERE / "itoa.crust")],
        cwd=REPO, capture_output=True, text=True)

    queries = []  # (type, value)
    for t in MAX_STR_LEN:
        for v in cases_for(t):
            queries.append((t, v))
    divmod_values = list(range(10000))

    with tempfile.TemporaryDirectory() as td:
        ref = build_rust_ref(itoa_src, td)
        inp = "".join(f"{t} {v}\n" for t, v in queries)
        inp += "".join(f"divmod {v}\n" for v in divmod_values)
        out = subprocess.run([str(ref)], input=inp, capture_output=True,
                             text=True, check=True).stdout.splitlines()
    require_len = len(queries) + len(divmod_values)
    assert len(out) == require_len, (len(out), require_len)

    failures = []
    per_type = {}
    for (t, v), formatted in zip(queries, out):
        unsigned = UNSIGNED_OF.get(t, t)
        fmt_offset = interp.call(module, f"fmt_offset_{unsigned}",
                                 abs(v), MAX_STR_LEN[unsigned])
        if t.startswith("i"):
            offset = interp.call(module, f"write_offset_{t}",
                                 fmt_offset, v < 0)
        else:
            offset = interp.call(module, f"write_offset_{t}", fmt_offset)
        expected = MAX_STR_LEN[t] - len(formatted)
        per_type[t] = per_type.get(t, 0) + 1
        if offset != expected:
            failures.append({"type": t, "value": v, "formatted": formatted,
                             "crust_offset": offset, "expected_offset": expected})
    divmod_failures = 0
    for v, line in zip(divmod_values, out[len(queries):]):
        exp_div, exp_rem = (int(x) for x in line.split())
        if (interp.call(module, "divmod100_div", v) != exp_div
                or interp.call(module, "divmod100_rem", v) != exp_rem):
            divmod_failures += 1

    trap_cases = [
        ("divmod100_div", (10000,), "precondition value < 10000"),
        ("divmod100_rem", (10000,), "precondition value < 10000"),
        ("fmt_offset_u64", (2**64 - 1, 3), "buf_len too small: checked subtraction"),
        ("write_offset_i64", (0, True), "sign byte underflow: checked subtraction"),
    ]
    traps = []
    for fn, fn_args, why in trap_cases:
        try:
            value = interp.call(module, fn, *fn_args)
            traps.append({"fn": fn, "args": list(fn_args), "why": why,
                          "trapped": False, "value": value})
        except Exception as e:  # CrustTrap or assertion
            traps.append({"fn": fn, "args": list(fn_args), "why": why,
                          "trapped": True, "error": type(e).__name__})

    results = {
        "translation_counts": {
            "active_bodies_denominator": 26,
            "full_supported_domain_lowering": 1,
            "full_lowering_bodies": ["divmod100"],
            "partial_arithmetic_projections": 14,
            "partial_projection_bodies": (
                "Unsigned::fmt u8/u16/u32/u64 (4) + Sealed::write "
                "u8/u16/u32/u64/i8/i16/i32/i64/isize/usize (10); offset "
                "arithmetic only, not full function translations"),
            "generated_total": 15,
            "blocked": 11,
            "formally_proved": 0,
            "inventory_method": (
                "pinned source/template-derived (not rustc-derived); "
                "per-body locations/hashes in inventory.json"),
        },
        "crustcli_check_ok": check.returncode == 0,
        "itoa_crust_sha256": hashlib.sha256(crust_src.encode()).hexdigest(),
        "offset_cases_per_type": per_type,
        "offset_cases_total": len(queries),
        "offset_failures": failures[:20],
        "offset_failure_count": len(failures),
        "divmod100_exhaustive_cases": len(divmod_values),
        "divmod100_failures": divmod_failures,
        "trap_cases": traps,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps({k: results[k] for k in
                      ("crustcli_check_ok", "offset_cases_total",
                       "offset_failure_count", "divmod100_exhaustive_cases",
                       "divmod100_failures")}, indent=2))
    ok = (check.returncode == 0 and not failures and divmod_failures == 0
          and all(t["trapped"] for t in traps))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
