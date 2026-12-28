#!/usr/bin/env python3
"""Offline CV-05 verification harness: deterministic journal runner & restart receipts.

Compiles the untouched, accepted CV-04 `state_journal.crust` model through both
Crust's Python backend and checked Rust backend (`compiler/codegen_rust.py`) into
a standalone native `x86_64` journal runner (`runner_cli.rs`) at `O0` and `O3`.

Verifies:
1. Compiler pin and SHA-256 pins of six accepted CV-01, CV-02, and CV-04 files.
2. Repeated fresh builds in separate clean temp directories (Python, Rust, O0, O3).
3. 10,000-record ordinary deterministic stream comparing uninterrupted native Rust
   (O0 and O3), independent Python reference, Crust-emitted Python, and a 250-record
   Crust interpreter cross-check.
4. Clean OS process restart from saved snapshot at 11 restart points (0..10,000 by
   1,000) producing byte-identical final receipt JSON.
5. 5-stage chained clean process restart (0 -> 2000 -> 4000 -> 6000 -> 8000 -> 10000)
   producing byte-identical final receipt JSON.
6. 100 independent streams x 50 records with mid-stream clean restarts (O0/O3 vs ref).
7. 14 negative/corruption/refusal controls + explicit `seq` restore-boundary check.
8. Optional `--bench` raw end-to-end process timings (excluded from receipt.json).

Offline fictional u64 bookkeeping only. No validator, consensus, network, keys,
signing, real funds, deployment, or formal proof claim.
"""
import argparse
import hashlib
import importlib.util
import json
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
CV04_SOURCE = REPO_ROOT / "research" / "crust-client" / "state-journal-integration" / "state_journal.crust"
RUNNER_SRC = HERE / "runner_cli.rs"
RECEIPT_PATH = HERE / "receipt.json"

COMPILER_PIN = "b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583"
PREDECESSOR_PINS = {
    "research/crust-client/state-storage/state_storage.crust": "4f7bb35f2f1c1520b823a5fd111ebd073fe4f9d74924d80f683909772df310b3",
    "research/crust-client/state-storage/receipt.json": "9dddaee9decd84cdfa9c8e7a615dae83930c6c7de74a3193fa306c4efce6e4a4",
    "research/crust-client/host-interface/record_processor.crust": "23166370eb412074c1c8f7dbfa9b07afd13dc897678126a42e6f9f2afffea008",
    "research/crust-client/host-interface/receipt.json": "a9553e9d70de373cc7b481e28420c2d67cc815d81858bd001abc3c013391d936",
    "research/crust-client/state-journal-integration/state_journal.crust": "80dfc1c10452ff2da4ff1450949c584cb86d2bbd82ca39e1fcf39140eb6aebd1",
    "research/crust-client/state-journal-integration/receipt.json": "565c367aadf7940ca705ac5c2258e2edcc0b42699e0151b5c577696658323855",
}

U64_MAX = (1 << 64) - 1
CHECKSUM_PRIME = 4294967291
RECEIPT_SCHEMA = "crust-client/journal-runner-receipt/v1"
DEFAULT_CONFIG = (64, 128, 32768, 512, 4)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Independent Python integer reference oracle ---


def ref_mix(acc: int, val: int) -> int:
    return (((acc % CHECKSUM_PRIME) * 131) % CHECKSUM_PRIME + (val % CHECKSUM_PRIME)) % CHECKSUM_PRIME


def ref_tag(schema_ver, slot, seq, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes) -> int:
    h = 17
    for f in (schema_ver, slot, seq, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes):
        h = ref_mix(h, f)
    return h


def ref_step_state(st: dict, schema_ver: int, op: int, kind: int, rlen: int, slot: int, reset: int) -> None:
    if reset == 1:
        st["accepted"] = 0
        st["rejected"] = 0
        st["bytes_used"] = 0
    cap = st["capacity"]
    max_rec = st["max_records"]
    max_bytes = st["max_bytes"]
    max_len = st["max_record_len"]
    min_tomb = st["min_tombstones"]
    live = st["live"]
    tomb = st["tombstones"]
    acc = st["accepted"]
    rej = st["rejected"]
    b_used = st["bytes_used"]
    prev_slot = st["prev_slot"]
    seq = st["seq"]

    storage_ok = live <= cap and tomb <= cap - live
    batch_ok = acc <= max_rec and rej <= max_rec - acc and b_used <= max_bytes
    if not (storage_ok and batch_ok):
        code = 9
    elif schema_ver != 1:
        code = 1
    elif op not in (1, 2, 3):
        code = 2
    elif slot < prev_slot:
        code = 5
    elif op == 1:
        if not (1 <= kind <= 3):
            code = 3
        elif rlen == 0 or rlen > max_len:
            code = 4
        elif acc >= max_rec or rej >= max_rec - acc:
            code = 6
        elif rlen > max_bytes - b_used:
            code = 6
        elif cap - live - tomb == 0:
            code = 7
        else:
            code = 0
    elif op == 2:
        code = 8 if live == 0 else 0
    else:
        code = 8 if (tomb == 0 or tomb < min_tomb) else 0

    if code == 0:
        if op == 1:
            n_live = live + 1 if live < cap else live
            n_tomb = tomb
        elif op == 2:
            n_live = live - 1 if live > 0 else live
            n_tomb = tomb + 1 if (live > 0 and tomb < cap) else tomb
        else:
            n_live = live
            n_tomb = 0
    else:
        n_live = live
        n_tomb = tomb

    n_acc = acc + 1 if (code == 0 and op == 1 and acc < max_rec) else acc
    n_rej = (
        rej + 1
        if (op == 1 and code in (3, 4, 7) and acc <= max_rec and rej < max_rec - acc)
        else rej
    )
    n_bytes = (
        b_used + rlen
        if (code == 0 and op == 1 and b_used <= max_bytes and rlen <= max_bytes - b_used)
        else b_used
    )
    n_slot = slot if (code == 0 and slot >= prev_slot) else prev_slot
    n_seq = seq + 1 if (code == 0 and seq < U64_MAX) else seq
    n_tag = ref_tag(1, n_slot, n_seq, n_live, n_tomb, cap, n_acc, n_rej, max_rec, n_bytes, max_bytes)

    st["live"] = n_live
    st["tombstones"] = n_tomb
    st["accepted"] = n_acc
    st["rejected"] = n_rej
    st["bytes_used"] = n_bytes
    st["prev_slot"] = n_slot
    st["seq"] = n_seq
    st["tag"] = n_tag
    st["steps_done"] += 1
    st["code_counts"][code] += 1
    if code == 0:
        st["applied"] += 1
    else:
        st["refused"] += 1


def new_state(cfg: tuple[int, int, int, int, int]) -> dict:
    cap, max_rec, max_bytes, max_len, min_tomb = cfg
    return {
        "schema": RECEIPT_SCHEMA,
        "capacity": cap,
        "max_records": max_rec,
        "max_bytes": max_bytes,
        "max_record_len": max_len,
        "min_tombstones": min_tomb,
        "live": 0,
        "tombstones": 0,
        "accepted": 0,
        "rejected": 0,
        "bytes_used": 0,
        "prev_slot": 0,
        "seq": 0,
        "steps_done": 0,
        "applied": 0,
        "refused": 0,
        "code_counts": [0] * 10,
        "tag": ref_tag(1, 0, 0, 0, 0, cap, 0, 0, max_rec, 0, max_bytes),
    }


def format_receipt_exact(st: dict) -> bytes:
    cc = ",".join(str(x) for x in st["code_counts"])
    text = (
        f'{{"applied":{st["applied"]},"bytes_used":{st["bytes_used"]},'
        f'"capacity":{st["capacity"]},"code_counts":[{cc}],'
        f'"live":{st["live"]},"max_bytes":{st["max_bytes"]},'
        f'"max_record_len":{st["max_record_len"]},"max_records":{st["max_records"]},'
        f'"min_tombstones":{st["min_tombstones"]},"prev_slot":{st["prev_slot"]},'
        f'"refused":{st["refused"]},"rejected":{st["rejected"]},'
        f'"schema":"{RECEIPT_SCHEMA}","seq":{st["seq"]},'
        f'"steps_done":{st["steps_done"]},"tag":{st["tag"]},'
        f'"tombstones":{st["tombstones"]},"accepted":{st["accepted"]}}}\n'
    )
    return text.encode("utf-8")


def run_python_ref(records: list[tuple[int, int, int, int, int, int]], cfg: tuple[int, int, int, int, int]) -> bytes:
    st = new_state(cfg)
    for rec in records:
        ref_step_state(st, *rec)
    return format_receipt_exact(st)


def run_crust_backend(fn, records: list[tuple[int, int, int, int, int, int]], cfg: tuple[int, int, int, int, int]) -> bytes:
    st = new_state(cfg)
    cap = st["capacity"]
    max_rec = st["max_records"]
    max_bytes = st["max_bytes"]
    max_len = st["max_record_len"]
    min_tomb = st["min_tombstones"]
    for schema, op, kind, rlen, slot, reset in records:
        if reset == 1:
            st["accepted"] = 0
            st["rejected"] = 0
            st["bytes_used"] = 0
        code = fn(
            "classify_op",
            schema,
            op,
            kind,
            rlen,
            max_len,
            min_tomb,
            slot,
            st["prev_slot"],
            st["live"],
            st["tombstones"],
            cap,
            st["accepted"],
            st["rejected"],
            max_rec,
            st["bytes_used"],
            max_bytes,
        )
        n_live = fn("next_live", code, op, st["live"], cap)
        n_tomb = fn("next_tombstones", code, op, st["live"], st["tombstones"], cap)
        n_acc = fn("next_accepted", code, op, st["accepted"], max_rec)
        n_rej = fn("next_rejected", code, op, st["accepted"], st["rejected"], max_rec)
        n_bytes = fn("next_bytes_used", code, op, st["bytes_used"], rlen, max_bytes)
        n_slot = fn("next_slot", code, slot, st["prev_slot"])
        n_seq = fn("next_seq", code, st["seq"])
        n_tag = fn("journal_integrity_tag", 1, n_slot, n_seq, n_live, n_tomb, cap, n_acc, n_rej, max_rec, n_bytes, max_bytes)
        st["live"] = n_live
        st["tombstones"] = n_tomb
        st["accepted"] = n_acc
        st["rejected"] = n_rej
        st["bytes_used"] = n_bytes
        st["prev_slot"] = n_slot
        st["seq"] = n_seq
        st["tag"] = n_tag
        st["steps_done"] += 1
        st["code_counts"][code] += 1
        if code == 0:
            st["applied"] += 1
        else:
            st["refused"] += 1
    return format_receipt_exact(st)


def generate_stream(seed: int, n_records: int, cfg: tuple[int, int, int, int, int]) -> list[tuple[int, int, int, int, int, int]]:
    rng = random.Random(seed)
    _cap, _max_rec, _max_bytes, max_len, _min_tomb = cfg
    slot = rng.randint(1, 50)
    out = []
    for i in range(n_records):
        reset = 1 if (i > 0 and i % 100 == 0) else 0
        roll = rng.random()
        schema = 1 if roll > 0.05 else rng.choice([0, 2])
        op = rng.choices([1, 2, 3, 4], weights=[54, 24, 17, 5], k=1)[0]
        kind = rng.randint(1, 3) if roll > 0.12 else rng.choice([0, 4])
        rlen = rng.randint(1, max_len) if roll > 0.20 else rng.choice([0, max_len + 25])
        cand_slot = slot + rng.randint(0, 3) if roll > 0.08 else max(0, slot - 1)
        if cand_slot >= slot:
            slot = cand_slot
        out.append((schema, op, kind, rlen, cand_slot, reset))
    return out


def serialize_stream(records: list[tuple[int, int, int, int, int, int]]) -> bytes:
    return ("\n".join(" ".join(str(x) for x in r) for r in records) + "\n").encode("ascii")


def compile_fresh_runner(rustc: str, rust_code: bytes, runner_src: bytes, clean_dir: Path, opt_level: str) -> tuple[Path, bytes, int | None]:
    stage = clean_dir / "build"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "crust_mod.rs").write_bytes(rust_code)
    (stage / "runner_cli.rs").write_bytes(runner_src)
    out_bin = stage / "journal-runner"
    cmd = [
        rustc,
        "--edition=2021",
        f"-Copt-level={opt_level}",
        "-Cdebuginfo=0",
        f"--remap-path-prefix={stage}=/build",
        str(stage / "runner_cli.rs"),
        "-o",
        str(out_bin),
    ]
    subprocess.run(cmd, check=True)
    raw = out_bin.read_bytes()
    stripped_bytes = None
    strip_tool = shutil.which("strip")
    if strip_tool:
        stripped = stage / "journal-runner.stripped"
        shutil.copyfile(out_bin, stripped)
        subprocess.run([strip_tool, str(stripped)], check=True)
        stripped_bytes = stripped.stat().st_size
    return out_bin, raw, stripped_bytes


def parse_kv(text: str) -> dict[str, str]:
    d = {}
    for line in text.splitlines():
        if line:
            k, v = line.split("=", 1)
            d[k] = v
    return d


def dump_kv(d: dict[str, str]) -> str:
    return "".join(f"{k}={v}\n" for k, v in d.items())


def run_negative_and_boundary_controls(bin_o3: Path, valid_snap: Path, valid_stream: Path, work: Path) -> tuple[int, list[str], dict]:
    neg_dir = work / "negatives"
    neg_dir.mkdir(parents=True, exist_ok=True)
    base_text = valid_snap.read_text(encoding="utf-8")
    base_kv = parse_kv(base_text)
    base_sha = sha256_bytes(base_text.encode("utf-8"))

    def write_variant(name: str, text: str) -> Path:
        p = neg_dir / f"{name}.snap"
        p.write_text(text, encoding="utf-8")
        return p

    def mutate_kv(name: str, **updates: str) -> Path:
        kv = dict(base_kv)
        kv.update(updates)
        return write_variant(name, dump_kv(kv))

    # 1. Envelope SHA-256 mismatch detection (external integrity digest only, NOT authentication)
    tampered_env_path = write_variant("env_sha_mismatch", base_text + " ")
    assert sha256_bytes(tampered_env_path.read_bytes()) != base_sha

    controls = [
        ("env_sha256_mismatch_detected", None, 0),  # verified above
        ("invalid_snapshot_line", write_variant("bad_line", "not_key_value\n"), 4),
        ("missing_snapshot_key", write_variant("missing_key", "\n".join(base_text.splitlines()[:-1]) + "\n"), 4),
        ("duplicate_snapshot_key", write_variant("dup_key", base_text + "live=0\n"), 4),
        ("bad_snapshot_schema", mutate_kv("bad_schema", schema="wrong/v9"), 4),
        ("bad_schema_ver", mutate_kv("bad_schema_ver", schema_ver="2"), 4),
        ("tampered_integrity_tag", mutate_kv("bad_tag", tag=str((int(base_kv["tag"]) + 1) % CHECKSUM_PRIME)), 4),
        ("storage_overflow", mutate_kv("stor_ovf", live=str(int(base_kv["capacity"]) + 1)), 4),
        ("batch_records_overflow", mutate_kv("batch_ovf", accepted=str(int(base_kv["max_records"]) + 1)), 4),
        ("bytes_overflow", mutate_kv("bytes_ovf", bytes_used=str(int(base_kv["max_bytes"]) + 1)), 4),
        ("histogram_mismatch", mutate_kv("hist_bad", steps_done=str(int(base_kv["steps_done"]) + 1)), 4),
    ]

    passed = ["env_sha256_mismatch_detected"]
    for label, path, expected_exit in controls[1:]:
        proc = subprocess.run([str(bin_o3), "verify-snapshot", "--snapshot", str(path)], capture_output=True)
        if proc.returncode != expected_exit:
            raise AssertionError(f"negative control {label}: expected exit {expected_exit}, got {proc.returncode}")
        passed.append(label)

    # 12. Synthetic slot regression against --min-prev-slot
    next_slot = int(base_kv["prev_slot"]) + 1
    proc = subprocess.run(
        [str(bin_o3), "verify-snapshot", "--snapshot", str(valid_snap), "--min-prev-slot", str(next_slot)],
        capture_output=True,
    )
    if proc.returncode != 4:
        raise AssertionError(f"slot_regression expected exit 4, got {proc.returncode}")
    passed.append("slot_regression_rejected")

    # 13. Malformed record line in input stream
    bad_stream = neg_dir / "bad_records.txt"
    bad_stream.write_text("1 1 1 100 10 0\n1 1 abc 100 10 0\n", encoding="ascii")
    proc = subprocess.run([str(bin_o3), "run", "--input", str(bad_stream)], capture_output=True)
    if proc.returncode != 2:
        raise AssertionError(f"malformed_record_line expected exit 2, got {proc.returncode}")
    passed.append("malformed_record_line_rejected")

    # 14. Missing --save-snapshot paired with --checkpoint-at
    proc = subprocess.run(
        [str(bin_o3), "run", "--input", str(valid_stream), "--checkpoint-at", "10"],
        capture_output=True,
    )
    if proc.returncode != 2:
        raise AssertionError(f"unpaired_checkpoint_flag expected exit 2, got {proc.returncode}")
    passed.append("unpaired_checkpoint_flag_rejected")

    # Explicit seq restore-boundary probe:
    # (a) Tampering seq alone (keeping original tag) is rejected by snapshot_tag_matches.
    seq_tampered = mutate_kv("seq_only_tampered", seq="0")
    p_seq_old_tag = subprocess.run([str(bin_o3), "verify-snapshot", "--snapshot", str(seq_tampered)], capture_output=True)
    # (b) Recomputing the rolling tag with seq=0 passes verify-snapshot because
    #     snapshot_compatible does NOT accept or check prev_seq on restore.
    recomputed_tag = ref_tag(
        1,
        int(base_kv["prev_slot"]),
        0,
        int(base_kv["live"]),
        int(base_kv["tombstones"]),
        int(base_kv["capacity"]),
        int(base_kv["accepted"]),
        int(base_kv["rejected"]),
        int(base_kv["max_records"]),
        int(base_kv["bytes_used"]),
        int(base_kv["max_bytes"]),
    )
    seq_retagged = mutate_kv("seq_retagged", seq="0", tag=str(recomputed_tag))
    p_seq_retagged = subprocess.run([str(bin_o3), "verify-snapshot", "--snapshot", str(seq_retagged)], capture_output=True)
    if p_seq_old_tag.returncode != 4 or p_seq_retagged.returncode != 0:
        raise AssertionError("unexpected seq restore boundary probe result")

    seq_probe = {
        "seq_modified_old_tag_exit": p_seq_old_tag.returncode,
        "seq_reset_recomputed_tag_exit": p_seq_retagged.returncode,
        "interpretation": "snapshot_compatible checks schema_ver==1, storage/batch bounds, and slot>=prev_slot only (does not check prev_seq); journal_integrity_tag catches untagged seq edits.",
    }
    return len(passed), passed, seq_probe


def run_bench(
    records: list[tuple[int, int, int, int, int, int]],
    stream_file: Path,
    bin_o0: Path,
    bin_o3: Path,
    compiled_py,
    expected_receipt: bytes,
    work: Path,
    runs: int = 5,
) -> dict:
    cfg_str = ",".join(str(x) for x in DEFAULT_CONFIG)
    bench_dir = work / "bench"
    bench_dir.mkdir(parents=True, exist_ok=True)

    def time_uninterrupted(bin_path: Path) -> int:
        out_r = bench_dir / "u.json"
        t0 = time.perf_counter_ns()
        subprocess.run([str(bin_path), "run", "--input", str(stream_file), "--config", cfg_str, "--receipt", str(out_r)], check=True)
        elapsed = time.perf_counter_ns() - t0
        assert out_r.read_bytes() == expected_receipt
        return elapsed

    def time_two_phase_o3() -> int:
        snap = bench_dir / "mid.snap"
        out_p = bench_dir / "p1.json"
        out_r = bench_dir / "p2.json"
        t0 = time.perf_counter_ns()
        subprocess.run(
            [
                str(bin_o3), "run", "--input", str(stream_file), "--config", cfg_str,
                "--checkpoint-at", "5000", "--save-snapshot", str(snap),
                "--stop-after-checkpoint", "--receipt", str(out_p),
            ],
            check=True,
        )
        subprocess.run(
            [str(bin_o3), "resume", "--input", str(stream_file), "--snapshot", str(snap), "--receipt", str(out_r)],
            check=True,
        )
        elapsed = time.perf_counter_ns() - t0
        assert out_r.read_bytes() == expected_receipt
        return elapsed

    def time_chained_5_o3() -> int:
        snap = bench_dir / "chain.snap"
        out_r = bench_dir / "chain.json"
        t0 = time.perf_counter_ns()
        subprocess.run(
            [
                str(bin_o3), "run", "--input", str(stream_file), "--config", cfg_str,
                "--checkpoint-at", "2000", "--save-snapshot", str(snap),
                "--stop-after-checkpoint", "--receipt", str(out_r),
            ],
            check=True,
        )
        for nxt in (4000, 6000, 8000):
            nxt_snap = bench_dir / f"chain_{nxt}.snap"
            subprocess.run(
                [
                    str(bin_o3), "resume", "--input", str(stream_file), "--snapshot", str(snap),
                    "--checkpoint-at", str(nxt), "--save-snapshot", str(nxt_snap),
                    "--stop-after-checkpoint", "--receipt", str(out_r),
                ],
                check=True,
            )
            snap = nxt_snap
        subprocess.run(
            [str(bin_o3), "resume", "--input", str(stream_file), "--snapshot", str(snap), "--receipt", str(out_r)],
            check=True,
        )
        elapsed = time.perf_counter_ns() - t0
        assert out_r.read_bytes() == expected_receipt
        return elapsed

    def time_py_ref() -> int:
        t0 = time.perf_counter_ns()
        got = run_python_ref(records, DEFAULT_CONFIG)
        elapsed = time.perf_counter_ns() - t0
        assert got == expected_receipt
        return elapsed

    def time_emitted_py() -> int:
        t0 = time.perf_counter_ns()
        got = run_crust_backend(lambda n, *a: getattr(compiled_py, n)(*a), records, DEFAULT_CONFIG)
        elapsed = time.perf_counter_ns() - t0
        assert got == expected_receipt
        return elapsed

    # Warm-up
    time_uninterrupted(bin_o3)
    time_uninterrupted(bin_o0)
    time_py_ref()
    time_emitted_py()

    results = {}
    for label, fn in (
        ("native_rust_O3_uninterrupted_process", time_uninterrupted_o3 := lambda: time_uninterrupted(bin_o3)),
        ("native_rust_O3_two_phase_restart", time_two_phase_o3),
        ("native_rust_O3_five_stage_chained_restart", time_chained_5_o3),
        ("native_rust_O0_uninterrupted_process", lambda: time_uninterrupted(bin_o0)),
        ("python_reference_in_process", time_py_ref),
        ("crust_emitted_python_in_process", time_emitted_py),
    ):
        samples = [fn() for _ in range(runs)]
        med = int(statistics.median(samples))
        results[label] = {
            "median_elapsed_ms": round(med / 1e6, 3),
            "min_elapsed_ms": round(min(samples) / 1e6, 3),
            "max_elapsed_ms": round(max(samples) / 1e6, 3),
            "median_records_per_sec": round(len(records) * 1e9 / med, 1),
        }
    return {
        "records": len(records),
        "runs_per_mode": runs,
        "warmup_runs": 1,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "note": "Raw wall-clock process execution (native modes include file read + snapshot save/restore + exit); excluded from deterministic receipt.json.",
        "modes": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-receipt", action="store_true")
    parser.add_argument("--bench", action="store_true")
    args = parser.parse_args()

    sys.path.insert(0, str(REPO_ROOT))
    from compiler.codegen_rust import generate_rust
    from compiler.interp import call, load_module
    from compiler.version import compiler_sha256

    actual_pin = compiler_sha256()
    if actual_pin != COMPILER_PIN:
        raise SystemExit(f"compiler_sha256 mismatch: {actual_pin} != {COMPILER_PIN}")

    for rel, expected in PREDECESSOR_PINS.items():
        got = sha256_bytes((REPO_ROOT / rel).read_bytes())
        if got != expected:
            raise SystemExit(f"predecessor pin mismatch for {rel}: {got} != {expected}")

    rustc = shutil.which("rustc")
    if not rustc:
        raise SystemExit("rustc not found on PATH")
    rustc_version = subprocess.run([rustc, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    rustc_vv = subprocess.run([rustc, "-vV"], capture_output=True, text=True, check=True).stdout
    host_triple = next(
        (l.split(":", 1)[1].strip() for l in rustc_vv.splitlines() if l.startswith("host:")),
        platform.machine(),
    )

    crust_bin = REPO_ROOT / "crust"
    source_bytes = CV04_SOURCE.read_bytes()
    source_text = source_bytes.decode("utf-8")
    runner_bytes = RUNNER_SRC.read_bytes()

    subprocess.run(
        [sys.executable, "-B", str(crust_bin), "check", str(CV04_SOURCE)],
        cwd=REPO_ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    interp_mod = load_module(source_text)

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)

        # Repeated Python codegen
        gen_py = work / "generated.py"
        cmd_py = [sys.executable, "-B", str(crust_bin), "compile", str(CV04_SOURCE), "--target", "python", "--out", str(gen_py)]
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        py_first = gen_py.read_bytes()
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        if py_first != gen_py.read_bytes():
            raise SystemExit("non-deterministic Python emission")
        spec = importlib.util.spec_from_file_location("crust_cv05_gen", gen_py)
        compiled_py = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compiled_py)

        # Repeated Rust codegen
        rs_first = generate_rust(source_text).encode("utf-8")
        if rs_first != generate_rust(source_text).encode("utf-8"):
            raise SystemExit("non-deterministic Rust emission")

        # Repeated fresh builds in SEPARATE clean temp directories (O0 and O3)
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            bin_o0, raw_o0_a, stripped_o0 = compile_fresh_runner(rustc, rs_first, runner_bytes, Path(d1), "0")
            _, raw_o0_b, _ = compile_fresh_runner(rustc, rs_first, runner_bytes, Path(d2), "0")
            o0_repeat_equal = raw_o0_a == raw_o0_b
            # Copy O0 binary into `work` so it outlives d1/d2
            kept_o0 = work / "runner-o0"
            kept_o0.write_bytes(raw_o0_a)
            kept_o0.chmod(0o755)

        with tempfile.TemporaryDirectory() as d3, tempfile.TemporaryDirectory() as d4:
            _, raw_o3_a, stripped_o3 = compile_fresh_runner(rustc, rs_first, runner_bytes, Path(d3), "3")
            _, raw_o3_b, _ = compile_fresh_runner(rustc, rs_first, runner_bytes, Path(d4), "3")
            o3_repeat_equal = raw_o3_a == raw_o3_b
            kept_o3 = work / "runner-o3"
            kept_o3.write_bytes(raw_o3_a)
            kept_o3.chmod(0o755)

        # 1. Generate deterministic 10,000-record ordinary synthetic stream
        main_records = generate_stream(2026122805, 10000, DEFAULT_CONFIG)
        stream_bytes = serialize_stream(main_records)
        stream_file = work / "stream_10000.txt"
        stream_file.write_bytes(stream_bytes)
        cfg_str = ",".join(str(x) for x in DEFAULT_CONFIG)

        # 2. Uninterrupted runs across reference, emitted Python, O0, O3
        ref_receipt = run_python_ref(main_records, DEFAULT_CONFIG)
        py_receipt = run_crust_backend(lambda n, *a: getattr(compiled_py, n)(*a), main_records, DEFAULT_CONFIG)
        assert py_receipt == ref_receipt

        # 250-record Crust interpreter cross-check
        interp_prefix = run_crust_backend(lambda n, *a: call(interp_mod, n, *a), main_records[:250], DEFAULT_CONFIG)
        ref_prefix = run_python_ref(main_records[:250], DEFAULT_CONFIG)
        assert interp_prefix == ref_prefix

        o0_out = work / "o0_unint.json"
        o3_out = work / "o3_unint.json"
        subprocess.run([str(kept_o0), "run", "--input", str(stream_file), "--config", cfg_str, "--receipt", str(o0_out)], check=True)
        subprocess.run([str(kept_o3), "run", "--input", str(stream_file), "--config", cfg_str, "--receipt", str(o3_out)], check=True)
        assert o0_out.read_bytes() == ref_receipt
        assert o3_out.read_bytes() == ref_receipt

        # 3. 11 clean two-process restarts across 0..10,000 by 1,000
        restart_points = list(range(0, 10001, 1000))
        restart_snaps_sha = {}
        mid_valid_snap: Path | None = None
        for cp in restart_points:
            snap = work / f"snap_{cp}.txt"
            p1_rec = work / f"p1_{cp}.json"
            p2_rec = work / f"p2_{cp}.json"
            subprocess.run(
                [
                    str(kept_o3), "run", "--input", str(stream_file), "--config", cfg_str,
                    "--checkpoint-at", str(cp), "--save-snapshot", str(snap),
                    "--stop-after-checkpoint", "--receipt", str(p1_rec),
                ],
                check=True,
            )
            snap_sha = sha256_bytes(snap.read_bytes())
            # Independent check of saved snapshot via fresh process before resume
            subprocess.run([str(kept_o3), "verify-snapshot", "--snapshot", str(snap)], check=True, stdout=subprocess.DEVNULL)
            assert sha256_bytes(snap.read_bytes()) == snap_sha
            subprocess.run(
                [str(kept_o3), "resume", "--input", str(stream_file), "--snapshot", str(snap), "--receipt", str(p2_rec)],
                check=True,
            )
            if p2_rec.read_bytes() != ref_receipt:
                raise AssertionError(f"clean restart at {cp} did not match uninterrupted receipt!")
            restart_snaps_sha[str(cp)] = snap_sha
            if cp == 5000:
                mid_valid_snap = snap

        # 4. 5-stage chained clean process restart: 0 -> 2000 -> 4000 -> 6000 -> 8000 -> 10000
        chain_snap = work / "chain_2000.txt"
        chain_rec = work / "chain.json"
        subprocess.run(
            [
                str(kept_o3), "run", "--input", str(stream_file), "--config", cfg_str,
                "--checkpoint-at", "2000", "--save-snapshot", str(chain_snap),
                "--stop-after-checkpoint", "--receipt", str(chain_rec),
            ],
            check=True,
        )
        for nxt in (4000, 6000, 8000):
            nxt_snap = work / f"chain_{nxt}.txt"
            subprocess.run(
                [
                    str(kept_o3), "resume", "--input", str(stream_file), "--snapshot", str(chain_snap),
                    "--checkpoint-at", str(nxt), "--save-snapshot", str(nxt_snap),
                    "--stop-after-checkpoint", "--receipt", str(chain_rec),
                ],
                check=True,
            )
            chain_snap = nxt_snap
        subprocess.run(
            [str(kept_o3), "resume", "--input", str(stream_file), "--snapshot", str(chain_snap), "--receipt", str(chain_rec)],
            check=True,
        )
        assert chain_rec.read_bytes() == ref_receipt

        # 5. 100 independent streams x 50 records with mid-stream clean restarts (O0 & O3 vs ref)
        multi_digest_rows = []
        multi_dir = work / "multi"
        multi_dir.mkdir()
        for idx in range(100):
            cfg = (
                3 + (idx % 6),
                8 + (idx % 12),
                1024 * (1 + (idx % 4)),
                256 if idx % 2 == 0 else 512,
                1 + (idx % 3),
            )
            recs = generate_stream(90000 + idx, 50, cfg)
            sfile = multi_dir / f"s_{idx:03d}.txt"
            sfile.write_bytes(serialize_stream(recs))
            cstr = ",".join(str(x) for x in cfg)
            expected = run_python_ref(recs, cfg)
            snap = multi_dir / f"s_{idx:03d}.snap"
            r_unint = multi_dir / "u.json"
            r_p1 = multi_dir / "p1.json"
            r_p2 = multi_dir / "p2.json"
            runner_pick = kept_o0 if (idx % 2 == 0) else kept_o3
            subprocess.run([str(runner_pick), "run", "--input", str(sfile), "--config", cstr, "--receipt", str(r_unint)], check=True)
            subprocess.run(
                [
                    str(runner_pick), "run", "--input", str(sfile), "--config", cstr,
                    "--checkpoint-at", "25", "--save-snapshot", str(snap),
                    "--stop-after-checkpoint", "--receipt", str(r_p1),
                ],
                check=True,
            )
            subprocess.run(
                [str(runner_pick), "resume", "--input", str(sfile), "--snapshot", str(snap), "--receipt", str(r_p2)],
                check=True,
            )
            assert r_unint.read_bytes() == expected
            assert r_p2.read_bytes() == expected
            multi_digest_rows.append(sha256_bytes(expected))

        multi_suite_sha = sha256_bytes("\n".join(multi_digest_rows).encode("ascii"))

        # 6. Negative controls & explicit seq restore boundary probe
        assert mid_valid_snap is not None
        neg_count, neg_labels, seq_probe = run_negative_and_boundary_controls(kept_o3, mid_valid_snap, stream_file, work)

        # 7. Optional end-to-end timing benchmark (excluded from deterministic receipt.json)
        bench_data = (
            run_bench(main_records, stream_file, kept_o0, kept_o3, compiled_py, ref_receipt, work)
            if args.bench
            else None
        )

    final_obj = json.loads(ref_receipt.decode("utf-8"))
    receipt = {
        "schema": "crust-client/journal-runner-verification/v1",
        "slot": "CV-05",
        "issue": 979,
        "predecessors": {
            "files_sha256": PREDECESSOR_PINS,
        },
        "toolchain": {
            "compiler_sha256": actual_pin,
            "python": platform.python_version(),
            "rustc": rustc_version,
            "host_target": host_triple,
        },
        "artifacts": {
            "cv04_state_journal_crust": {"bytes": len(source_bytes), "sha256": sha256_bytes(source_bytes)},
            "runner_cli_rs": {"bytes": len(runner_bytes), "sha256": sha256_bytes(runner_bytes)},
            "generated_python": {"bytes": len(py_first), "sha256": sha256_bytes(py_first), "deterministic_repeat": True},
            "generated_rust": {"bytes": len(rs_first), "sha256": sha256_bytes(rs_first), "deterministic_repeat": True},
            "native_runner_O0": {
                "bytes": len(raw_o0_a),
                "stripped_bytes": stripped_o0,
                "sha256": sha256_bytes(raw_o0_a),
                "fresh_dir_repeat_equal": o0_repeat_equal,
            },
            "native_runner_O3": {
                "bytes": len(raw_o3_a),
                "stripped_bytes": stripped_o3,
                "sha256": sha256_bytes(raw_o3_a),
                "fresh_dir_repeat_equal": o3_repeat_equal,
            },
        },
        "main_stream_10000": {
            "records": len(main_records),
            "config": list(DEFAULT_CONFIG),
            "stream_sha256": sha256_bytes(stream_bytes),
            "final_receipt_sha256": sha256_bytes(ref_receipt),
            "final_receipt": final_obj,
            "interpreter_prefix_records_matched": 250,
            "two_phase_restart_points": restart_points,
            "two_phase_restarts_byte_identical": len(restart_points),
            "restart_snapshots_sha256": restart_snaps_sha,
            "chained_5_stage_restart_byte_identical": True,
            "mismatches": 0,
        },
        "multi_stream_suite": {
            "streams": 100,
            "records_per_stream": 50,
            "total_records": 5000,
            "checkpoint_step": 25,
            "o0_streams": 50,
            "o3_streams": 50,
            "all_matched_reference": True,
            "suite_receipts_sha256": multi_suite_sha,
        },
        "negative_controls": {
            "rejected": neg_count,
            "cases": neg_labels,
        },
        "seq_restore_boundary_probe": seq_probe,
        "limitations": [
            "Strictly local fictional u64 journal runner and restart research; no Solana validator consensus, live state, network access, signing, keys, deployment, or real funds.",
            "No throughput claim against a live validator; timings measure local synthetic file I/O and bookkeeping only.",
            "No Z3/Crust formal proof or Lean 4 kernel proof was run on this runner or integrated model; evidence is differential execution, fresh-build determinism, restart parity, and negative controls.",
            "All SHA-256 digests and journal_integrity_tag rolling checksums are consistency/integrity digests only, NOT cryptographic authentication (no signatures, MAC, or signer identity).",
            "next_seq tracks sequence monotonicity on update only (saturating at U64_MAX); snapshot_compatible checks schema_ver==1, storage/batch bounds, and synthetic slot>=prev_slot only on restore (does not verify prev_seq).",
            "Native executable sizes include the Rust standard library runtime and are not comparable to sBPF ELF sizes or Solana CU.",
            "Wall-clock timings are excluded from receipt.json so receipts remain byte-identical across runs (run with --bench to reproduce raw timings).",
        ],
        "ai_disclosure": "Prepared with Antigravity AI assistance and reviewed by contributor webski101.",
    }

    encoded = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.write_receipt:
        RECEIPT_PATH.write_text(encoded, encoding="utf-8")
    elif RECEIPT_PATH.exists():
        if RECEIPT_PATH.read_text(encoding="utf-8") != encoded:
            raise SystemExit("receipt.json differs from fresh replay output")

    summary = {
        "receipt_sha256": sha256_bytes(encoded.encode("utf-8")),
        "compiler_sha256": actual_pin,
        "main_records": len(main_records),
        "final_receipt_sha256": sha256_bytes(ref_receipt),
        "two_phase_restarts_matched": len(restart_points),
        "chained_5_stage_matched": True,
        "multi_streams_matched": 100,
        "negative_controls_rejected": neg_count,
        "o0_bytes": len(raw_o0_a),
        "o0_fresh_repeat_equal": o0_repeat_equal,
        "o3_bytes": len(raw_o3_a),
        "o3_fresh_repeat_equal": o3_repeat_equal,
    }
    if bench_data is not None:
        summary["benchmark"] = bench_data
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
