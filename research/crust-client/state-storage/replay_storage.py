#!/usr/bin/env python3
"""CV-01: Deterministic offline state/storage replay, PR #45 parity, and snapshot round trips.

Preserves Solizardking/lean-solana-client PR #45 baseline evidence (MIT, commit
5d3054ff84ebf8308fac119904db0b8a641b92ff) and verifies extended two-bucket bounded
storage (live + tombstones + compaction + snapshot monotonicity + integrity tag)
across:
  1. Crust interpreter (compiler.interp)
  2. Crust generated Python backend (./crust compile --target python)
  3. Independent Python exact-integer reference.

Offline synthetic fixtures only. No Solana account database, validator runtime,
network, signing, wallets, funds, consensus, or sBPF/LLVM execution.

Usage:
  python3 -B research/crust-client/state-storage/replay_storage.py [--write-receipt]
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import itertools
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))

from compiler import interp  # noqa: E402
from compiler.interp import CrustTrap as InterpTrap  # noqa: E402
from compiler.version import compiler_sha256  # noqa: E402

CRUST_FILE = HERE / "state_storage.crust"
RECEIPT_FILE = HERE / "receipt.json"

U64_MAX = (1 << 64) - 1
TAG_PRIME = 4_294_967_291
PR45_COMMIT = "5d3054ff84ebf8308fac119904db0b8a641b92ff"
PR45_COMPILER_PIN = "b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583"
PR45_EXPECTED_FIXTURE_SHA256 = "2859a7b5f6efdf1e61c42f54dd257d44653e632de458b30654548f1fe537cade"
PR45_FILE_SHA256 = {
    "research/crust-integration/state/state.crust": "72721c1791dc8b5433f8471b0d6a085ab273b97e22ec40b89bc1f87c5a59d23c",
    "research/crust-integration/state/replay_state.py": "b5d5df5f98c791343b4507035d6c2c1ec1e4aaa1c8caa72140450695bd35fabc",
    "research/crust-integration/state/state-receipt.json": "59ffcb61b7dc2c3b163412d3d57d346e453fc4ca494782839b7f90bcd08b0e76",
    "research/crust-integration/README.md": "4fdd822735e6bf993aaeae852b237e7242996a73b56f9e4eef53e9a72184cd7b",
    "LICENSE": "214c1a1e9f511ddce72c14cca2404fde23d74204f1558ca9df29bdfd902aa027",
}
SEED = 20261227
REQUIRED_FIELDS = ("schema_version", "slot", "seq", "live", "tombstones", "capacity", "integrity_tag")


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


# ---------------------------------------------------------------------------
# Independent Python reference model
# ---------------------------------------------------------------------------
def ref_consistent(live: int, tomb: int, cap: int) -> bool:
    return 0 <= live <= cap and 0 <= tomb <= cap - live


def ref_tag(schema_ver: int, slot: int, seq: int, live: int, tomb: int, cap: int) -> int:
    acc = 17
    for val in (schema_ver, slot, seq, live, tomb, cap):
        acc = (((acc % TAG_PRIME) * 131) % TAG_PRIME + (val % TAG_PRIME)) % TAG_PRIME
    return acc


def make_snapshot_envelope(schema_ver: int, slot: int, seq: int, live: int, tomb: int, cap: int) -> dict:
    tag = ref_tag(schema_ver, slot, seq, live, tomb, cap)
    payload = {
        "schema_version": schema_ver,
        "slot": slot,
        "seq": seq,
        "live": live,
        "tombstones": tomb,
        "capacity": cap,
        "integrity_tag": tag,
    }
    return {"payload": payload, "payload_sha256": sha256_bytes(canonical(payload))}


def validate_snapshot_bytes(raw: bytes, prev_slot: int, call_both) -> tuple[bool, str]:
    try:
        env = json.loads(raw.decode("utf-8"))
    except Exception:
        return (False, "malformed_json")
    if not isinstance(env, dict) or "payload" not in env or "payload_sha256" not in env:
        return (False, "missing_envelope_field")
    payload = env["payload"]
    if not isinstance(payload, dict):
        return (False, "invalid_payload_type")
    for k in REQUIRED_FIELDS:
        if k not in payload:
            return (False, f"missing_field:{k}")
        v = payload[k]
        if type(v) is not int or v < 0 or v > U64_MAX:
            return (False, f"invalid_u64:{k}")
    if sha256_bytes(canonical(payload)) != env["payload_sha256"]:
        return (False, "sha256_mismatch")
    sv, sl, sq, lv, tb, cp, tg = (payload[k] for k in REQUIRED_FIELDS)
    tag_ok, _ = call_both("snapshot_tag_matches", tg, sv, sl, sq, lv, tb, cp)
    if not tag_ok:
        return (False, "integrity_tag_mismatch")
    compat, _ = call_both("snapshot_compatible", sv, lv, tb, cp, sl, prev_slot)
    if not compat:
        if sv != 1:
            return (False, "unsupported_schema_version")
        if not ref_consistent(lv, tb, cp):
            return (False, "storage_invariant_violation")
        return (False, "slot_rollback")
    return (True, "ok")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-receipt", action="store_true")
    args = ap.parse_args()

    comp_sha = compiler_sha256()
    comp_pin_matches = comp_sha == PR45_COMPILER_PIN
    assert comp_pin_matches, f"compiler pin mismatch: got {comp_sha}, expected {PR45_COMPILER_PIN}"

    # 1. Type-check with crustcli check
    chk = subprocess.run(
        [sys.executable, "-B", "-m", "crustcli", "check", str(CRUST_FILE)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )

    src = CRUST_FILE.read_text(encoding="utf-8")
    mod = interp.load_module(src)

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        gen_py = work / "state_storage_gen.py"
        subprocess.run(
            [sys.executable, "-B", str(REPO / "crust"), "compile", str(CRUST_FILE), "--target", "python", "--out", str(gen_py)],
            cwd=REPO,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        gen_sha = sha256_file(gen_py)
        spec = importlib.util.spec_from_file_location("state_storage_gen", gen_py)
        gen_mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(gen_mod)
        py_trap = gen_mod.CrustTrap

        def call_both(name: str, *fargs):
            try:
                a, ae = interp.call(mod, name, *fargs), None
            except InterpTrap as e:
                a, ae = None, str(e)
            try:
                b, be = getattr(gen_mod, name)(*fargs), None
            except py_trap as e:
                b, be = None, str(e)
            assert (a, ae is not None) == (b, be is not None), (
                f"Backend mismatch in {name}{fargs}: interp={(a, ae)} gen={(b, be)}"
            )
            return a, ae

        # ------------------------------------------------------------------
        # 2. Exact PR #45 historical baseline parity (2,048 seqs / 6,144 steps)
        # ------------------------------------------------------------------
        pr45_cases = []
        pr45_ops = tuple(itertools.product(("append", "remove"), (0, 1, 2, 5)))
        pr45_checks = 0
        for capacity in (0, 1, 3, 7):
            for actions in itertools.product(pr45_ops, repeat=3):
                count = 0
                expected = 0
                history = []
                for i, (op, amount) in enumerate(actions):
                    if op == "append":
                        expected = expected + amount if expected + amount <= capacity else expected
                        got, _ = call_both("append_count", count, amount, capacity)
                    else:
                        expected = expected - amount if amount <= expected else expected
                        got, _ = call_both("remove_count", count, amount)
                    assert got == expected
                    count = got
                    assert 0 <= count <= capacity
                    rem, _ = call_both("remaining_capacity", count, capacity)
                    assert rem == capacity - count
                    pr45_checks += 4
                    history.append(count)
                    snap = work / "pr45_snap.json"
                    snap.write_bytes(canonical({"capacity": capacity, "count": count, "step": i + 1}))
                    restored = json.loads(snap.read_bytes())
                    assert restored == {"capacity": capacity, "count": count, "step": i + 1}
                    count = restored["count"]
                pr45_cases.append([capacity, actions, history])
        pr45_fixture_sha = sha256_bytes(canonical(pr45_cases))
        assert pr45_fixture_sha == PR45_EXPECTED_FIXTURE_SHA256, (
            f"PR #45 historical fixture SHA mismatch: {pr45_fixture_sha}"
        )

        # ------------------------------------------------------------------
        # 3. Extended storage model: boundary cases + u64::MAX edges
        # ------------------------------------------------------------------
        boundary_cases = [
            # (live, tombstones, capacity, delta, min_tomb)
            (0, 0, 0, 0, 1),
            (0, 0, 0, 1, 1),
            (0, 0, 1, 1, 1),
            (1, 0, 1, 1, 1),
            (0, 1, 1, 1, 1),
            (U64_MAX, 0, U64_MAX, 1, 1),
            (0, U64_MAX, U64_MAX, 1, 1),
            (U64_MAX - 1, 1, U64_MAX, 1, 1),
            (U64_MAX - 5, 3, U64_MAX, 2, 3),
            (U64_MAX - 5, 3, U64_MAX, 3, 4),
            (3, 4, 7, 1, 4),
            (3, 4, 7, 0, 5),
        ]
        for lv, tb, cp, d, mt in boundary_cases:
            ok = ref_consistent(lv, tb, cp)
            assert call_both("storage_consistent", lv, tb, cp)[0] is ok
            assert ok
            assert call_both("used_slots", lv, tb, cp)[0] == lv + tb
            assert call_both("free_slots", lv, tb, cp)[0] == cp - lv - tb
            # write_live
            wl, _ = call_both("write_live", lv, tb, cp, d)
            want_wl = lv + d if d <= cp - lv - tb else lv
            assert wl == want_wl
            # delete_to_tombstone
            dl, _ = call_both("delete_to_tombstone_live", lv, tb, cp, d)
            dt, _ = call_both("delete_to_tombstone_tombstones", lv, tb, cp, d)
            if d <= lv:
                assert (dl, dt) == (lv - d, tb + d)
            else:
                assert (dl, dt) == (lv, tb)
            assert dl + dt == lv + tb
            # compaction
            ca, _ = call_both("compact_allowed", lv, tb, cp, mt)
            want_ca = tb > 0 and tb >= mt
            assert ca is want_ca
            if want_ca:
                assert call_both("compact_live", lv, tb, cp, mt)[0] == lv
                assert call_both("compact_tombstones", lv, tb, cp, mt)[0] == 0
            else:
                assert call_both("compact_live", lv, tb, cp, mt)[1] is not None
                assert call_both("compact_tombstones", lv, tb, cp, mt)[1] is not None

        # Check sequence overflow trap at U64_MAX
        assert call_both("snapshot_seq_next", U64_MAX, False)[0] == U64_MAX
        assert call_both("snapshot_seq_next", U64_MAX, True)[1] is not None
        assert call_both("snapshot_seq_next", 41, True)[0] == 42

        # ------------------------------------------------------------------
        # 4. Extended seeded trajectories with mid-run snapshot round trip
        # ------------------------------------------------------------------
        rng = random.Random(SEED)
        ext_stats = {
            "trajectories": 400,
            "steps_per_trajectory": 12,
            "total_steps": 0,
            "writes_applied": 0,
            "writes_noop_full": 0,
            "deletes_applied": 0,
            "deletes_noop_underflow": 0,
            "compactions_applied": 0,
            "compactions_skipped": 0,
            "midrun_snapshot_roundtrips_matched": 0,
            "negative_controls_rejected": 0,
            "mutation_checks_caught": 0,
        }
        traj_digest_list = []

        for t_idx in range(400):
            cap = rng.choice([0, 1, 3, 5, 10, 100, 10_000, U64_MAX])
            min_tomb = rng.choice([1, 2, 5])
            ops = []
            for s_idx in range(12):
                kind = rng.choice(["write", "delete", "compact"])
                if cap == U64_MAX:
                    amt = rng.choice([0, 1, 2, 10, 10**9, U64_MAX // 4, U64_MAX])
                else:
                    amt = rng.randint(0, cap + 2)
                ops.append((kind, amt))

            def run_seq(state, seq_ops, take_snap_at: int | None = None):
                lv, tb, sl, sq = state
                snap_bytes = None
                for i, (kind, amt) in enumerate(seq_ops):
                    ext_stats["total_steps"] += 1 if take_snap_at is not None else 0
                    sl += 1
                    changed = False
                    if kind == "write":
                        nlv, _ = call_both("write_live", lv, tb, cap, amt)
                        if nlv != lv:
                            changed = True
                            if take_snap_at is not None:
                                ext_stats["writes_applied"] += 1
                        elif take_snap_at is not None:
                            ext_stats["writes_noop_full"] += 1
                        lv = nlv
                    elif kind == "delete":
                        nlv, _ = call_both("delete_to_tombstone_live", lv, tb, cap, amt)
                        ntb, _ = call_both("delete_to_tombstone_tombstones", lv, tb, cap, amt)
                        if nlv != lv or ntb != tb:
                            changed = True
                            if take_snap_at is not None:
                                ext_stats["deletes_applied"] += 1
                        elif take_snap_at is not None:
                            ext_stats["deletes_noop_underflow"] += 1
                        lv, tb = nlv, ntb
                    else:
                        ok, _ = call_both("compact_allowed", lv, tb, cap, min_tomb)
                        if ok:
                            nlv, _ = call_both("compact_live", lv, tb, cap, min_tomb)
                            ntb, _ = call_both("compact_tombstones", lv, tb, cap, min_tomb)
                            assert nlv == lv and ntb == 0
                            changed = True
                            if take_snap_at is not None:
                                ext_stats["compactions_applied"] += 1
                        elif take_snap_at is not None:
                            ext_stats["compactions_skipped"] += 1
                        lv, tb = (lv, 0) if ok else (lv, tb)
                    sq, _ = call_both("snapshot_seq_next", sq, changed)
                    assert call_both("storage_consistent", lv, tb, cap)[0] is True
                    if take_snap_at is not None and i == take_snap_at:
                        env = make_snapshot_envelope(1, sl, sq, lv, tb, cap)
                        snap_path = work / f"snap_{t_idx}.json"
                        snap_path.write_bytes(canonical(env))
                        snap_bytes = snap_path.read_bytes()
                return (lv, tb, sl, sq), snap_bytes

            # Uninterrupted run
            full_final, mid_bytes = run_seq((0, 0, 0, 0), ops, take_snap_at=5)
            assert mid_bytes is not None

            # Restore from disk snapshot at step 5 and run steps 6..11
            ok, reason = validate_snapshot_bytes(mid_bytes, prev_slot=0, call_both=call_both)
            assert ok and reason == "ok", f"Valid mid-run snapshot rejected: {reason}"
            p = json.loads(mid_bytes.decode("utf-8"))["payload"]
            resumed_final, _ = run_seq((p["live"], p["tombstones"], p["slot"], p["seq"]), ops[6:], take_snap_at=None)
            assert resumed_final == full_final, f"Snapshot resume mismatch: {resumed_final} != {full_final}"
            # Also verify .crust tag matches Python ref tag
            got_tag, _ = call_both("snapshot_integrity_tag", 1, full_final[2], full_final[3], full_final[0], full_final[1], cap)
            assert got_tag == ref_tag(1, full_final[2], full_final[3], full_final[0], full_final[1], cap)
            ext_stats["midrun_snapshot_roundtrips_matched"] += 1
            traj_digest_list.append([cap, min_tomb, list(ops), list(full_final), got_tag])

        ext_fixture_sha = sha256_bytes(canonical(traj_digest_list))

        # ------------------------------------------------------------------
        # 5. Ten negative / corrupted snapshot refusal controls
        # ------------------------------------------------------------------
        good_env = make_snapshot_envelope(1, 10, 4, 3, 2, 7)
        neg_cases = []

        # (1) tampered live without updating sha256
        e1 = json.loads(canonical(good_env))
        e1["payload"]["live"] = 4
        neg_cases.append(("tampered_live_sha256", canonical(e1), 10, "sha256_mismatch"))

        # (2) tampered tombstones with sha256 updated but old integrity_tag
        e2 = json.loads(canonical(good_env))
        e2["payload"]["tombstones"] = 3
        e2["payload_sha256"] = sha256_bytes(canonical(e2["payload"]))
        neg_cases.append(("tampered_tombstones_tag", canonical(e2), 10, "integrity_tag_mismatch"))

        # (3) live + tombstones > capacity (valid sha256 + valid tag)
        neg_cases.append(("overflow_capacity_sum", canonical(make_snapshot_envelope(1, 10, 4, 5, 4, 7)), 10, "storage_invariant_violation"))

        # (4) live > capacity (valid sha256 + valid tag)
        neg_cases.append(("live_gt_capacity", canonical(make_snapshot_envelope(1, 10, 4, 8, 0, 7)), 10, "storage_invariant_violation"))

        # (5) unsupported schema_version = 2
        neg_cases.append(("unknown_schema_version_2", canonical(make_snapshot_envelope(2, 10, 4, 3, 2, 7)), 10, "unsupported_schema_version"))

        # (6) slot rollback (slot 9 < prev_slot 10)
        neg_cases.append(("slot_rollback", canonical(make_snapshot_envelope(1, 9, 4, 3, 2, 7)), 10, "slot_rollback"))

        # (7) missing required field
        e7 = json.loads(canonical(good_env))
        del e7["payload"]["capacity"]
        e7["payload_sha256"] = sha256_bytes(canonical(e7["payload"]))
        neg_cases.append(("missing_capacity_field", canonical(e7), 10, "missing_field:capacity"))

        # (8) truncated/malformed JSON
        neg_cases.append(("malformed_json", b'{"payload":{"live":3', 10, "malformed_json"))

        # (9) negative integer in field
        e9 = json.loads(canonical(good_env))
        e9["payload"]["live"] = -1
        e9["payload_sha256"] = sha256_bytes(canonical(e9["payload"]))
        neg_cases.append(("negative_live", canonical(e9), 10, "invalid_u64:live"))

        # (10) boolean disguised as int field
        e10 = json.loads(canonical(good_env))
        e10["payload"]["slot"] = True
        e10["payload_sha256"] = sha256_bytes(canonical(e10["payload"]))
        neg_cases.append(("bool_slot_type", canonical(e10), 10, "invalid_u64:slot"))

        neg_results = []
        for label, raw, prev_sl, expected_reason in neg_cases:
            ok, reason = validate_snapshot_bytes(raw, prev_slot=prev_sl, call_both=call_both)
            assert not ok and reason == expected_reason, f"{label}: got {(ok, reason)}, expected {(False, expected_reason)}"
            neg_results.append({"case": label, "rejected_reason": reason})
            ext_stats["negative_controls_rejected"] += 1

        # ------------------------------------------------------------------
        # 6. Four mutation controls proving checks catch real bugs
        # ------------------------------------------------------------------
        mut_caught = 0
        # M1: breaking storage_consistent to allow tombstones > capacity - live
        m1 = src.replace("tombstones <= capacity - live", "tombstones <= capacity")
        assert m1 != src
        if interp.call(interp.load_module(m1), "storage_consistent", 5, 4, 7) is True:
            mut_caught += 1
        # M2: losing 1 live record during compaction
        m2 = src.replace("assert(compact_allowed(live, tombstones, capacity, min_tombstones));\n    live",
                         "assert(compact_allowed(live, tombstones, capacity, min_tombstones));\n    live - 1")
        assert m2 != src
        if interp.call(interp.load_module(m2), "compact_live", 3, 2, 7, 1) != 3:
            mut_caught += 1
        # M3: allowing slot rollback in snapshot_compatible
        m3 = src.replace("slot >= prev_slot", "slot + 1 >= prev_slot")
        assert m3 != src
        if interp.call(interp.load_module(m3), "snapshot_compatible", 1, 3, 2, 7, 9, 10) is True:
            mut_caught += 1
        # M4: write_live ignoring tombstones when computing avail
        m4 = src.replace("let avail = capacity - live - tombstones;", "let avail = capacity - live;")
        assert m4 != src
        if interp.call(interp.load_module(m4), "write_live", 3, 4, 7, 1) != 3:
            mut_caught += 1
        assert mut_caught == 4
        ext_stats["mutation_checks_caught"] = mut_caught

    crust_rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True, capture_output=True, text=True).stdout.strip()
    lean_present = shutil.which("lean") is not None
    z3_present = shutil.which("z3") is not None

    receipt = {
        "schema": "crust-cv01/state-storage-receipt/v1",
        "slot": "CV-01",
        "issue": 859,
        "command": "python3 -B research/crust-client/state-storage/replay_storage.py",
        "crust_base_commit": crust_rev,
        "compiler_sha256": comp_sha,
        "compiler_matches_pr45_pin": comp_pin_matches,
        "upstream_pr45_reference": {
            "repo": "https://github.com/Solizardking/lean-solana-client",
            "pr": 45,
            "commit": PR45_COMMIT,
            "license": "MIT",
            "preserved_file_sha256": PR45_FILE_SHA256,
            "historical_fixture_sha256_matched": pr45_fixture_sha,
        },
        "toolchain": {
            "python": sys.version.split()[0],
            "crustcli_check": chk.stdout.strip() or "ok",
            "lean_on_path": lean_present,
            "z3_on_path": z3_present,
            "backends_executed": ["compiler.interp", "crust compile --target python"],
            "sbpf_compiled": False,
            "llvm_native_compiled": False,
        },
        "artifact_sha256": {
            "state_storage.crust": sha256_file(CRUST_FILE),
            "generated_python_sha256": gen_sha,
            "replay_storage.py": sha256_file(Path(__file__)),
            "extended_fixture_sha256": ext_fixture_sha,
        },
        "pr45_baseline_replay": {
            "sequences": len(pr45_cases),
            "steps": len(pr45_cases) * 3,
            "comparisons": pr45_checks,
            "snapshot_roundtrips": len(pr45_cases) * 3,
            "mismatches": 0,
            "fixture_sha256": pr45_fixture_sha,
        },
        "extended_storage_replay": ext_stats,
        "negative_control_results": neg_results,
        "limits": [
            "Model-level verification only (Crust interpreter + generated Python backend); NOT compiled to sBPF ELF or LLVM native object.",
            "No Lean 4 kernel proof or Z3 proof claimed here (lean and z3 were not on PATH on this machine).",
            "snapshot_integrity_tag is a non-cryptographic rolling modulo-prime checksum inside .crust for accidental-corruption demos; the external SHA-256 envelope is a consistency/integrity digest only, NOT authentication (no signatures, MAC, or signer identity).",
            "snapshot_seq_next tracks a monotonic sequence counter across state transitions (trapping on U64_MAX overflow when changed), but snapshot_compatible only checks slot >= prev_slot when restoring — it does NOT verify sequence monotonicity on restore. Neither models a real validator, slot clock, or consensus.",
            "Fictional local u64 record/tombstone bookkeeping only; no Solana account database, validator runtime, consensus, network, signing, wallets, transactions, or funds.",
        ],
    }

    if args.write_receipt:
        RECEIPT_FILE.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({
        "pr45_fixture_sha256_matched": pr45_fixture_sha == PR45_EXPECTED_FIXTURE_SHA256,
        "pr45_sequences": len(pr45_cases),
        "pr45_steps": len(pr45_cases) * 3,
        "pr45_comparisons": pr45_checks,
        "extended_fixture_sha256": ext_fixture_sha,
        **ext_stats,
        "receipt_sha256_preview": sha256_bytes((json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
