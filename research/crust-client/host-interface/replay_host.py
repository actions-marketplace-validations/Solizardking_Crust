#!/usr/bin/env python3
"""Offline CV-02 verification and reproducibility harness.

Compiles `record_processor.crust` through Crust's built-in Python and checked
Rust backends, builds native x86-64 ELF host CLI binaries at O0 and O3 via
`rustc`, checks exact PR #45 baseline parity and an extended fictional
record-processing corpus across five backends, tests malformed CLI rejection,
probes unsupported compiler capabilities, runs source mutation checks, and
optionally benchmarks throughput (`--bench`).

No network, wallets, signing, validator, consensus, or live-protocol scope.
All SHA-256 digests are consistency/integrity digests only, NOT authentication.
"""
import argparse
import hashlib
import importlib.util
import itertools
import json
import os
from pathlib import Path
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
SOURCE = HERE / "record_processor.crust"
HOST_CLI_SRC = HERE / "host_cli.rs"
RECEIPT_PATH = HERE / "receipt.json"

COMPILER_PIN = "b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583"
UPSTREAM_REPO = "Solizardking/lean-solana-client"
UPSTREAM_PR = 45
UPSTREAM_COMMIT = "5d3054ff84ebf8308fac119904db0b8a641b92ff"
UPSTREAM_LICENSE = "MIT"
PR45_BASELINE_FIXTURE_SHA256 = (
    "14fc6f4c2d5bf8e15c488ab6245bb7711132619d106af7670a24e5bc75689f67"
)
PR45_UPSTREAM_FILES_SHA256 = {
    "research/crust-integration/batch_summary.crust": "f36ef54596140ceb1afb3870560616ef48bb0c8ccc0a2a6b6e58900bae1794e5",
    "research/crust-integration/replay.py": "a101ebf7af4c613414551daa2c8534d18ef05c7ef4c3fc38e00f99b41e3668a4",
    "research/crust-integration/receipt.json": "72ed025e656c8e0aa6bded47332cb1725b0a8bf00c83ae45ffa2e081cb8c3ce9",
    "research/crust-integration/host_feasibility.py": "9f3bbd02aec0bf7e3851eddc3ea42dd864996e6dd4ea3ccb5a81b89208718a52",
    "research/crust-integration/host-receipt.json": "3694852a224bb89ddb1cccc73175d23387a747130e49f042da73837f13844d9f",
    "research/crust-integration/client.c": "a28ef1bb0f87466aa5d9bd7450bae096adc386d7517b56e521d614b855f59e8f",
    "research/crust-integration/build_client.py": "3a508b1aba3b4bb93cd6d9b0198c705b859bb6d1cd58f03ec194ecbbf638cfc7",
    "research/crust-integration/client-receipt.json": "913bcd3c8ee4f567c117e81a1573ba987aca7aa313d9cf684358a78e2786b061",
    "research/crust-integration/client_smoke.py": "caeeba3cce55a02d0cff096f3bfa09300814d36bac4aa47031ab553ac5dade9a",
    "research/crust-integration/README.md": "4fdd822735e6bf993aaeae852b237e7242996a73b56f9e4eef53e9a72184cd7b",
    "LICENSE": "214c1a1e9f511ddce72c14cca2404fde23d74204f1558ca9df29bdfd902aa027",
}

U64_MAX = (1 << 64) - 1
CHECKSUM_PRIME = 4294967291


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Independent Python integer reference specification ---


def ref_remaining_records(expected: int, observed: int) -> int:
    return expected - observed if observed <= expected else 0


def ref_batch_complete(expected: int, observed: int) -> bool:
    return expected == observed


def ref_count_agrees(total: int, left: int, right: int) -> bool:
    return left <= total and right == total - left


def ref_step(
    schema_version: int,
    record_kind: int,
    record_len: int,
    max_record_len: int,
    slot: int,
    prev_slot: int,
    accepted: int,
    rejected: int,
    max_records: int,
    bytes_used: int,
    max_bytes: int,
    tag: int,
) -> dict:
    consistent = (
        accepted <= max_records
        and rejected <= max_records - accepted
        and bytes_used <= max_bytes
    )
    if not consistent:
        code = 7
    elif schema_version != 1:
        code = 1
    elif not (1 <= record_kind <= 3):
        code = 2
    elif record_len == 0 or record_len > max_record_len:
        code = 3
    elif slot < prev_slot:
        code = 4
    elif accepted >= max_records or rejected >= max_records - accepted:
        code = 5
    elif record_len > max_bytes - bytes_used:
        code = 6
    else:
        code = 0

    next_acc = accepted + 1 if (code == 0 and accepted < max_records) else accepted
    next_rej = (
        rejected + 1
        if (code != 0 and code != 5 and code != 7 and rejected < max_records)
        else rejected
    )
    next_bytes = (
        bytes_used + record_len
        if (code == 0 and bytes_used <= max_bytes and record_len <= max_bytes - bytes_used)
        else bytes_used
    )
    rem_rec = (
        max_records - next_acc - next_rej
        if (next_acc <= max_records and next_rej <= max_records - next_acc)
        else 0
    )
    rem_bytes = max_bytes - next_bytes if next_bytes <= max_bytes else 0
    n_slot = slot if (code == 0 and slot >= prev_slot) else prev_slot
    n_tag = (
        (tag % CHECKSUM_PRIME) * 65599
        + (code % CHECKSUM_PRIME) * 17
        + (record_kind % CHECKSUM_PRIME) * 31
        + (record_len % CHECKSUM_PRIME) * 131
        + (slot % CHECKSUM_PRIME) * 997
        + 7
    ) % CHECKSUM_PRIME
    return {
        "code": code,
        "accepted": next_acc,
        "rejected": next_rej,
        "remaining_records": rem_rec,
        "bytes_used": next_bytes,
        "remaining_bytes": rem_bytes,
        "prev_slot": n_slot,
        "tag": n_tag,
    }


def call_crust_step(fn, vals: list[int]) -> dict:
    (
        schema,
        kind,
        rlen,
        max_rlen,
        slot,
        prev_slot,
        acc,
        rej,
        max_rec,
        b_used,
        max_bytes,
        tag,
    ) = vals
    code = fn(
        "classify_record",
        schema,
        kind,
        rlen,
        max_rlen,
        slot,
        prev_slot,
        acc,
        rej,
        max_rec,
        b_used,
        max_bytes,
    )
    n_acc = fn("next_accepted", code, acc, max_rec)
    n_rej = fn("next_rejected", code, rej, max_rec)
    n_bytes = fn("next_bytes_used", code, b_used, rlen, max_bytes)
    rem_rec = fn("batch_remaining_records", n_acc, n_rej, max_rec)
    rem_bytes = fn("remaining_bytes", n_bytes, max_bytes)
    n_slot = fn("next_slot", code, slot, prev_slot)
    n_tag = fn("checksum_step", tag, code, kind, rlen, slot)
    return {
        "code": code,
        "accepted": n_acc,
        "rejected": n_rej,
        "remaining_records": rem_rec,
        "bytes_used": n_bytes,
        "remaining_bytes": rem_bytes,
        "prev_slot": n_slot,
        "tag": n_tag,
    }


def build_extended_corpus() -> tuple[list[list[int]], dict[str, int]]:
    rng = random.Random(20261227)
    cases: list[list[int]] = []

    # Explicit boundary and rejection-code coverage (including U64_MAX endpoints).
    explicit = [
        # code 0: normal accept & U64_MAX slot/len edge
        [1, 1, 1, 1024, 0, 0, 0, 0, 16, 0, 4096, 0],
        [1, 2, 1024, 1024, 10, 10, 0, 0, 16, 0, 4096, 42],
        [1, 3, U64_MAX, U64_MAX, U64_MAX, U64_MAX, 0, 0, 1, 0, U64_MAX, U64_MAX],
        # code 1: bad schema_version
        [0, 1, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 1],
        [2, 1, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 1],
        [U64_MAX, 1, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 1],
        # code 2: bad record_kind
        [1, 0, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 2],
        [1, 4, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 2],
        [1, U64_MAX, 100, 1024, 5, 5, 0, 0, 16, 0, 4096, 2],
        # code 3: invalid record_len
        [1, 1, 0, 1024, 5, 5, 0, 0, 16, 0, 4096, 3],
        [1, 1, 1025, 1024, 5, 5, 0, 0, 16, 0, 4096, 3],
        [1, 1, U64_MAX, 1024, 5, 5, 0, 0, 16, 0, 4096, 3],
        # code 4: synthetic slot regression
        [1, 1, 100, 1024, 4, 5, 0, 0, 16, 0, 4096, 4],
        [1, 1, 100, 1024, 0, U64_MAX, 0, 0, 16, 0, 4096, 4],
        # code 5: record capacity full
        [1, 1, 100, 1024, 5, 5, 16, 0, 16, 0, 4096, 5],
        [1, 1, 100, 1024, 5, 5, 10, 6, 16, 0, 4096, 5],
        [1, 1, 100, 1024, 5, 5, 0, 0, 0, 0, 4096, 5],
        [1, 1, 100, 1024, 5, 5, U64_MAX, 0, U64_MAX, 0, 4096, 5],
        # code 6: byte capacity full
        [1, 1, 100, 1024, 5, 5, 0, 0, 16, 4000, 4096, 6],
        [1, 1, 1, 1024, 5, 5, 0, 0, 16, 4096, 4096, 6],
        [1, 1, 2, 1024, 5, 5, 0, 0, 16, U64_MAX - 1, U64_MAX, 6],
        # code 7: inconsistent prior batch state
        [1, 1, 100, 1024, 5, 5, 17, 0, 16, 0, 4096, 7],
        [1, 1, 100, 1024, 5, 5, 10, 7, 16, 0, 4096, 7],
        [1, 1, 100, 1024, 5, 5, 0, 0, 16, 4097, 4096, 7],
        [1, 1, 100, 1024, 5, 5, U64_MAX, 1, U64_MAX, 0, 4096, 7],
        [1, 1, 100, 1024, 5, 5, 1, U64_MAX, U64_MAX, 0, 4096, 7],
    ]
    cases.extend(explicit)

    # 250 deterministic stateful batches x 16 steps = 4,000 steps
    for _batch in range(250):
        max_len = rng.choice([256, 512, 1024])
        max_rec = rng.choice([4, 8, 12, 16])
        max_bytes = rng.choice([1024, 2048, 4096])
        acc = 0
        rej = 0
        b_used = 0
        prev_slot = rng.randint(0, 100)
        tag = rng.randint(0, 10000)
        for _step in range(16):
            roll = rng.random()
            schema = 1 if roll > 0.08 else rng.choice([0, 2, 99])
            kind = rng.randint(1, 3) if roll > 0.16 else rng.choice([0, 4, 9])
            rlen = (
                rng.randint(1, max_len)
                if roll > 0.24
                else rng.choice([0, max_len + 1, max_len + 200])
            )
            slot = (
                prev_slot + rng.randint(0, 5)
                if roll > 0.30
                else max(0, prev_slot - rng.randint(1, 3))
            )
            row = [
                schema,
                kind,
                rlen,
                max_len,
                slot,
                prev_slot,
                acc,
                rej,
                max_rec,
                b_used,
                max_bytes,
                tag,
            ]
            cases.append(row)
            nxt = ref_step(*row)
            acc = nxt["accepted"]
            rej = nxt["rejected"]
            b_used = nxt["bytes_used"]
            prev_slot = nxt["prev_slot"]
            tag = nxt["tag"]

    code_counts: dict[str, int] = {str(c): 0 for c in range(8)}
    for row in cases:
        c = ref_step(*row)["code"]
        code_counts[str(c)] += 1
    assert all(v > 0 for v in code_counts.values()), f"missing code coverage: {code_counts}"
    return cases, code_counts


def compile_rust_binary(
    rustc: str,
    rust_code: bytes,
    cli_src: bytes,
    work_root: Path,
    opt_level: str,
    tag: str,
) -> tuple[Path, bytes, int | None]:
    stage = work_root / f"stage_{tag}"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "crust_mod.rs").write_bytes(rust_code)
    (stage / "host_cli.rs").write_bytes(cli_src)
    out_bin = stage / "host-cli"
    cmd = [
        rustc,
        "--edition=2021",
        f"-Copt-level={opt_level}",
        "-Cdebuginfo=0",
        f"--remap-path-prefix={stage}=/build",
        str(stage / "host_cli.rs"),
        "-o",
        str(out_bin),
    ]
    subprocess.run(cmd, check=True)
    raw = out_bin.read_bytes()

    stripped_bytes: int | None = None
    strip_tool = shutil.which("strip")
    if strip_tool:
        stripped = stage / "host-cli.stripped"
        shutil.copyfile(out_bin, stripped)
        subprocess.run([strip_tool, str(stripped)], check=True)
        stripped_bytes = stripped.stat().st_size
    return out_bin, raw, stripped_bytes


def run_batch_cli(bin_path: Path, lines: list[str]) -> list[str]:
    payload = ("\n".join(lines) + "\n").encode("ascii")
    proc = subprocess.run(
        [str(bin_path), "batch"],
        input=payload,
        capture_output=True,
        check=True,
    )
    out_lines = proc.stdout.decode("ascii").splitlines()
    if len(out_lines) != len(lines):
        raise AssertionError(
            f"batch line count mismatch: got {len(out_lines)}, expected {len(lines)}"
        )
    return out_lines


def run_malformed_cli_checks(bin_path: Path) -> tuple[int, list[str]]:
    bad_invocations = [
        [],
        ["unknown"],
        ["summary", "10"],
        ["summary", "-1", "0"],
        ["summary", "abc", "0"],
        ["summary", "18446744073709551616", "0"],
        ["summary", "", "0"],
        ["counts", "10", "5", "5", "extra"],
        ["step", "1", "1", "1", "1", "1"],
        ["bench", "not_a_number"],
    ]
    passed = []
    for argv in bad_invocations:
        proc = subprocess.run([str(bin_path), *argv], capture_output=True)
        if proc.returncode != 2:
            raise AssertionError(f"expected exit 2 for {argv}, got {proc.returncode}")
        passed.append(" ".join(argv) if argv else "<no-args>")
    return len(passed), passed


def probe_unsupported_capabilities(crust_bin: Path, work: Path) -> list[dict]:
    from compiler.codegen_rust import generate_rust
    from compiler.errors import CompileError
    from compiler.parser import parse_source
    from compiler.typecheck import check_module

    probes = [
        ("struct_declaration", "struct Rec { len: u64 }\nfn f(x: u64) -> u64 { x }\n", "parse"),
        ("enum_declaration", "enum Kind { Entry, Marker }\nfn f(x: u64) -> u64 { x }\n", "parse"),
        ("for_loop", "fn f(x: u64) -> u64 { for i in 0..x { x } }\n", "parse"),
        ("while_loop", "fn f(x: u64) -> u64 { while x > 0 { x } }\n", "parse"),
        ("mutable_binding", "fn f(x: u64) -> u64 { let mut y = x; y }\n", "parse"),
        ("signed_i64_type", "fn f(x: i64) -> i64 { x }\n", "typecheck"),
        ("native_u128_type", "fn f(x: u128) -> u128 { x }\n", "typecheck"),
        ("string_in_rust_codegen", 'fn f(s: str) -> bool { s == "ok" }\n', "codegen_rust"),
        ("if_without_else_in_rust_codegen", "fn f(x: u64) -> u64 { if x == 0 { 1 } }\n", "typecheck"),
    ]
    results = []
    for name, src, stage in probes:
        try:
            mod = parse_source(src)
            if stage == "parse":
                raise AssertionError(f"probe {name} unexpectedly parsed")
            check_module(mod)
            if stage == "typecheck":
                raise AssertionError(f"probe {name} unexpectedly typechecked")
            generate_rust(src)
            raise AssertionError(f"probe {name} unexpectedly generated Rust")
        except (CompileError, SyntaxError, ValueError) as exc:
            msg = str(exc).splitlines()[0][:140]
            results.append({"capability": name, "status": "unsupported", "stage": stage, "error": msg})

    # CLI target probe: no direct native x86-64 or LLVM host target in `./crust compile`.
    dummy = work / "probe.crust"
    dummy.write_text("fn f(x: u64) -> u64 { x }\n", encoding="utf-8")
    for flag in ("x86_64", "llvm"):
        proc = subprocess.run(
            [sys.executable, "-B", str(crust_bin), "compile", str(dummy), "--target", flag],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            raise AssertionError(f"unexpectedly accepted --target {flag}")
        first_err = (proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "exit non-zero")[:140]
        results.append(
            {
                "capability": f"cli_target_{flag}",
                "status": "unsupported",
                "stage": "crust_cli",
                "error": first_err,
            }
        )
    return results


def run_mutation_checks(source_text: str, corpus: list[list[int]]) -> tuple[int, list[dict]]:
    from compiler.interp import call, load_module

    mutations = [
        ("schema_version_check", "schema_version == 1", "schema_version == 2"),
        ("kind_upper_bound", "record_kind <= 3", "record_kind <= 2"),
        ("slot_monotonic_op", "    slot >= prev_slot\n", "    slot > prev_slot\n"),
        ("accept_byte_guard", "record_len > max_bytes - bytes_used", "record_len >= max_bytes - bytes_used"),
    ]
    sample = corpus[:200]
    checked = []
    for name, old, new in mutations:
        if source_text.count(old) != 1:
            raise AssertionError(f"mutation target {old!r} occurred {source_text.count(old)} times")
        mutated_src = source_text.replace(old, new, 1)
        mod = load_module(mutated_src)
        caught = False
        for row in sample:
            expected = ref_step(*row)["code"]
            got = call(mod, "classify_record", *row[:11])
            if got != expected:
                caught = True
                break
        if not caught:
            raise AssertionError(f"mutation {name} was NOT caught!")
        checked.append({"mutation": name, "caught": True})
    return len(checked), checked


def run_throughput_bench(
    compiled_py,
    bin_o0: Path,
    bin_o3: Path,
    n_records: int,
    runs: int = 5,
) -> dict:
    def py_loop(fn_step, n: int) -> tuple[float, tuple]:
        max_len = 1024
        max_rec = 64
        max_bytes = 32768
        acc = 0
        rej = 0
        b_used = 0
        prev_slot = 0
        tag = 0
        t0 = time.perf_counter_ns()
        for i in range(n):
            if i % 64 == 0:
                acc = 0
                rej = 0
                b_used = 0
            schema = 2 if (i % 19 == 0) else 1
            kind = (i % 4) + 1
            rlen = 2048 if (i % 23 == 0) else (((i * 73) % 900) + 1)
            slot = (prev_slot - 1) if (i % 29 == 0 and prev_slot > 0) else (prev_slot + (i % 3))
            acc, rej, b_used, prev_slot, tag = fn_step(
                schema, kind, rlen, max_len, slot, prev_slot, acc, rej, max_rec, b_used, max_bytes, tag
            )
        elapsed_ns = time.perf_counter_ns() - t0
        return elapsed_ns, (acc, rej, b_used, prev_slot, tag)

    def ref_fn(schema, kind, rlen, max_len, slot, prev_slot, acc, rej, max_rec, b_used, max_bytes, tag):
        r = ref_step(schema, kind, rlen, max_len, slot, prev_slot, acc, rej, max_rec, b_used, max_bytes, tag)
        return r["accepted"], r["rejected"], r["bytes_used"], r["prev_slot"], r["tag"]

    def emitted_py_fn(schema, kind, rlen, max_len, slot, prev_slot, acc, rej, max_rec, b_used, max_bytes, tag):
        code = compiled_py.classify_record(
            schema, kind, rlen, max_len, slot, prev_slot, acc, rej, max_rec, b_used, max_bytes
        )
        n_acc = compiled_py.next_accepted(code, acc, max_rec)
        n_rej = compiled_py.next_rejected(code, rej, max_rec)
        n_b = compiled_py.next_bytes_used(code, b_used, rlen, max_bytes)
        n_s = compiled_py.next_slot(code, slot, prev_slot)
        n_t = compiled_py.checksum_step(tag, code, kind, rlen, slot)
        return n_acc, n_rej, n_b, n_s, n_t

    def native_bench(bin_path: Path, n: int) -> tuple[int, tuple]:
        proc = subprocess.run([str(bin_path), "bench", str(n)], capture_output=True, text=True, check=True)
        obj = json.loads(proc.stdout)
        return obj["elapsed_ns"], (
            obj["final_accepted"],
            obj["final_rejected"],
            obj["final_bytes"],
            obj["final_slot"],
            obj["final_tag"],
        )

    # Warm-up
    py_loop(ref_fn, 5000)
    py_loop(emitted_py_fn, 5000)
    native_bench(bin_o0, 5000)
    native_bench(bin_o3, 5000)

    results = {}
    final_states = {}
    for label, fn in (
        ("python_reference", lambda: py_loop(ref_fn, n_records)),
        ("crust_emitted_python", lambda: py_loop(emitted_py_fn, n_records)),
        ("crust_native_rust_O0", lambda: native_bench(bin_o0, n_records)),
        ("crust_native_rust_O3", lambda: native_bench(bin_o3, n_records)),
    ):
        times = []
        state = None
        for _ in range(runs):
            ns, state = fn()
            times.append(ns)
        med_ns = int(statistics.median(times))
        results[label] = {
            "median_elapsed_ms": round(med_ns / 1e6, 3),
            "median_records_per_sec": round(n_records * 1e9 / med_ns, 1),
            "min_elapsed_ms": round(min(times) / 1e6, 3),
            "max_elapsed_ms": round(max(times) / 1e6, 3),
        }
        final_states[label] = list(state)

    unique_states = {tuple(v) for v in final_states.values()}
    if len(unique_states) != 1:
        raise AssertionError(f"benchmark final state mismatch: {final_states}")

    return {
        "records_per_run": n_records,
        "runs_per_backend": runs,
        "warmup_records": 5000,
        "final_state_all_match": True,
        "final_state": next(iter(final_states.values())),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "backends": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-receipt", action="store_true")
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--bench-records", type=int, default=200000)
    args = parser.parse_args()

    sys.path.insert(0, str(REPO_ROOT))
    from compiler.codegen_rust import generate_rust
    from compiler.interp import call, load_module
    from compiler.version import compiler_sha256

    actual_compiler_pin = compiler_sha256()
    if actual_compiler_pin != COMPILER_PIN:
        raise SystemExit(
            f"compiler_sha256 mismatch: got {actual_compiler_pin}, expected {COMPILER_PIN}"
        )

    rustc = shutil.which("rustc")
    if not rustc:
        raise SystemExit("rustc not found on PATH; required to compile native Rust host binary")
    rustc_version = subprocess.run(
        [rustc, "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    rustc_target = (
        subprocess.run([rustc, "-vV"], capture_output=True, text=True, check=True)
        .stdout
    )
    host_triple = next(
        (line.split(":", 1)[1].strip() for line in rustc_target.splitlines() if line.startswith("host:")),
        platform.machine(),
    )

    crust_bin = REPO_ROOT / "crust"
    source_bytes = SOURCE.read_bytes()
    source_text = source_bytes.decode("utf-8")
    host_cli_bytes = HOST_CLI_SRC.read_bytes()

    # 1. `crust check`
    subprocess.run(
        [sys.executable, "-B", str(crust_bin), "check", str(SOURCE)],
        cwd=REPO_ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )

    module = load_module(source_text)

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)

        # 2. Emit Python twice and verify determinism
        gen_py = work / "generated.py"
        cmd_py = [
            sys.executable,
            "-B",
            str(crust_bin),
            "compile",
            str(SOURCE),
            "--target",
            "python",
            "--out",
            str(gen_py),
        ]
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        py_first = gen_py.read_bytes()
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        if py_first != gen_py.read_bytes():
            raise SystemExit("non-deterministic Python emission")

        spec = importlib.util.spec_from_file_location("crust_cv02_gen", gen_py)
        compiled_py = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compiled_py)

        # 3. Emit Rust twice and verify determinism
        rs_first = generate_rust(source_text).encode("utf-8")
        rs_second = generate_rust(source_text).encode("utf-8")
        if rs_first != rs_second:
            raise SystemExit("non-deterministic Rust emission")

        # 4. Compile native x86-64 Rust binaries at O0 and O3 (twice each for determinism)
        bin_o0, raw_o0, stripped_o0 = compile_rust_binary(
            rustc, rs_first, host_cli_bytes, work, "0", "o0"
        )
        _, raw_o0_repeat, _ = compile_rust_binary(
            rustc, rs_first, host_cli_bytes, work, "0", "o0"
        )
        o0_repeat_equal = raw_o0 == raw_o0_repeat

        bin_o3, raw_o3, stripped_o3 = compile_rust_binary(
            rustc, rs_first, host_cli_bytes, work, "3", "o3"
        )
        _, raw_o3_repeat, _ = compile_rust_binary(
            rustc, rs_first, host_cli_bytes, work, "3", "o3"
        )
        o3_repeat_equal = raw_o3 == raw_o3_repeat

        # 5. PR #45 baseline parity across all 5 backends (3,825 cases)
        values = [0, 1, 2, 31, 32, 63, 64, 159, 160, 161, 191, 192, 193, U64_MAX - 1, U64_MAX]
        base_rows = []
        base_cli_lines = []
        for a, b in itertools.product(values, repeat=2):
            exp_rem = ref_remaining_records(a, b)
            exp_done = ref_batch_complete(a, b)
            if call(module, "remaining_records", a, b) != exp_rem or compiled_py.remaining_records(a, b) != exp_rem:
                raise AssertionError(("remaining_records", a, b))
            if call(module, "batch_complete", a, b) != exp_done or compiled_py.batch_complete(a, b) != exp_done:
                raise AssertionError(("batch_complete", a, b))
            base_rows.append(["remaining_records", [a, b], exp_rem])
            base_rows.append(["batch_complete", [a, b], exp_done])
            base_cli_lines.append(f"remaining_records {a} {b}")
            base_cli_lines.append(f"batch_complete {a} {b}")
        for total, left, right in itertools.product(values, repeat=3):
            exp_ok = ref_count_agrees(total, left, right)
            if call(module, "count_agrees", total, left, right) != exp_ok or compiled_py.count_agrees(total, left, right) != exp_ok:
                raise AssertionError(("count_agrees", total, left, right))
            base_rows.append(["count_agrees", [total, left, right], exp_ok])
            base_cli_lines.append(f"count_agrees {total} {left} {right}")

        base_fixture_sha = sha256_bytes(json.dumps(base_rows, separators=(",", ":")).encode("utf-8"))
        if base_fixture_sha != PR45_BASELINE_FIXTURE_SHA256:
            raise AssertionError(
                f"PR #45 baseline fixture SHA-256 mismatch: {base_fixture_sha} != {PR45_BASELINE_FIXTURE_SHA256}"
            )

        for label, bpath in (("O0", bin_o0), ("O3", bin_o3)):
            out_lines = run_batch_cli(bpath, base_cli_lines)
            for row, out in zip(base_rows, out_lines):
                expected = (
                    ("true" if row[2] else "false")
                    if isinstance(row[2], bool)
                    else str(row[2])
                )
                if out != expected:
                    raise AssertionError(f"native {label} baseline mismatch on {row}: got {out}")

        # 6. Extended fictional record-processing corpus across all 5 backends
        ext_cases, code_coverage = build_extended_corpus()
        ext_rows = []
        ext_cli_lines = []
        for vals in ext_cases:
            exp = ref_step(*vals)
            interp_res = call_crust_step(lambda n, *a: call(module, n, *a), vals)
            py_res = call_crust_step(lambda n, *a: getattr(compiled_py, n)(*a), vals)
            if interp_res != exp or py_res != exp:
                raise AssertionError(("extended", vals, exp, interp_res, py_res))
            ext_rows.append([vals, exp])
            ext_cli_lines.append("step " + " ".join(str(v) for v in vals))

        for label, bpath in (("O0", bin_o0), ("O3", bin_o3)):
            out_lines = run_batch_cli(bpath, ext_cli_lines)
            for (vals, exp), out in zip(ext_rows, out_lines):
                if json.loads(out) != exp:
                    raise AssertionError(f"native {label} extended mismatch on {vals}: got {out}")

        ext_fixture_sha = sha256_bytes(
            json.dumps(ext_rows, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )

        # Direct single-call CLI smoke checks
        s_proc = subprocess.run([str(bin_o3), "summary", "192", "160"], capture_output=True, text=True, check=True)
        assert json.loads(s_proc.stdout) == {"expected": 192, "observed": 160, "remaining": 32, "complete": False}
        c_proc = subprocess.run([str(bin_o3), "counts", "192", "160", "32"], capture_output=True, text=True, check=True)
        assert json.loads(c_proc.stdout) == {"total": 192, "left": 160, "right": 32, "agrees": True}
        st_proc = subprocess.run(
            [str(bin_o3), "step", "1", "1", "128", "1024", "5", "5", "0", "0", "16", "0", "4096", "0"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(st_proc.stdout)["code"] == 0

        # 7. Malformed CLI controls
        malformed_count, malformed_cases = run_malformed_cli_checks(bin_o3)

        # 8. Live unsupported compiler capability probes
        unsupported = probe_unsupported_capabilities(crust_bin, work)

        # 9. Source mutation checks
        mutation_count, mutation_results = run_mutation_checks(source_text, ext_cases)

        # 10. Optional wall-clock throughput benchmark (kept out of deterministic receipt.json)
        bench_data = None
        if args.bench:
            bench_data = run_throughput_bench(compiled_py, bin_o0, bin_o3, args.bench_records)

    # 11. Build deterministic receipt (NO wall-clock timestamps or timings)
    receipt = {
        "schema": "crust-client/host-interface-receipt/v1",
        "slot": "CV-02",
        "issue": 860,
        "upstream": {
            "repo": UPSTREAM_REPO,
            "pull_request": UPSTREAM_PR,
            "commit": UPSTREAM_COMMIT,
            "license": UPSTREAM_LICENSE,
            "files_sha256": PR45_UPSTREAM_FILES_SHA256,
        },
        "toolchain": {
            "compiler_sha256": actual_compiler_pin,
            "python": platform.python_version(),
            "rustc": rustc_version,
            "host_target": host_triple,
        },
        "artifacts": {
            "record_processor_crust": {
                "bytes": len(source_bytes),
                "sha256": sha256_bytes(source_bytes),
            },
            "host_cli_rs": {
                "bytes": len(host_cli_bytes),
                "sha256": sha256_bytes(host_cli_bytes),
            },
            "generated_python": {
                "bytes": len(py_first),
                "sha256": sha256_bytes(py_first),
                "deterministic_repeat": True,
            },
            "generated_rust": {
                "bytes": len(rs_first),
                "sha256": sha256_bytes(rs_first),
                "deterministic_repeat": True,
            },
            "native_rust_cli_O0": {
                "bytes": len(raw_o0),
                "stripped_bytes": stripped_o0,
                "sha256": sha256_bytes(raw_o0),
                "deterministic_repeat": o0_repeat_equal,
            },
            "native_rust_cli_O3": {
                "bytes": len(raw_o3),
                "stripped_bytes": stripped_o3,
                "sha256": sha256_bytes(raw_o3),
                "deterministic_repeat": o3_repeat_equal,
            },
        },
        "baseline_pr45_parity": {
            "cases": len(base_rows),
            "backends_compared": [
                "python_reference",
                "crust_interpreter",
                "crust_emitted_python",
                "crust_native_rust_O0",
                "crust_native_rust_O3",
            ],
            "comparisons": len(base_rows) * 4,
            "mismatches": 0,
            "fixture_sha256": base_fixture_sha,
            "matches_upstream_pr45_fixture": True,
        },
        "extended_corpus_parity": {
            "cases": len(ext_rows),
            "explicit_boundary_cases": 26,
            "stateful_batches": 250,
            "steps_per_batch": 16,
            "code_coverage": code_coverage,
            "backends_compared": [
                "python_reference",
                "crust_interpreter",
                "crust_emitted_python",
                "crust_native_rust_O0",
                "crust_native_rust_O3",
            ],
            "comparisons": len(ext_rows) * 4,
            "mismatches": 0,
            "fixture_sha256": ext_fixture_sha,
        },
        "cli_smoke_checks": {
            "valid_single_calls": 3,
            "malformed_rejected": malformed_count,
            "malformed_cases": malformed_cases,
        },
        "mutation_checks": {
            "total": mutation_count,
            "caught": sum(1 for m in mutation_results if m["caught"]),
            "results": mutation_results,
        },
        "unsupported_capabilities_probed": unsupported,
        "limitations": [
            "Local fictional u64 record-processing model only; no Solana shreds, accounts, transactions, validator runtime, consensus, networking, signing, or wallet material.",
            "Native binaries are produced via Crust's built-in checked Rust backend (compiler/codegen_rust.py) and rustc; no LLVM host object backend is built into ./crust compile (upstream draft PR #500 is cited separately as reference only).",
            "Native executable sizes include the Rust standard library runtime and are NOT comparable to PR #45's 672-byte relocatable LLVM object or Solana sBPF compute units.",
            "No Z3/Crust formal proof or Lean 4 kernel proof was run on this host (z3-solver and lean are not installed); evidence is differential testing across five backends plus malformed/mutation controls.",
            "All SHA-256 values and checksum_step outputs are consistency/integrity digests only, NOT cryptographic authentication (no signatures, MAC, or signer identity).",
            "slot_monotonic checks synthetic slot >= prev_slot only; it does not model a real validator slot clock or fork choice.",
            "Wall-clock throughput measurements are excluded from receipt.json so receipt output stays byte-identical across repeated runs (run with --bench to reproduce timings).",
        ],
        "ai_disclosure": "Prepared with Antigravity AI assistance and reviewed by contributor webski101.",
    }

    encoded = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.write_receipt:
        RECEIPT_PATH.write_text(encoded, encoding="utf-8")
    elif RECEIPT_PATH.exists():
        existing = RECEIPT_PATH.read_text(encoding="utf-8")
        if existing != encoded:
            raise SystemExit(
                "receipt.json differs from fresh replay output (re-run with --write-receipt to update)"
            )

    summary = {
        "receipt_sha256": sha256_bytes(encoded.encode("utf-8")),
        "compiler_sha256": actual_compiler_pin,
        "baseline_cases": len(base_rows),
        "extended_cases": len(ext_rows),
        "total_comparisons": (len(base_rows) + len(ext_rows)) * 4,
        "mismatches": 0,
        "o0_bytes": len(raw_o0),
        "o0_repeat_equal": o0_repeat_equal,
        "o3_bytes": len(raw_o3),
        "o3_repeat_equal": o3_repeat_equal,
        "malformed_rejected": malformed_count,
        "mutations_caught": f"{sum(1 for m in mutation_results if m['caught'])}/{mutation_count}",
        "unsupported_probed": len(unsupported),
    }
    if bench_data is not None:
        summary["benchmark"] = bench_data
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
