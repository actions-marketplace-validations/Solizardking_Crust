#!/usr/bin/env python3
"""Offline CV-04 verification harness: integrated state-journal and host interface.

Unifies accepted CV-01 (state-storage, #868) and CV-02 (host-interface, #874)
into a single pure, assert-free `.crust` module compiled through both Crust's
Python backend and checked Rust backend (`compiler/codegen_rust.py`) into
deterministic native `x86_64` ELF binaries (`O0` and `O3`).

Checks:
1. Compiler pin and SHA-256 pins of all six CV-01 and CV-02 predecessor files.
2. `crust check`, deterministic Python/Rust codegen, deterministic O0/O3 ELFs.
3. Cross-module parity against untouched CV-01 and CV-02 `.crust` sources.
4. Five-backend parity across explicit boundary/U64_MAX/status-code (0..9) cases
   and 300 seeded stateful journal trajectories (20 steps each).
5. 300 mid-run disk snapshot round trips (JSON + external SHA-256 consistency/
   integrity digest — NOT authentication) verified via native Rust `snapshot-check`.
6. 12 negative/corrupted snapshot controls, 10 malformed CLI rejections, and
   5 single-token source mutation checks.
7. Optional `--bench` throughput measurement (excluded from deterministic receipt.json).

Offline fictional u64 bookkeeping only. No validator, real accounts, consensus,
networking, keys, signing, or mainnet scope.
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
SOURCE = HERE / "state_journal.crust"
HOST_CLI_SRC = HERE / "journal_cli.rs"
RECEIPT_PATH = HERE / "receipt.json"

CV01_DIR = REPO_ROOT / "research" / "crust-client" / "state-storage"
CV02_DIR = REPO_ROOT / "research" / "crust-client" / "host-interface"

COMPILER_PIN = "b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583"
PREDECESSOR_PINS = {
    "research/crust-client/state-storage/state_storage.crust": "4f7bb35f2f1c1520b823a5fd111ebd073fe4f9d74924d80f683909772df310b3",
    "research/crust-client/state-storage/replay_storage.py": "a154c80063586db4603c0131707000a1775ad5129d0327ec42aa320d16648eff",
    "research/crust-client/state-storage/receipt.json": "9dddaee9decd84cdfa9c8e7a615dae83930c6c7de74a3193fa306c4efce6e4a4",
    "research/crust-client/host-interface/record_processor.crust": "23166370eb412074c1c8f7dbfa9b07afd13dc897678126a42e6f9f2afffea008",
    "research/crust-client/host-interface/host_cli.rs": "6de7f0e7cf110ddc4aa0d9149600364412042ec75e94d07cf701abc3c6435cd4",
    "research/crust-client/host-interface/receipt.json": "a9553e9d70de373cc7b481e28420c2d67cc815d81858bd001abc3c013391d936",
}

U64_MAX = (1 << 64) - 1
CHECKSUM_PRIME = 4294967291
SNAPSHOT_SCHEMA = "crust-client/state-journal-snapshot/v1"
REQUIRED_SNAPSHOT_KEYS = {
    "schema",
    "schema_ver",
    "slot",
    "seq",
    "live",
    "tombstones",
    "capacity",
    "accepted",
    "rejected",
    "max_records",
    "bytes_used",
    "max_bytes",
    "tag",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Independent Python integer reference oracle ---


def ref_mix(acc: int, val: int) -> int:
    return (((acc % CHECKSUM_PRIME) * 131) % CHECKSUM_PRIME + (val % CHECKSUM_PRIME)) % CHECKSUM_PRIME


def ref_tag(
    schema_ver: int,
    slot: int,
    seq: int,
    live: int,
    tombstones: int,
    capacity: int,
    accepted: int,
    rejected: int,
    max_records: int,
    bytes_used: int,
    max_bytes: int,
) -> int:
    h = 17
    for field in (
        schema_ver,
        slot,
        seq,
        live,
        tombstones,
        capacity,
        accepted,
        rejected,
        max_records,
        bytes_used,
        max_bytes,
    ):
        h = ref_mix(h, field)
    return h


def ref_step(
    schema_ver: int,
    op: int,
    record_kind: int,
    record_len: int,
    max_record_len: int,
    min_tombstones: int,
    slot: int,
    prev_slot: int,
    live: int,
    tombstones: int,
    capacity: int,
    accepted: int,
    rejected: int,
    max_records: int,
    bytes_used: int,
    max_bytes: int,
    seq: int,
) -> dict:
    storage_ok = live <= capacity and tombstones <= capacity - live
    batch_ok = (
        accepted <= max_records
        and rejected <= max_records - accepted
        and bytes_used <= max_bytes
    )
    if not (storage_ok and batch_ok):
        code = 9
    elif schema_ver != 1:
        code = 1
    elif op not in (1, 2, 3):
        code = 2
    elif slot < prev_slot:
        code = 5
    elif op == 1:
        if not (1 <= record_kind <= 3):
            code = 3
        elif record_len == 0 or record_len > max_record_len:
            code = 4
        elif accepted >= max_records or rejected >= max_records - accepted:
            code = 6
        elif record_len > max_bytes - bytes_used:
            code = 6
        elif capacity - live - tombstones == 0:
            code = 7
        else:
            code = 0
    elif op == 2:
        code = 8 if live == 0 else 0
    else:
        code = 8 if (tombstones == 0 or tombstones < min_tombstones) else 0

    if code != 0:
        n_live = live
        n_tomb = tombstones
    elif op == 1:
        n_live = live + 1 if live < capacity else live
        n_tomb = tombstones
    elif op == 2:
        n_live = live - 1 if live > 0 else live
        n_tomb = tombstones + 1 if (live > 0 and tombstones < capacity) else tombstones
    else:
        n_live = live
        n_tomb = 0

    n_acc = accepted + 1 if (code == 0 and op == 1 and accepted < max_records) else accepted
    n_rej = (
        rejected + 1
        if (op == 1 and code in (3, 4, 7) and accepted <= max_records and rejected < max_records - accepted)
        else rejected
    )
    n_bytes = (
        bytes_used + record_len
        if (code == 0 and op == 1 and bytes_used <= max_bytes and record_len <= max_bytes - bytes_used)
        else bytes_used
    )
    n_slot = slot if (code == 0 and slot >= prev_slot) else prev_slot
    n_seq = seq + 1 if (code == 0 and seq < U64_MAX) else seq
    used = n_live + n_tomb if (n_live <= capacity and n_tomb <= capacity - n_live) else 0
    free = capacity - n_live - n_tomb if (n_live <= capacity and n_tomb <= capacity - n_live) else 0
    rem_bytes = max_bytes - n_bytes if n_bytes <= max_bytes else 0
    tag = ref_tag(1, n_slot, n_seq, n_live, n_tomb, capacity, n_acc, n_rej, max_records, n_bytes, max_bytes)
    return {
        "code": code,
        "live": n_live,
        "tombstones": n_tomb,
        "used_slots": used,
        "free_slots": free,
        "accepted": n_acc,
        "rejected": n_rej,
        "bytes_used": n_bytes,
        "remaining_bytes": rem_bytes,
        "prev_slot": n_slot,
        "seq": n_seq,
        "tag": tag,
    }


def call_crust_step(fn, vals: list[int]) -> dict:
    (
        schema,
        op,
        kind,
        rlen,
        max_len,
        min_tomb,
        slot,
        prev_slot,
        live,
        tomb,
        cap,
        acc,
        rej,
        max_rec,
        b_used,
        max_bytes,
        seq,
    ) = vals
    code = fn(
        "classify_op",
        schema,
        op,
        kind,
        rlen,
        max_len,
        min_tomb,
        slot,
        prev_slot,
        live,
        tomb,
        cap,
        acc,
        rej,
        max_rec,
        b_used,
        max_bytes,
    )
    n_live = fn("next_live", code, op, live, cap)
    n_tomb = fn("next_tombstones", code, op, live, tomb, cap)
    n_acc = fn("next_accepted", code, op, acc, max_rec)
    n_rej = fn("next_rejected", code, op, acc, rej, max_rec)
    n_bytes = fn("next_bytes_used", code, op, b_used, rlen, max_bytes)
    n_slot = fn("next_slot", code, slot, prev_slot)
    n_seq = fn("next_seq", code, seq)
    used = fn("used_slots", n_live, n_tomb, cap)
    free = fn("free_slots", n_live, n_tomb, cap)
    rem_bytes = fn("remaining_bytes", n_bytes, max_bytes)
    tag = fn(
        "journal_integrity_tag",
        1,
        n_slot,
        n_seq,
        n_live,
        n_tomb,
        cap,
        n_acc,
        n_rej,
        max_rec,
        n_bytes,
        max_bytes,
    )
    return {
        "code": code,
        "live": n_live,
        "tombstones": n_tomb,
        "used_slots": used,
        "free_slots": free,
        "accepted": n_acc,
        "rejected": n_rej,
        "bytes_used": n_bytes,
        "remaining_bytes": rem_bytes,
        "prev_slot": n_slot,
        "seq": n_seq,
        "tag": tag,
    }


def make_snapshot_envelope(state: dict) -> bytes:
    payload = {
        "schema": SNAPSHOT_SCHEMA,
        "schema_ver": 1,
        "slot": state["prev_slot"],
        "seq": state["seq"],
        "live": state["live"],
        "tombstones": state["tombstones"],
        "capacity": state["capacity"],
        "accepted": state["accepted"],
        "rejected": state["rejected"],
        "max_records": state["max_records"],
        "bytes_used": state["bytes_used"],
        "max_bytes": state["max_bytes"],
        "tag": state["tag"],
    }
    canon = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    env = {
        "payload": payload,
        "integrity_sha256": sha256_bytes(canon),
        "digest_scope": "consistency/integrity digest only; NOT authentication",
    }
    return (json.dumps(env, indent=2, sort_keys=True) + "\n").encode("utf-8")


def validate_and_restore_snapshot(raw: bytes, min_prev_slot: int, native_bin: Path) -> tuple[bool, str, dict | None]:
    try:
        env = json.loads(raw.decode("utf-8"))
    except Exception:
        return False, "invalid_json", None
    if not isinstance(env, dict) or "payload" not in env or "integrity_sha256" not in env:
        return False, "missing_envelope_field", None
    payload = env["payload"]
    if not isinstance(payload, dict) or set(payload.keys()) != REQUIRED_SNAPSHOT_KEYS:
        return False, "unexpected_payload_keys", None
    if payload["schema"] != SNAPSHOT_SCHEMA:
        return False, "bad_snapshot_schema", None
    for k in REQUIRED_SNAPSHOT_KEYS - {"schema"}:
        v = payload[k]
        if type(v) is not int or v < 0 or v > U64_MAX:
            return False, "bad_u64_field", None
    canon = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    if sha256_bytes(canon) != env["integrity_sha256"]:
        return False, "integrity_sha256_mismatch", None

    cmd = [
        str(native_bin),
        "snapshot-check",
        str(payload["tag"]),
        str(payload["schema_ver"]),
        str(payload["slot"]),
        str(min_prev_slot),
        str(payload["seq"]),
        str(payload["live"]),
        str(payload["tombstones"]),
        str(payload["capacity"]),
        str(payload["accepted"]),
        str(payload["rejected"]),
        str(payload["max_records"]),
        str(payload["bytes_used"]),
        str(payload["max_bytes"]),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    check = json.loads(proc.stdout)
    if not check["compatible"]:
        return False, "crust_snapshot_incompatible", None
    if not check["tag_ok"]:
        return False, "crust_integrity_tag_mismatch", None
    return True, "ok", payload


def build_corpus() -> tuple[list[list[int]], list[tuple[list[list[int]], dict]], dict[str, int]]:
    rng = random.Random(20261228)
    explicit = [
        # code 0: WRITE / DELETE / COMPACT + U64_MAX endpoints
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 3, U64_MAX, U64_MAX, 1, U64_MAX, U64_MAX, 0, 0, U64_MAX, 0, 0, U64_MAX, 0, U64_MAX, U64_MAX],
        [1, 2, 1, 100, 512, 2, 11, 10, 3, 1, 8, 3, 0, 16, 300, 4096, 5],
        [1, 3, 1, 100, 512, 2, 12, 11, 2, 2, 8, 4, 0, 16, 400, 4096, 8],
        # code 1: bad schema_ver
        [0, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [2, 2, 1, 100, 512, 2, 10, 10, 1, 0, 8, 1, 0, 16, 100, 4096, 1],
        [U64_MAX, 3, 1, 100, 512, 2, 10, 10, 1, 2, 8, 3, 0, 16, 300, 4096, 3],
        # code 2: bad op
        [1, 0, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 4, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, U64_MAX, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        # code 3: bad kind (WRITE)
        [1, 1, 0, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 4, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, U64_MAX, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        # code 4: bad len (WRITE)
        [1, 1, 1, 0, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 513, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, U64_MAX, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        # code 5: slot regression
        [1, 1, 1, 100, 512, 2, 9, 10, 0, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 2, 1, 100, 512, 2, 0, U64_MAX, 1, 0, 8, 1, 0, 16, 100, 4096, 1],
        # code 6: batch record/byte capacity full
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 16, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 10, 6, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 4050, 4096, 0],
        [1, 1, 1, 2, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, U64_MAX - 1, U64_MAX, 0],
        # code 7: storage capacity full (WRITE)
        [1, 1, 1, 100, 512, 2, 10, 10, 8, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 5, 3, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, U64_MAX, 0, U64_MAX, 0, 0, 16, 0, 4096, 0],
        # code 8: DELETE underflow / COMPACT below threshold
        [1, 2, 1, 100, 512, 2, 10, 10, 0, 2, 8, 0, 0, 16, 0, 4096, 0],
        [1, 3, 1, 100, 512, 2, 10, 10, 2, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 3, 1, 100, 512, 2, 10, 10, 2, 1, 8, 0, 0, 16, 0, 4096, 0],
        # code 9: inconsistent prior state
        [1, 1, 1, 100, 512, 2, 10, 10, 9, 0, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 5, 4, 8, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 17, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, 0, 0, 16, 4097, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, U64_MAX, 1, U64_MAX, 0, 0, 16, 0, 4096, 0],
        [1, 1, 1, 100, 512, 2, 10, 10, 0, 0, 8, U64_MAX, 1, U64_MAX, 0, 4096, 0],
    ]
    all_cases = list(explicit)
    trajectories = []

    for _t in range(300):
        max_len = rng.choice([256, 512])
        min_tomb = rng.choice([1, 2, 3])
        cap = rng.choice([3, 5, 8])
        max_rec = rng.choice([6, 10, 16])
        max_bytes = rng.choice([1024, 2048, 4096])
        live = 0
        tomb = 0
        acc = 0
        rej = 0
        b_used = 0
        prev_slot = rng.randint(0, 50)
        seq = 0
        steps = []
        for _s in range(20):
            roll = rng.random()
            schema = 1 if roll > 0.06 else rng.choice([0, 2])
            op = rng.choices([1, 2, 3, 4], weights=[52, 24, 18, 6], k=1)[0]
            kind = rng.randint(1, 3) if roll > 0.14 else rng.choice([0, 4])
            rlen = rng.randint(1, max_len) if roll > 0.22 else rng.choice([0, max_len + 10])
            slot = prev_slot + rng.randint(0, 4) if roll > 0.10 else max(0, prev_slot - 1)
            row = [
                schema,
                op,
                kind,
                rlen,
                max_len,
                min_tomb,
                slot,
                prev_slot,
                live,
                tomb,
                cap,
                acc,
                rej,
                max_rec,
                b_used,
                max_bytes,
                seq,
            ]
            steps.append(row)
            all_cases.append(row)
            nxt = ref_step(*row)
            live = nxt["live"]
            tomb = nxt["tombstones"]
            acc = nxt["accepted"]
            rej = nxt["rejected"]
            b_used = nxt["bytes_used"]
            prev_slot = nxt["prev_slot"]
            seq = nxt["seq"]
        final_state = {
            "live": live,
            "tombstones": tomb,
            "capacity": cap,
            "accepted": acc,
            "rejected": rej,
            "max_records": max_rec,
            "bytes_used": b_used,
            "max_bytes": max_bytes,
            "prev_slot": prev_slot,
            "seq": seq,
            "tag": ref_tag(1, prev_slot, seq, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes),
        }
        trajectories.append((steps, final_state))

    coverage = {str(c): 0 for c in range(10)}
    for row in all_cases:
        coverage[str(ref_step(*row)["code"])] += 1
    assert all(v > 0 for v in coverage.values()), f"missing status code coverage: {coverage}"
    return all_cases, trajectories, coverage


def cross_check_predecessors(mod_cv04) -> dict:
    from compiler.interp import call, load_module

    cv01_mod = load_module((CV01_DIR / "state_storage.crust").read_text(encoding="utf-8"))
    cv02_mod = load_module((CV02_DIR / "record_processor.crust").read_text(encoding="utf-8"))
    rng = random.Random(42)

    cv01_checks = 0
    for _ in range(100):
        cap = rng.randint(1, 20)
        live = rng.randint(0, cap)
        tomb = rng.randint(0, cap - live)
        assert call(mod_cv04, "storage_consistent", live, tomb, cap) == call(cv01_mod, "storage_consistent", live, tomb, cap)
        assert call(mod_cv04, "used_slots", live, tomb, cap) == call(cv01_mod, "used_slots", live, tomb, cap)
        assert call(mod_cv04, "free_slots", live, tomb, cap) == call(cv01_mod, "free_slots", live, tomb, cap)
        # Single-record write_live parity when room exists
        if cap - live - tomb >= 1:
            code = call(mod_cv04, "classify_op", 1, 1, 1, 10, 100, 1, 10, 10, live, tomb, cap, 0, 0, 20, 0, 1000)
            assert code == 0
            assert call(mod_cv04, "next_live", code, 1, live, cap) == call(cv01_mod, "write_live", live, tomb, cap, 1)
        # Single-record delete parity when live >= 1
        if live >= 1:
            code = call(mod_cv04, "classify_op", 1, 2, 1, 10, 100, 1, 10, 10, live, tomb, cap, 0, 0, 20, 0, 1000)
            assert code == 0
            assert call(mod_cv04, "next_live", code, 2, live, cap) == call(cv01_mod, "delete_to_tombstone_live", live, tomb, cap, 1)
            assert call(mod_cv04, "next_tombstones", code, 2, live, tomb, cap) == call(cv01_mod, "delete_to_tombstone_tombstones", live, tomb, cap, 1)
        # Compaction parity when tomb >= 1
        if tomb >= 1:
            code = call(mod_cv04, "classify_op", 1, 3, 1, 10, 100, 1, 10, 10, live, tomb, cap, 0, 0, 20, 0, 1000)
            assert code == 0
            assert call(mod_cv04, "next_live", code, 3, live, cap) == call(cv01_mod, "compact_live", live, tomb, cap, 1)
            assert call(mod_cv04, "next_tombstones", code, 3, live, tomb, cap) == call(cv01_mod, "compact_tombstones", live, tomb, cap, 1)
        cv01_checks += 1

    cv02_checks = 0
    for _ in range(100):
        kind = rng.randint(0, 5)
        slot = rng.randint(0, 20)
        prev_slot = rng.randint(0, 20)
        b_used = rng.randint(0, 500)
        max_b = rng.randint(b_used, 1000)
        assert call(mod_cv04, "kind_ok", kind) == call(cv02_mod, "kind_ok", kind)
        assert call(mod_cv04, "slot_monotonic", slot, prev_slot) == call(cv02_mod, "slot_monotonic", slot, prev_slot)
        assert call(mod_cv04, "remaining_bytes", b_used, max_b) == call(cv02_mod, "remaining_bytes", b_used, max_b)
        cv02_checks += 1

    return {"cv01_parity_groups": cv01_checks, "cv02_parity_groups": cv02_checks, "mismatches": 0}


def compile_rust_binary(rustc: str, rust_code: bytes, cli_src: bytes, work_root: Path, opt_level: str, tag: str) -> tuple[Path, bytes, int | None]:
    stage = work_root / f"stage_{tag}"
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "crust_mod.rs").write_bytes(rust_code)
    (stage / "journal_cli.rs").write_bytes(cli_src)
    out_bin = stage / "journal-cli"
    cmd = [
        rustc,
        "--edition=2021",
        f"-Copt-level={opt_level}",
        "-Cdebuginfo=0",
        f"--remap-path-prefix={stage}=/build",
        str(stage / "journal_cli.rs"),
        "-o",
        str(out_bin),
    ]
    subprocess.run(cmd, check=True)
    raw = out_bin.read_bytes()
    stripped_bytes = None
    strip_tool = shutil.which("strip")
    if strip_tool:
        stripped = stage / "journal-cli.stripped"
        shutil.copyfile(out_bin, stripped)
        subprocess.run([strip_tool, str(stripped)], check=True)
        stripped_bytes = stripped.stat().st_size
    return out_bin, raw, stripped_bytes


def run_batch_cli(bin_path: Path, lines: list[str]) -> list[str]:
    payload = ("\n".join(lines) + "\n").encode("ascii")
    proc = subprocess.run([str(bin_path), "batch"], input=payload, capture_output=True, check=True)
    out_lines = proc.stdout.decode("ascii").splitlines()
    if len(out_lines) != len(lines):
        raise AssertionError(f"batch line mismatch: {len(out_lines)} != {len(lines)}")
    return out_lines


def run_snapshot_roundtrips_and_negatives(trajectories: list[tuple[list[list[int]], dict]], native_bin: Path, work: Path) -> tuple[int, int, list[str]]:
    snap_dir = work / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    roundtrips = 0

    for idx, (steps, expected_final) in enumerate(trajectories):
        # Run first half
        half = len(steps) // 2
        row0 = steps[0]
        live, tomb, cap = row0[8], row0[9], row0[10]
        acc, rej, max_rec = row0[11], row0[12], row0[13]
        b_used, max_bytes, prev_slot, seq = row0[14], row0[15], row0[7], row0[16]
        for row in steps[:half]:
            nxt = ref_step(*row)
            live, tomb, acc, rej, b_used, prev_slot, seq = (
                nxt["live"],
                nxt["tombstones"],
                nxt["accepted"],
                nxt["rejected"],
                nxt["bytes_used"],
                nxt["prev_slot"],
                nxt["seq"],
            )
        mid_state = {
            "live": live,
            "tombstones": tomb,
            "capacity": cap,
            "accepted": acc,
            "rejected": rej,
            "max_records": max_rec,
            "bytes_used": b_used,
            "max_bytes": max_bytes,
            "prev_slot": prev_slot,
            "seq": seq,
            "tag": ref_tag(1, prev_slot, seq, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes),
        }
        snap_file = snap_dir / f"snap_{idx:03d}.json"
        snap_file.write_bytes(make_snapshot_envelope(mid_state))
        ok, reason, restored = validate_and_restore_snapshot(snap_file.read_bytes(), prev_slot, native_bin)
        if not ok or restored is None:
            raise AssertionError(f"snapshot roundtrip {idx} failed: {reason}")
        # Resume second half from restored snapshot state
        r_live = restored["live"]
        r_tomb = restored["tombstones"]
        r_acc = restored["accepted"]
        r_rej = restored["rejected"]
        r_bytes = restored["bytes_used"]
        r_slot = restored["slot"]
        r_seq = restored["seq"]
        for row in steps[half:]:
            resumed_row = [
                row[0],
                row[1],
                row[2],
                row[3],
                row[4],
                row[5],
                row[6],
                r_slot,
                r_live,
                r_tomb,
                restored["capacity"],
                r_acc,
                r_rej,
                restored["max_records"],
                r_bytes,
                restored["max_bytes"],
                r_seq,
            ]
            nxt = ref_step(*resumed_row)
            r_live, r_tomb, r_acc, r_rej, r_bytes, r_slot, r_seq = (
                nxt["live"],
                nxt["tombstones"],
                nxt["accepted"],
                nxt["rejected"],
                nxt["bytes_used"],
                nxt["prev_slot"],
                nxt["seq"],
            )
        final_tag = ref_tag(
            1, r_slot, r_seq, r_live, r_tomb, restored["capacity"], r_acc, r_rej, restored["max_records"], r_bytes, restored["max_bytes"]
        )
        got_final = {
            "live": r_live,
            "tombstones": r_tomb,
            "capacity": restored["capacity"],
            "accepted": r_acc,
            "rejected": r_rej,
            "max_records": restored["max_records"],
            "bytes_used": r_bytes,
            "max_bytes": restored["max_bytes"],
            "prev_slot": r_slot,
            "seq": r_seq,
            "tag": final_tag,
        }
        if got_final != expected_final:
            raise AssertionError(f"resumed mismatch on trajectory {idx}")
        roundtrips += 1

    # 12 negative / corrupted snapshot controls
    base_state = {
        "live": 2,
        "tombstones": 1,
        "capacity": 8,
        "accepted": 3,
        "rejected": 1,
        "max_records": 10,
        "bytes_used": 300,
        "max_bytes": 4096,
        "prev_slot": 20,
        "seq": 4,
        "tag": ref_tag(1, 20, 4, 2, 1, 8, 3, 1, 10, 300, 4096),
    }

    def rewrap(p: dict, override_sha: str | None = None) -> bytes:
        canon = json.dumps(p, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return json.dumps(
            {"payload": p, "integrity_sha256": override_sha or sha256_bytes(canon)}, sort_keys=True
        ).encode("utf-8")

    valid_payload = json.loads(make_snapshot_envelope(base_state).decode("utf-8"))["payload"]
    negatives = [
        ("invalid_json", b"{not-json"),
        ("missing_envelope_field", b'{"payload":{}}'),
        ("unexpected_extra_key", rewrap({**valid_payload, "extra": 1})),
        ("bad_snapshot_schema", rewrap({**valid_payload, "schema": "wrong/v9"})),
        ("negative_u64", rewrap({**valid_payload, "live": -1})),
        ("wrong_integrity_sha256", rewrap(valid_payload, "0" * 64)),
        ("bad_schema_ver", rewrap({**valid_payload, "schema_ver": 2})),
        ("storage_overflow", rewrap({**valid_payload, "live": 7, "tombstones": 2})),
        ("bytes_overflow", rewrap({**valid_payload, "bytes_used": 4097})),
        ("batch_records_overflow", rewrap({**valid_payload, "accepted": 9, "rejected": 2})),
        ("slot_regression", rewrap(valid_payload)),  # tested against min_prev_slot=21
        ("tampered_integrity_tag", rewrap({**valid_payload, "tag": (valid_payload["tag"] + 1) % CHECKSUM_PRIME})),
    ]
    caught_labels = []
    for label, raw in negatives:
        min_slot = 21 if label == "slot_regression" else 20
        ok, _reason, _ = validate_and_restore_snapshot(raw, min_slot, native_bin)
        if ok:
            raise AssertionError(f"negative snapshot control {label} was NOT rejected!")
        caught_labels.append(label)
    return roundtrips, len(caught_labels), caught_labels


def run_malformed_cli_checks(bin_path: Path) -> tuple[int, list[str]]:
    bad = [
        [],
        ["unknown"],
        ["step", "1", "2"],
        ["snapshot-check", "1", "2"],
        ["bench", "abc"],
        ["bench", "-5"],
        ["bench", "18446744073709551616"],
        ["step"] + ["1"] * 16 + ["not_num"],
        ["step"] + ["1"] * 16 + ["-1"],
        ["snapshot-check"] + ["1"] * 12 + ["18446744073709551616"],
    ]
    labels = []
    for argv in bad:
        proc = subprocess.run([str(bin_path), *argv], capture_output=True)
        if proc.returncode != 2:
            raise AssertionError(f"expected exit 2 for {argv}, got {proc.returncode}")
        labels.append(" ".join(argv[:3]) if argv else "<no-args>")
    return len(labels), labels


def run_mutation_checks(source_text: str, cases: list[list[int]]) -> tuple[int, list[dict]]:
    from compiler.interp import call, load_module

    mutations = [
        ("schema_version_check", "schema_ver != supported_schema_version()", "schema_ver == supported_schema_version()"),
        ("kind_upper_bound", "record_kind <= 3", "record_kind <= 2"),
        ("slot_monotonic_op", "    slot >= prev_slot\n", "    slot > prev_slot\n"),
        ("storage_free_guard", "capacity - live - tombstones == 0", "capacity - live - tombstones <= 1"),
        ("compact_min_guard", "tombstones == 0 || tombstones < min_tombstones", "tombstones == 0 || tombstones <= min_tombstones"),
    ]
    sample = cases[:250]
    results = []
    for name, old, new in mutations:
        cnt = source_text.count(old)
        if cnt != 1:
            raise AssertionError(f"mutation {name}: target {old!r} occurred {cnt} times")
        mod = load_module(source_text.replace(old, new, 1))
        caught = any(call(mod, "classify_op", *row[:16]) != ref_step(*row)["code"] for row in sample)
        if not caught:
            raise AssertionError(f"mutation {name} was NOT caught")
        results.append({"mutation": name, "caught": True})
    return len(results), results


def run_bench(compiled_py, bin_o0: Path, bin_o3: Path, n_ops: int, runs: int = 5) -> dict:
    def loop_py(step_fn, n: int) -> tuple[int, tuple]:
        max_len, min_tomb, cap, max_rec, max_bytes = 512, 4, 64, 128, 32768
        live = tomb = acc = rej = b_used = prev_slot = seq = tag = 0
        t0 = time.perf_counter_ns()
        for i in range(n):
            if i % 128 == 0:
                acc = rej = b_used = 0
            schema = 2 if (i % 37 == 0) else 1
            r = i % 10
            op = 1 if r <= 5 else (2 if r <= 7 else (3 if r == 8 else (4 if i % 20 == 9 else 1)))
            kind = (i % 4) + 1
            rlen = 700 if (i % 23 == 0) else (((i * 53) % 450) + 1)
            slot = (prev_slot - 1) if (i % 31 == 0 and prev_slot > 0) else (prev_slot + (i % 3))
            live, tomb, acc, rej, b_used, prev_slot, seq, tag = step_fn(
                schema, op, kind, rlen, max_len, min_tomb, slot, prev_slot, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes, seq
            )
        return time.perf_counter_ns() - t0, (live, tomb, acc, rej, b_used, prev_slot, seq, tag)

    def ref_fn(*a):
        r = ref_step(*a)
        return r["live"], r["tombstones"], r["accepted"], r["rejected"], r["bytes_used"], r["prev_slot"], r["seq"], r["tag"]

    def py_fn(schema, op, kind, rlen, max_len, min_tomb, slot, prev_slot, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes, seq):
        code = compiled_py.classify_op(
            schema, op, kind, rlen, max_len, min_tomb, slot, prev_slot, live, tomb, cap, acc, rej, max_rec, b_used, max_bytes
        )
        nl = compiled_py.next_live(code, op, live, cap)
        nt = compiled_py.next_tombstones(code, op, live, tomb, cap)
        na = compiled_py.next_accepted(code, op, acc, max_rec)
        nr = compiled_py.next_rejected(code, op, acc, rej, max_rec)
        nb = compiled_py.next_bytes_used(code, op, b_used, rlen, max_bytes)
        ns = compiled_py.next_slot(code, slot, prev_slot)
        nq = compiled_py.next_seq(code, seq)
        tg = compiled_py.journal_integrity_tag(1, ns, nq, nl, nt, cap, na, nr, max_rec, nb, max_bytes)
        return nl, nt, na, nr, nb, ns, nq, tg

    def native_fn(bin_path: Path, n: int) -> tuple[int, tuple]:
        proc = subprocess.run([str(bin_path), "bench", str(n)], capture_output=True, text=True, check=True)
        d = json.loads(proc.stdout)
        return d["elapsed_ns"], tuple(d["final_state"])

    # Warm-up
    loop_py(ref_fn, 5000)
    loop_py(py_fn, 5000)
    native_fn(bin_o0, 5000)
    native_fn(bin_o3, 5000)

    backends = {}
    finals = {}
    for label, fn in (
        ("python_reference", lambda: loop_py(ref_fn, n_ops)),
        ("crust_emitted_python", lambda: loop_py(py_fn, n_ops)),
        ("crust_native_rust_O0", lambda: native_fn(bin_o0, n_ops)),
        ("crust_native_rust_O3", lambda: native_fn(bin_o3, n_ops)),
    ):
        times = []
        state = None
        for _ in range(runs):
            ns, state = fn()
            times.append(ns)
        med_ns = int(statistics.median(times))
        backends[label] = {
            "median_elapsed_ms": round(med_ns / 1e6, 3),
            "median_ops_per_sec": round(n_ops * 1e9 / med_ns, 1),
            "min_elapsed_ms": round(min(times) / 1e6, 3),
            "max_elapsed_ms": round(max(times) / 1e6, 3),
        }
        finals[label] = list(state)

    if len({tuple(v) for v in finals.values()}) != 1:
        raise AssertionError(f"benchmark final state mismatch: {finals}")
    return {
        "ops_per_run": n_ops,
        "runs_per_backend": runs,
        "warmup_ops": 5000,
        "final_state_all_match": True,
        "final_state": next(iter(finals.values())),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "backends": backends,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-receipt", action="store_true")
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--bench-ops", type=int, default=200000)
    args = parser.parse_args()

    sys.path.insert(0, str(REPO_ROOT))
    from compiler.codegen_rust import generate_rust
    from compiler.interp import call, load_module
    from compiler.version import compiler_sha256

    actual_pin = compiler_sha256()
    if actual_pin != COMPILER_PIN:
        raise SystemExit(f"compiler_sha256 mismatch: {actual_pin} != {COMPILER_PIN}")

    # Verify predecessor CV-01 and CV-02 pins
    for rel, expected_sha in PREDECESSOR_PINS.items():
        actual = sha256_bytes((REPO_ROOT / rel).read_bytes())
        if actual != expected_sha:
            raise SystemExit(f"predecessor pin mismatch for {rel}: {actual} != {expected_sha}")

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
    source_bytes = SOURCE.read_bytes()
    source_text = source_bytes.decode("utf-8")
    host_cli_bytes = HOST_CLI_SRC.read_bytes()

    subprocess.run(
        [sys.executable, "-B", str(crust_bin), "check", str(SOURCE)],
        cwd=REPO_ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    module = load_module(source_text)
    pred_parity = cross_check_predecessors(module)

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)

        gen_py = work / "generated.py"
        cmd_py = [sys.executable, "-B", str(crust_bin), "compile", str(SOURCE), "--target", "python", "--out", str(gen_py)]
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        py_first = gen_py.read_bytes()
        subprocess.run(cmd_py, cwd=REPO_ROOT, check=True, stdout=subprocess.DEVNULL)
        if py_first != gen_py.read_bytes():
            raise SystemExit("non-deterministic Python emission")
        spec = importlib.util.spec_from_file_location("crust_cv04_gen", gen_py)
        compiled_py = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compiled_py)

        rs_first = generate_rust(source_text).encode("utf-8")
        if rs_first != generate_rust(source_text).encode("utf-8"):
            raise SystemExit("non-deterministic Rust emission")

        bin_o0, raw_o0, stripped_o0 = compile_rust_binary(rustc, rs_first, host_cli_bytes, work, "0", "o0")
        _, raw_o0_rep, _ = compile_rust_binary(rustc, rs_first, host_cli_bytes, work, "0", "o0")
        o0_repeat_equal = raw_o0 == raw_o0_rep

        bin_o3, raw_o3, stripped_o3 = compile_rust_binary(rustc, rs_first, host_cli_bytes, work, "3", "o3")
        _, raw_o3_rep, _ = compile_rust_binary(rustc, rs_first, host_cli_bytes, work, "3", "o3")
        o3_repeat_equal = raw_o3 == raw_o3_rep

        cases, trajectories, code_cov = build_corpus()
        rows = []
        cli_lines = []
        for vals in cases:
            exp = ref_step(*vals)
            interp_res = call_crust_step(lambda n, *a: call(module, n, *a), vals)
            py_res = call_crust_step(lambda n, *a: getattr(compiled_py, n)(*a), vals)
            if interp_res != exp or py_res != exp:
                raise AssertionError(("step mismatch", vals, exp, interp_res, py_res))
            rows.append([vals, exp])
            cli_lines.append("step " + " ".join(str(v) for v in vals))

        for label, bpath in (("O0", bin_o0), ("O3", bin_o3)):
            out_lines = run_batch_cli(bpath, cli_lines)
            for (vals, exp), out in zip(rows, out_lines):
                if json.loads(out) != exp:
                    raise AssertionError(f"native {label} mismatch on {vals}: {out}")

        fixture_sha = sha256_bytes(json.dumps(rows, separators=(",", ":"), sort_keys=True).encode("utf-8"))

        roundtrips, neg_count, neg_labels = run_snapshot_roundtrips_and_negatives(trajectories, bin_o3, work)
        malformed_count, malformed_labels = run_malformed_cli_checks(bin_o3)
        mutation_count, mutation_results = run_mutation_checks(source_text, cases)

        bench_data = run_bench(compiled_py, bin_o0, bin_o3, args.bench_ops) if args.bench else None

    receipt = {
        "schema": "crust-client/state-journal-integration-receipt/v1",
        "slot": "CV-04",
        "issue": 955,
        "predecessors": {
            "cv01_pr": 868,
            "cv02_pr": 874,
            "files_sha256": PREDECESSOR_PINS,
            "cross_module_parity": pred_parity,
        },
        "toolchain": {
            "compiler_sha256": actual_pin,
            "python": platform.python_version(),
            "rustc": rustc_version,
            "host_target": host_triple,
        },
        "artifacts": {
            "state_journal_crust": {"bytes": len(source_bytes), "sha256": sha256_bytes(source_bytes)},
            "journal_cli_rs": {"bytes": len(host_cli_bytes), "sha256": sha256_bytes(host_cli_bytes)},
            "generated_python": {"bytes": len(py_first), "sha256": sha256_bytes(py_first), "deterministic_repeat": True},
            "generated_rust": {"bytes": len(rs_first), "sha256": sha256_bytes(rs_first), "deterministic_repeat": True},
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
        "corpus_parity": {
            "cases": len(rows),
            "explicit_boundary_cases": len(rows) - 300 * 20,
            "stateful_trajectories": 300,
            "steps_per_trajectory": 20,
            "code_coverage": code_cov,
            "backends_compared": [
                "python_reference",
                "crust_interpreter",
                "crust_emitted_python",
                "crust_native_rust_O0",
                "crust_native_rust_O3",
            ],
            "comparisons": len(rows) * 4,
            "mismatches": 0,
            "fixture_sha256": fixture_sha,
        },
        "snapshot_roundtrips": {
            "disk_roundtrips_matched": roundtrips,
            "negative_controls_rejected": neg_count,
            "negative_controls": neg_labels,
            "digest_scope": "SHA-256 envelope and rolling tag are consistency/integrity digests only, NOT authentication",
            "restore_boundary": "snapshot_compatible checks schema_ver==1, storage/batch bounds, and slot>=prev_slot only (does not accept or verify prev_seq)",
        },
        "cli_malformed_checks": {"rejected": malformed_count, "cases": malformed_labels},
        "mutation_checks": {"total": mutation_count, "caught": sum(1 for m in mutation_results if m["caught"]), "results": mutation_results},
        "limitations": [
            "Strictly local fictional u64 state-journal bookkeeping; no Solana accounts, shreds, transactions, validator runtime, consensus, networking, keys, signing, or mainnet scope.",
            "Native executables are built via Crust's built-in checked Rust backend (compiler/codegen_rust.py) and rustc; executable sizes include the Rust standard library runtime and are not comparable to sBPF ELF sizes or Solana CU.",
            "No Z3/Crust formal proof or Lean 4 kernel proof was run on this integrated module; evidence is five-backend differential testing, disk snapshot round trips, malformed/corruption controls, and mutation checks.",
            "All SHA-256 envelopes and journal_integrity_tag checksums are consistency/integrity digests only, NOT cryptographic authentication (no signatures, MAC, or signer identity).",
            "next_seq tracks sequence monotonicity on update only (saturating at U64_MAX); snapshot_compatible checks synthetic slot >= prev_slot only on restore and does not accept or verify prev_seq.",
            "Wall-clock throughput measurements are excluded from receipt.json so receipts remain byte-identical across runs (run with --bench to reproduce timings).",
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
        "cases": len(rows),
        "total_comparisons": len(rows) * 4,
        "mismatches": 0,
        "snapshot_roundtrips": roundtrips,
        "snapshot_negatives_rejected": neg_count,
        "cli_malformed_rejected": malformed_count,
        "mutations_caught": f"{sum(1 for m in mutation_results if m['caught'])}/{mutation_count}",
        "o0_bytes": len(raw_o0),
        "o0_repeat_equal": o0_repeat_equal,
        "o3_bytes": len(raw_o3),
        "o3_repeat_equal": o3_repeat_equal,
    }
    if bench_data is not None:
        summary["benchmark"] = bench_data
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
