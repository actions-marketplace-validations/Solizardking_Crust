"""Offline synthetic record throughput benchmark, not a Solana decoder."""
import hashlib
import json
import platform
import statistics
import struct
import time
from pathlib import Path

RECORD = struct.Struct("<BQQ")
N = 1_100_000
BATCH = 1_000

def fixture(i):
    return i % 3, i + 1, (i * 17) % 1_000_001

def records():
    return b"".join(RECORD.pack(*fixture(i)) for i in range(N))

def decode_batch(data):
    if len(data) % RECORD.size:
        raise ValueError("incomplete fictional record")
    return list(RECORD.iter_unpack(data))

def main():
    data = records()
    durations = []
    for _ in range(5):
        start = time.perf_counter_ns()
        count, mismatch, batches = 0, 0, 0
        for offset in range(0, len(data), BATCH * RECORD.size):
            batch = decode_batch(data[offset:offset+BATCH*RECORD.size])
            for kind, sequence, value in batch:
                mismatch += (kind, sequence, value) != fixture(count)
                count += 1
            batches += 1
        durations.append(time.perf_counter_ns()-start)
        assert count == N and mismatch == 0
    try:
        decode_batch(data[:RECORD.size-1])
    except ValueError:
        malformed_rejected = True
    else:
        malformed_rejected = False
    assert malformed_rejected
    print(json.dumps({"scope":"fictional fixed-width records; includes independent per-record comparison; not mainnet or Solana transactions",
      "machine":platform.machine(),"python":platform.python_version(),"records":count,"batches":batches,
      "mismatches":mismatch,"malformed_rejected":malformed_rejected,
      "fixture_sha256":hashlib.sha256(data).hexdigest(),"repeats":len(durations),
      "median_ms":statistics.median(durations)/1e6,
      "records_per_second":N/(statistics.median(durations)/1e9)},indent=2))

if __name__=="__main__":
    main()
