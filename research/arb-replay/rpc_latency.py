"""Bounded, read-only RPC service benchmark. No transaction or pool data."""
import getpass
import json
import os
import statistics
import time
import urllib.parse
import urllib.request

N = 20

def probe(url, request_id):
    payload = json.dumps({"jsonrpc":"2.0","id":request_id,"method":"getSlot",
                          "params":[{"commitment":"finalized"}]}).encode()
    req = urllib.request.Request(url, data=payload,
                                 headers={"Content-Type":"application/json"})
    start = time.perf_counter_ns()
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            obj = json.load(response)
        elapsed = (time.perf_counter_ns()-start)/1e6
        if obj.get("id") != request_id or "error" in obj or type(obj.get("result")) is not int:
            return None
        return elapsed
    except (OSError, ValueError):
        return None

def main():
    key = os.environ.get("HELIUS_API_KEY") or getpass.getpass("Helius API key (local only): ")
    if not key:
        raise SystemExit("No key provided")
    targets = {"helius": "https://mainnet.helius-rpc.com/?" + urllib.parse.urlencode({"api-key":key}),
               "public_rpc": "https://api.mainnet-beta.solana.com"}
    times = {name: [] for name in targets}
    for i in range(N):
        # Alternate provider ordering to avoid a fixed ordering bias.
        order = list(targets) if i % 2 == 0 else list(reversed(targets))
        for name in order:
            t = probe(targets[name], i+1)
            if t is not None:
                times[name].append(t)
            time.sleep(1)
    report = {"method":"getSlot","commitment":"finalized","attempts_per_provider":N,
              "scope":"HTTP request plus response JSON parse latency; not feed lead or transaction performance",
              "providers":{}}
    for name, values in times.items():
        ordered = sorted(values)
        report["providers"][name] = {"success":len(values),"failed":N-len(values),
            "median_ms":round(statistics.median(values),3) if values else None,
            "p90_ms":round(ordered[(9*len(ordered)+9)//10-1],3) if values else None}
    print(json.dumps(report, indent=2))
if __name__ == "__main__":
    main()
