"""Separate synthetic decoder timing from correctness and allocation measurement."""
import json
import math
import platform
import statistics
import time
import tracemalloc
from bench import BATCH, N, RECORD, decode_batch, fixture, records

def percentile(xs, p):
    return sorted(xs)[max(0, math.ceil(len(xs) * p) - 1)]

def main():
    data = records()
    batches = [data[i:i+BATCH*RECORD.size] for i in range(0, len(data), BATCH*RECORD.size)]
    reference = [fixture(i) for i in range(N)]
    flat = [record for batch in batches for record in decode_batch(batch)]
    assert flat == reference
    del reference, flat
    measurements = []
    for _ in range(7):
        runs = []
        whole = time.perf_counter_ns()
        for batch in batches:
            start = time.perf_counter_ns()
            decoded = decode_batch(batch)
            runs.append(time.perf_counter_ns()-start)
            assert len(decoded) == BATCH
        measurements.append((time.perf_counter_ns()-whole, runs))
    batch_ns = [ns for _, times in measurements for ns in times]
    tracemalloc.start()
    for batch in batches:
        decoded = decode_batch(batch)
        assert len(decoded) == BATCH
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    out = {"scope":"fictional fixed-width host records only",
           "machine":platform.machine(),"python":platform.python_version(),
           "records":N,"batches":len(batches),"repeats":len(measurements),
           "decode_only_batch_median_us":statistics.median(batch_ns)/1000,
           "decode_only_batch_p90_us":percentile(batch_ns,.9)/1000,
           "whole_loop_median_ms":statistics.median(x for x,_ in measurements)/1e6,
           "decode_alloc_peak_bytes":peak,"correctness_before_timing":True,
           "memory_excludes_prebuilt_fixture":True}
    print(json.dumps(out,indent=2))

if __name__=="__main__":
    main()
