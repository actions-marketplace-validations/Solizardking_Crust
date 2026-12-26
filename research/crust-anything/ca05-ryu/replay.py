"""Rebuild every CA-05 artifact from a pinned ryu checkout, or check the stored ones.

Usage: PYTHONPATH=<crust root> python3 -B replay.py RYU_CHECKOUT NEW_WORK_DIR OUTPUT [--check]
Needs Linux, git and Rust 1.93.0. Uses no network. ryu's build.rs is never run: rustc reads
src/lib.rs directly and the oracle includes the unmodified source files.
"""
import argparse
import hashlib
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

from compiler import codegen_py, ir
from compiler.interp import load_module

import lower as translator
import mutation
from compare import compare, python_backend, rows

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "imageproc"))
from inventory import inventory  # noqa: E402  (the HIR reader from CA-02)

RUSTC = "1.93.0"
TARGET = "x86_64-unknown-linux-gnu"
COMPILER_FILES = ("__init__", "ast_nodes", "codegen_py", "errors", "interp",
                  "ir", "lexer", "parser", "typecheck")
# First match wins. `detail` in inventory.tsv adds what the translator itself refused.
REASONS = [
    ("raw_pointer", r"\*mut |as_ptr|as_mut_ptr"),
    ("u128_arithmetic", r"\bu128\b"),
    ("lookup_table", r"get_unchecked"),
    ("float_argument", r"self\.to_bits\(\)"),
    ("buffer_object", r"\bBuffer\b|\bSelf\b|&mut self"),
    ("struct_result", r"-> FloatingDecimal(32|64) "),
]


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def output(*command, **options):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, **options).stdout


def compiler_hash():
    root = Path(ir.__file__).resolve().parent
    return sha("".join(f"{sha((root / (n + '.py')).read_bytes())}  compiler/{n}.py\n" for n in COMPILER_FILES))


def rust(ryu, work):
    """Compile and run the original functions. Returns the inventory rows and both outputs."""
    if output("git", "-C", ryu, "rev-parse", "HEAD").decode().strip() != translator.PIN:
        raise ValueError("wrong ryu revision")
    if output("git", "-C", ryu, "status", "--porcelain", "--ignored"):
        raise ValueError("the ryu checkout is not clean")
    version = output("rustc", "-vV").decode()
    if f"release: {RUSTC}\n" not in version or f"host: {TARGET}\n" not in version:
        raise ValueError(f"needs rustc {RUSTC} on {TARGET}")
    work.mkdir(parents=True)
    shutil.copytree(ryu / "src", work / "ryu/src")
    shutil.copytree(HERE / "oracle", work / "oracle", ignore=shutil.ignore_patterns("target"))
    for mode, name in (("hir-tree", "hir.txt"), ("expanded,hygiene", "hygiene.txt")):
        (work / name).write_bytes(output(
            "rustc", "--edition=2021", "--crate-type=lib", "--crate-name=ryu", f"-Zunpretty={mode}",
            "src/lib.rs", cwd=work / "ryu", env={**os.environ, "RUSTC_BOOTSTRAP": "ryu"}))
    subprocess.run(["cargo", "build", "--locked", "--offline", "--quiet"], cwd=work / "oracle", check=True)
    binary = work / "oracle/target/debug/ryu-oracle"
    results = {}
    for mode in ("normal", "traps"):
        results[mode] = output(binary, mode)
        if output(binary, mode) != results[mode]:
            raise ValueError("the oracle is not deterministic")
    return inventory(work / "hir.txt"), results["normal"].decode(), results["traps"].decode(), version


def table(found, files, records):
    """inventory.tsv: all active bodies, translated or with the reason they are not."""
    known = {r["name"]: r["signature"] for r in records}
    generated = {(r["file"], r["line"]): r for r in records}
    lines, reasons = ["id\tfile\tline\tstatus\treason\tdetail\trust_sha256"], Counter()
    for row in found:
        body = translator.body_at(files[row["file"]], row["line"], row["name"])
        refused = translator.refusal(body, known)
        record = generated.pop((row["file"], row["line"]), None)
        if (record is None) != (refused is not None) or (record and record["rust_sha256"] != sha(body)):
            raise ValueError(f"translator and inventory disagree on {row['id']}")
        if record:
            status, reason, refused = "generated", "scalar_subset", "-"
        else:
            status = "blocked"
            reason = next((r for r, pattern in REASONS if re.search(pattern, body)), None)
            if reason is None:
                raise ValueError(f"no reason for {row['id']}")
            reasons[reason] += 1
        lines.append("\t".join([row["id"], row["file"], str(row["line"]), status, reason, refused, sha(body)]))
    if generated:
        raise ValueError("a generated body is missing from the inventory")
    return "\n".join(lines) + "\n", dict(sorted(reasons.items()))


def build(ryu, work):
    found, normal, traps, version = rust(ryu, work)
    files = {f"src/{p.relative_to(work / 'ryu/src').as_posix()}": p.read_bytes().decode()
             for p in sorted((work / "ryu/src").rglob("*.rs"))}
    selected = {name: files[f"src/{name}"] for name in translator.SELECTED}
    crust, records = translator.lower(selected)
    names = [r["name"] for r in records]
    listing, reasons = table(found, files, records)
    module = load_module(crust)  # parses and type-checks
    checked = {f["name"] for f in ir.lower_module(module, {})["functions"]}
    space, _ = python_backend(crust)
    report = compare(crust, rows(normal), rows(traps))
    mutants = mutation.run(selected, rows(normal), rows(traps))
    tested = [n for n in names if all(r["equal_by_function"].get(n) for r in report.values())]
    artifacts = {
        "ryu.crust": crust, "inventory.tsv": listing, "rust_traps.tsv": traps,
        "mutations.tsv": "function\tchange\tresult\tdetail\n" + "".join("\t".join(m) + "\n" for m in mutants),
    }
    artifacts.update({f"upstream/{name}": text for name, text in selected.items()})
    receipt = {
        "schema": "crust-anything/ryu/v1",
        "ryu": {"revision": translator.PIN, "version": "1.0.23", "features": [], "license": "Apache-2.0 OR BSL-1.0",
                "dependencies": 0, "source_sha256": sha("".join(f"{sha(t)}  {n}\n" for n, t in files.items()))},
        "rust": {"rustc_vV": version.strip().split("\n"), "profile": "dev", "debug_assertions": True,
                 "overflow_checks": True},
        "crust_compiler_sha256": compiler_hash(),
        "counts": {"active": len(found), "blocked": sum(reasons.values()), "generated": len(names),
                   "type_checked": len(checked & set(names)), "executable": sum(callable(space.get(n)) for n in names),
                   "runtime_tested": len(tested), "formally_proved": 0},
        "blocked_reasons": reasons, "comparison": report,
        "mutations": dict(sorted(Counter(m[2] for m in mutants).items())),
        "sha256": {**{n: sha(t) for n, t in artifacts.items()}, "rust_output.tsv": sha(normal),
                   "python_backend": sha(codegen_py.generate_python(module, {})),
                   **{n: sha((HERE / n).read_bytes()) for n in (
                       "lower.py", "compare.py", "mutation.py", "replay.py", "oracle/Cargo.toml",
                       "oracle/Cargo.lock", "oracle/src/main.rs")}},
    }
    artifacts["receipt.json"] = json.dumps(receipt, indent=1) + "\n"
    artifacts["rust_output.tsv"] = normal
    return artifacts, receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ryu", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="compare the stored artifacts byte for byte")
    args = parser.parse_args()
    artifacts, receipt = build(args.ryu.resolve(), args.work.resolve())
    for name, text in artifacts.items():
        path, data = args.output / name, text.encode()
        packed = path.with_name(path.name + ".xz")
        if args.check:
            stored = lzma.decompress(packed.read_bytes()) if name == "rust_output.tsv" else path.read_bytes()
            if stored != data:
                raise ValueError(f"{name} differs from the stored artifact")
        elif name == "rust_output.tsv":
            packed.write_bytes(lzma.compress(data, preset=9 | lzma.PRESET_EXTREME))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(json.dumps(receipt["counts"]), json.dumps(receipt["mutations"]))
    print({k: (v["equal"], v["trapped"], v["mismatches"]) for k, v in receipt["comparison"].items()})
    print("all stored artifacts match" if args.check else "artifacts written")
    return any(v["mismatches"] for v in receipt["comparison"].values())


if __name__ == "__main__":
    sys.exit(main())
