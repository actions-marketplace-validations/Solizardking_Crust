#!/usr/bin/env python3
"""Pinned crust-client microbenchmarks on fixed synthetic inputs. Offline only.

Measures, separately:
  * deterministic transcript serialization (canonical JSON) and comparison;
  * bounded message parsing (the transcript loader, including its size limit);
  * an in-memory bounded single-producer/single-consumer queue model
    (pure Python, single thread: a model of SPSC hand-off, not futex IPC);
  * prove-once of the fixed fixture, then verify-pinned-ELF replay without Z3;
  * cold startup of ``client.py replay`` and ``client.py check`` as fresh processes;
  * peak RSS of this process and of those child processes;
  * artifact footprint (ELF bytes, receipt bytes, transcript bytes).

No network, RPC, peers, wallet, signing or validator. Timings depend on the
machine; every non-timing output is digested so two runs can be compared.

usage: bench_client.py [--repeats N] [--queue-messages N] [--out FILE]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
CLIENT_DIR = HERE.parent
ROOT = CLIENT_DIR.parents[1]
sys.path[:0] = [str(CLIENT_DIR), str(ROOT), str(ROOT / "sdk/python")]

import client  # noqa: E402
import transcripts  # noqa: E402

CANDIDATE_PIN = "d81ac2aa6b23fa81c2394298ec7cef5944534a24ec221cf602afad801cd8adc3"
REFERENCE_PIN = "993bbf0f298a37f15f3d3ec53c0fdc059ec648053b61154ac62f7ffddff818b4"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stats(samples):
    s = sorted(samples)
    return {
        "repeats": len(s),
        "median_ms": round(statistics.median(s) * (10 ** 3), 4),
        "min_ms": round(s[0] * (10 ** 3), 4),
        "max_ms": round(s[-1] * (10 ** 3), 4),
    }


def time_loop(fn, repeats):
    out = []
    result = None
    for _ in range(repeats):
        t = time.perf_counter()
        result = fn()
        out.append(time.perf_counter() - t)
    return stats(out), result


def child_cold_start(command, repeats):
    walls, rss = [], []
    outputs = set()
    env = dict(os.environ)
    for _ in range(repeats):
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        t = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(CLIENT_DIR / "client.py"), command],
            cwd=ROOT, env=env, capture_output=True, check=False)
        walls.append(time.perf_counter() - t)
        after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        rss.append(max(before, after))
        if proc.returncode != 0:
            raise SystemExit(f"client.py {command} failed: {proc.stderr.decode()[-400:]}")
        outputs.add(sha(proc.stdout))
    return stats(walls), max(rss), sorted(outputs)


def queue_push(queue, value, capacity):
    """Push ``value`` if the queue is below ``capacity``. Refuse without evicting."""
    if len(queue) >= capacity:
        return False
    queue.append(value)
    return True


def queue_model(messages, capacity):
    """Bounded in-memory SPSC hand-off model: producer pushes, consumer pops in order."""
    q = collections.deque()
    pushed = popped = refused_full = 0
    digest = hashlib.sha256()
    pending = 0
    t = time.perf_counter()
    while popped < messages:
        if pending < messages:
            if queue_push(q, pending, capacity):
                pending += 1
                pushed += 1
            else:
                # The push was refused because the queue is full: count it
                # before draining, so measured-loop backpressure is reported.
                refused_full += 1
                if q:
                    value = q.popleft()
                    digest.update(value.to_bytes(8, "little"))
                    popped += 1
        elif q:
            value = q.popleft()
            digest.update(value.to_bytes(8, "little"))
            popped += 1
        else:
            refused_full += 1
    elapsed = time.perf_counter() - t
    # Fill to capacity, then one extra push must be refused and must not evict.
    full = collections.deque()
    for i in range(capacity):
        if not queue_push(full, i, capacity):
            raise SystemExit("queue refused a push before it was full")
    snapshot = list(full)
    overflow_refused = not queue_push(full, capacity, capacity)
    if overflow_refused:
        refused_full += 1
    bound_enforced = (overflow_refused and list(full) == snapshot
                      and len(full) == capacity and 0 in full)
    return {
        "messages": messages,
        "capacity": capacity,
        "pushed": pushed,
        "popped": popped,
        "refused_full": refused_full,
        "order_sha256": digest.hexdigest(),
        "bound_enforced": bound_enforced,
        "overflow_refused": overflow_refused,
        "overflow_kept_order": list(full) == snapshot,
        "seconds": elapsed,
    }


def load_refused(path, pin, producer):
    try:
        transcripts.load(path, pin, producer)
    except ValueError:
        return True
    return False


def transcript_negative_controls(candidate_bytes, candidate_path):
    """Gates in ``transcripts.load``: size, canonical JSON, producer, pin."""
    oversized = b"x" * (transcripts.MAX_BYTES + 1)
    noncanonical = json.dumps(json.loads(candidate_bytes), indent=4, sort_keys=True).encode() + b"\n"
    with tempfile.TemporaryDirectory() as tmp:
        over_path = Path(tmp) / "oversized.json"
        bad_json = Path(tmp) / "noncanonical.json"
        over_path.write_bytes(oversized)
        bad_json.write_bytes(noncanonical)
        return {
            "wrong_pin_refused": load_refused(candidate_path, "0" * 64, "local-crust-litesvm"),
            "oversize_refused": load_refused(over_path, sha(oversized), "local-crust-litesvm"),
            "noncanonical_refused": load_refused(bad_json, sha(noncanonical), "local-crust-litesvm"),
            "producer_mismatch_refused": load_refused(
                candidate_path, CANDIDATE_PIN, "python-integer-reference"),
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repeats", type=int, default=20)
    ap.add_argument("--cold-repeats", type=int, default=5)
    ap.add_argument("--queue-messages", type=int, default=160000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    candidate_bytes = (CLIENT_DIR / "candidate-transcript.json").read_bytes()
    reference_bytes = (CLIENT_DIR / "reference-transcript.json").read_bytes()
    receipt_bytes = (CLIENT_DIR / "receipt.json").read_bytes()
    if sha(candidate_bytes) != CANDIDATE_PIN or sha(reference_bytes) != REFERENCE_PIN:
        raise SystemExit("checked-in transcripts do not match their pins")

    cand = json.loads(candidate_bytes)
    ref = json.loads(reference_bytes)
    ser_c, cand_out = time_loop(lambda: transcripts.canonical(cand), args.repeats)
    ser_r, ref_out = time_loop(lambda: transcripts.canonical(ref), args.repeats)
    deterministic = (cand_out == candidate_bytes and ref_out == reference_bytes
                     and transcripts.canonical(cand) == transcripts.canonical(cand))

    with tempfile.TemporaryDirectory() as tmp:
        cp = Path(tmp) / "candidate.json"
        rp = Path(tmp) / "reference.json"
        cp.write_bytes(candidate_bytes)
        rp.write_bytes(reference_bytes)
        parse_c, _ = time_loop(lambda: transcripts.load(cp, CANDIDATE_PIN, "local-crust-litesvm"), args.repeats)
        parse_r, _ = time_loop(lambda: transcripts.load(rp, REFERENCE_PIN, "python-integer-reference"), args.repeats)
        cmp_stats, matched = time_loop(
            lambda: transcripts.compare(cp, rp, CANDIDATE_PIN, REFERENCE_PIN), args.repeats)
        negatives = transcript_negative_controls(candidate_bytes, cp)

    q = queue_model(args.queue_messages, 1024)
    q_seconds = q.pop("seconds")

    prove_repeats = max(1, min(args.repeats, 5))
    prove_stats, proved = time_loop(client.prove_once, prove_repeats)
    pinned_stats, pinned = time_loop(client.replay_pinned, prove_repeats)

    cold_replay, rss_replay, out_replay = child_cold_start("replay", args.cold_repeats)
    cold_check, rss_check, out_check = child_cold_start("check", args.cold_repeats)

    receipt = json.loads(receipt_bytes)
    result = {
        "schema": "crust-client/bench-client/v1",
        "scope": "fixed synthetic piggy-bank fixture; offline; not a validator, RPC client or network benchmark",
        "environment": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "timing_ms": {
            "serialize_candidate": ser_c,
            "serialize_reference": ser_r,
            "parse_candidate": parse_c,
            "parse_reference": parse_r,
            "compare": cmp_stats,
            "prove_once": prove_stats,
            "replay_pinned_elf": pinned_stats,
            "cold_start_replay": cold_replay,
            "cold_start_check": cold_check,
        },
        "queue_model": {
            **q,
            "elapsed_ms": round(q_seconds * (10 ** 3), 4),
            "messages_per_second": round(q["messages"] / q_seconds) if q_seconds else None,
            "note": "pure-Python single-thread model of bounded SPSC hand-off; not futex IPC and not comparable to lean-solana-client IPC numbers",
        },
        "memory_kib": {
            "self_peak_rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "child_peak_rss_replay": rss_replay,
            "child_peak_rss_check": rss_check,
        },
        "footprint_bytes": {
            "elf": receipt["elf_bytes"],
            "receipt_json": len(receipt_bytes),
            "candidate_transcript": len(candidate_bytes),
            "reference_transcript": len(reference_bytes),
        },
        "deterministic_outputs": {
            "candidate_transcript_sha256": sha(cand_out),
            "reference_transcript_sha256": sha(ref_out),
            "serialization_matches_checked_in": deterministic,
            "compare_matched_transitions": matched,
            **negatives,
            "cold_replay_stdout_sha256": out_replay,
            "cold_check_stdout_sha256": out_check,
            "receipt_sha256": sha(receipt_bytes),
            "elf_sha256": receipt["elf_sha256"],
            "queue_order_sha256": q["order_sha256"],
            "queue_refused_full": q["refused_full"],
            "prove_once_elf_sha256": proved.sha256,
            "replay_pinned_elf_sha256": pinned["elf_sha256"],
            "replay_pinned_matches_receipt_steps": pinned["steps"] == receipt["steps"],
        },
    }
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)


if __name__ == "__main__":
    main()
