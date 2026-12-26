#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PERPS-03 independent replay-receipt verification (offline, fictional only).

Runs research/crust-perps/replay.py as fresh subprocesses and checks, from
outside that program:

- two fresh positive replays are byte-identical, also under a different
  PYTHONHASHSEED, and the receipt's source/model/artifact labels are
  distinct with hashes that recompute from the files on disk;
- the shipped negative bundle passes twice byte-identically, each case
  reporting ok:false with its expected structured failure code;
- boundary tapes generated here (not shipped fixtures): equal timestamps
  allowed, reversed timestamps rejected, duplicate/zero/gapped sequence
  rejected, timestamp at the bound allowed and bound+1 rejected, exactly
  MAX_EVENTS events allowed and MAX_EVENTS+1 rejected, and an input file
  over the 65536-byte bound rejected;
- negative controls: mutating one event changes the tape hash and the
  receipt, and a tampered final book does not match a fresh replay.

No network, keys, signing, trading, or deployment. Exit 0 only if every
check passes. Prints a JSON summary; --write-results also writes
results.json next to this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERPS = HERE.parent
REPO = PERPS.parent.parent
REPLAY = PERPS / "replay.py"
MAX_EVENTS = 64
MAX_TS_MS = 1_000_000_000
MAX_INPUT_BYTES = 65536

checks: list[dict] = []


def check(name: str, passed: bool, detail: str) -> None:
    checks.append({"name": name, "passed": bool(passed), "detail": detail})
    print(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"),
                      sort_keys=True).encode("utf-8")


def run_replay(args: list[str], hashseed: str | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if hashseed is not None:
        env["PYTHONHASHSEED"] = hashseed
    return subprocess.run([sys.executable, str(REPLAY), *args],
                          capture_output=True, cwd=REPO, env=env, timeout=120)


def event(seq: int, ts_ms: int, kind: str = "fee_accrue", lots: int = 1,
          ticks: int = 1, fee_bps: int = 0) -> dict:
    return {"schema": "crust-perps-event/v1", "seq": seq, "ts_ms": ts_ms,
            "kind": kind, "lots": lots, "ticks": ticks, "fee_bps": fee_bps,
            "funding_ppm": 0, "funding_dir": 0}


def tape(events: list[dict]) -> dict:
    return {"schema": "crust-perps-replay/v1", "market_id": "FICT:PERPS03-VERIFY",
            "label": "synthetic-offline",
            "initial": {"long_cash": 500000, "short_cash": 500000, "fee_pot": 0},
            "events": events}


def replay_obj(obj: dict, tmp: Path, name: str) -> tuple[int, dict | None, bytes]:
    path = tmp / name
    path.write_text(json.dumps(obj), encoding="utf-8")
    proc = run_replay([str(path)])
    try:
        return proc.returncode, json.loads(proc.stdout), proc.stdout
    except (ValueError, UnicodeDecodeError):
        return proc.returncode, None, proc.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-results", action="store_true")
    args = parser.parse_args()

    # 1. Two fresh positive replays, byte-identical, hashseed-independent.
    r1 = run_replay([])
    r2 = run_replay([], hashseed="12345")
    check("positive-exit", r1.returncode == 0 and r2.returncode == 0,
          f"exit codes {r1.returncode}/{r2.returncode}")
    check("positive-byte-identical", r1.stdout == r2.stdout and len(r1.stdout) > 0,
          f"sha256 {sha256(r1.stdout)} both runs, {len(r1.stdout)} bytes")
    rec = json.loads(r1.stdout)
    check("positive-ok", rec["ok"] is True and rec["events_applied"] == 3
          and rec["failures"] == [],
          f"ok={rec['ok']} applied={rec['events_applied']} final={rec['final']}")
    # Canonical re-serialization of the parsed receipt is stable.
    check("receipt-canonical-stable",
          canonical(json.loads(canonical(rec))) == canonical(rec),
          f"canonical sha256 {sha256(canonical(rec))}")

    # 2. Source/model/artifact labels distinct; hashes recompute from disk.
    src, model, art = rec["source"], rec["model"], rec["artifact"]
    check("labels-distinct",
          set(src) == {"accounting_crust_sha256", "events_crust_sha256",
                       "integer_ref_sha256"}
          and set(model) == {"kind", "engine"}
          and set(art) == {"tape_sha256", "receipt_note"}
          and rec["label"] == "synthetic-offline",
          f"source={sorted(src)} model={sorted(model)} artifact={sorted(art)}")
    recomputed = {
        "accounting_crust_sha256": sha256((PERPS / "models/accounting.crust").read_bytes()),
        "events_crust_sha256": sha256((PERPS / "models/events.crust").read_bytes()),
        "integer_ref_sha256": sha256((PERPS / "reference/integer_ref.py").read_bytes()),
    }
    check("source-hashes-recompute", src == recomputed,
          "; ".join(f"{k}={v[:16]}…" for k, v in sorted(recomputed.items())))
    shipped = json.loads((PERPS / "fixtures/synthetic_tape.json").read_text())
    check("tape-hash-recomputes",
          art["tape_sha256"] == sha256(canonical(shipped)),
          f"tape_sha256 {art['tape_sha256']}")

    # 3. Shipped negative bundle: twice, byte-identical, expected codes.
    n1 = run_replay(["--negative"])
    n2 = run_replay(["--negative"], hashseed="999")
    check("negative-byte-identical",
          n1.returncode == 0 and n1.stdout == n2.stdout,
          f"sha256 {sha256(n1.stdout)} both runs")
    bundle = json.loads(n1.stdout)
    cases_ok = bundle["passed"] is True and all(
        c["ok"] and c["got_code"] == c["expect_code"]
        and c["receipt"]["ok"] is False for c in bundle["cases"])
    check("negative-cases", cases_ok,
          ", ".join(f"{c['id']}={c['got_code']}" for c in bundle["cases"]))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        def expect(name: str, obj: dict, want_ok: bool, want_code: str | None) -> dict | None:
            code, got, _ = replay_obj(obj, tmp, f"{name}.json")
            if want_ok:
                ok = code == 0 and got is not None and got["ok"] is True
                detail = f"exit={code} applied={got and got['events_applied']}"
            else:
                got_code = got["failures"][0]["code"] if got and got["failures"] else None
                ok = code != 0 and got is not None and got["ok"] is False \
                    and got_code == want_code
                detail = f"exit={code} code={got_code} want={want_code}"
            check(name, ok, detail)
            return got

        # 4. Boundary tapes generated here.
        expect("equal-timestamps-allowed",
               tape([event(1, 1500), event(2, 1500), event(3, 1500)]), True, None)
        expect("reversed-timestamp-rejected",
               tape([event(1, 1600), event(2, 1599)]), False, "timestamp_order")
        expect("duplicate-seq-rejected",
               tape([event(1, 1500), event(1, 1600)]), False, "seq_gap")
        expect("seq-zero-rejected",
               tape([event(0, 1500)]), False, "seq_zero")
        expect("seq-gap-mid-tape-rejected",
               tape([event(1, 1500), event(3, 1600)]), False, "seq_gap")
        expect("timestamp-at-bound-allowed",
               tape([event(1, MAX_TS_MS)]), True, None)
        expect("timestamp-above-bound-rejected",
               tape([event(1, MAX_TS_MS + 1)]), False, "timestamp_bound")
        expect("max-events-allowed",
               tape([event(i + 1, 1000 + i) for i in range(MAX_EVENTS)]), True, None)
        expect("max-events-plus-one-rejected",
               tape([event(i + 1, 1000 + i) for i in range(MAX_EVENTS + 1)]),
               False, "event_bound")

        # Input-size bound: valid tape padded past 65536 bytes is rejected
        # before parsing. Observed behaviour: nonzero exit with the bound
        # message on stderr (not a structured receipt) — recorded as-is.
        big = tmp / "oversize.json"
        big.write_text(json.dumps(tape([event(1, 1500)])) + " " * MAX_INPUT_BYTES,
                       encoding="utf-8")
        proc = run_replay([str(big)])
        check("oversize-input-rejected",
              proc.returncode != 0 and b"input exceeds bounded size" in proc.stderr,
              f"exit={proc.returncode} size={big.stat().st_size} bytes, "
              "rejected pre-parse with bound message on stderr")

        # 5. Negative controls: mutation and tampering are detectable.
        base = tape([event(1, 1500, lots=20, ticks=50, fee_bps=25)])
        mutated = tape([event(1, 1500, lots=21, ticks=50, fee_bps=25)])
        _, rec_base, raw_base = replay_obj(base, tmp, "base.json")
        _, rec_mut, raw_mut = replay_obj(mutated, tmp, "mutated.json")
        check("mutation-changes-receipt",
              raw_base != raw_mut
              and rec_base["artifact"]["tape_sha256"]
              != rec_mut["artifact"]["tape_sha256"],
              f"tape {rec_base['artifact']['tape_sha256'][:16]}… -> "
              f"{rec_mut['artifact']['tape_sha256'][:16]}…")
        tampered = json.loads(json.dumps(rec_base))
        tampered["final"]["long_cash"] += 1
        _, rec_fresh, _ = replay_obj(base, tmp, "base-again.json")
        check("tampered-final-detected",
              tampered["final"] != rec_fresh["final"]
              and rec_fresh == rec_base,
              f"tampered long_cash={tampered['final']['long_cash']} vs "
              f"fresh {rec_fresh['final']['long_cash']}")

    passed = all(c["passed"] for c in checks)
    summary = {
        "schema": "perps-03-verification/v1",
        "label": "synthetic-offline",
        "passed": passed,
        "checks_passed": sum(c["passed"] for c in checks),
        "checks_total": len(checks),
        "python_version": sys.version.split()[0],
        "positive_receipt_sha256": sha256(r1.stdout),
        "negative_bundle_sha256": sha256(n1.stdout),
        "final_book": rec["final"],
        "checks": checks,
        "limits": [
            "Offline fictional replay only; no network, signing, trading, or deployment.",
            "Oversize input is rejected pre-parse with a stderr message and nonzero "
            "exit, not a structured receipt (observed, not changed here).",
            "A matching receipt hash shows repeatability of this replay, not "
            "correctness of any deployed code.",
        ],
    }
    print(json.dumps({k: summary[k] for k in
                      ("passed", "checks_passed", "checks_total")}, indent=2))
    if args.write_results:
        out = HERE / "results.json"
        out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        print(f"wrote {out}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
