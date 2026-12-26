#!/usr/bin/env python3
"""Crust Net P0 end-to-end local driver.

Builds the C/OpenSSL adapter twice (repeatable-hash check), generates a
disposable local test CA in a temporary directory, starts the loopback TLS 1.3
fixture service, runs the fixture/negative-control cases, feeds adapter
metadata into the Crust accounting module (interpreter), runs the differential
suite and the Lean 4.36.0 model proof, runs the paired shuffled benchmark, and
writes receipt.json. Strictly local: no external host is contacted.
"""
import hashlib
import json
import os
import platform
import random
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from compiler.interp import call, load_module  # noqa: E402

MAX_BODY = 4096
TOTAL_BUDGET = 65536
MAX_REQUESTS = 64
MODULE = load_module((HERE / "net_account.crust").read_text())
CFLAGS = ["-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wl,--build-id=none"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def version(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()[0]
    except Exception as e:  # noqa: BLE001
        return f"unavailable: {e}"


def build(outdir):
    Path(outdir).mkdir()
    out = Path(outdir) / "crust_net_adapter"
    subprocess.run(["gcc", *CFLAGS, "-o", str(out), str(HERE / "adapter" / "crust_net_adapter.c"),
                    "-lssl", "-lcrypto"], check=True)
    return out


def crust(fn, *args):
    return call(MODULE, fn, *args)


class Fixture:
    def __init__(self, cert, key):
        self.p = subprocess.Popen([sys.executable, str(HERE / "fixture_server.py"), str(cert), str(key)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.info = json.loads(self.p.stdout.readline())
        self.port = self.info["port"]

    def close(self):
        self.p.terminate()
        self.p.wait(timeout=5)


def adapter(binary, port, path, ca, timeout_ms=5000, cancel_after_ms=None, extra=()):
    cmd = [str(binary), "--port", str(port), "--path", path, "--cafile", str(ca),
           "--max-body", str(MAX_BODY), "--timeout-ms", str(timeout_ms), *extra]
    if cancel_after_ms is not None:
        cmd += ["--cancel-after-ms", str(cancel_after_ms)]
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    try:
        meta = json.loads(cp.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        meta = {}
    meta["exit_code"] = cp.returncode
    meta["stderr"] = cp.stderr.strip()
    return meta


def account(meta, started, budget_used):
    """Map adapter transport outcome to Crust lifecycle state and classify."""
    tc = meta.get("transport_code")
    state = {0: 1, 9: 4, 7: 2, 6: 3}.get(tc, 0)
    res = crust("classify_result", int(meta.get("status") or 0), state,
                bool(meta.get("body_overflowed")), int(meta.get("body_bytes") or 0), MAX_BODY,
                budget_used, TOTAL_BUDGET, bool(meta.get("has_content_length")),
                int(meta.get("content_length") or 0), started, MAX_REQUESTS)
    return state, res


def pct(v, p):
    v = sorted(v)
    k = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return round(v[k], 1)


def main():
    receipt = {"schema": "crust-net-p0-receipt/v1", "scope": "local loopback research only"}
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    receipt["revision"] = {"head_before_commit": git("rev-parse", "HEAD"), "branch": git("branch", "--show-current")}
    receipt["toolchain"] = {
        "gcc": version(["gcc", "--version"]),
        "openssl": version(["openssl", "version"]),
        "curl": version(["curl", "--version"]),
        "python3": platform.python_version(),
        "lean": version(["lean", "--version"]),
        "libcurl_headers_installed": Path("/usr/include/curl/curl.h").exists(),
        "libssl_dev_headers_installed": Path("/usr/include/openssl/ssl.h").exists(),
        "pkg_config_installed": shutil.which("pkg-config") is not None,
        "adapter_linkage": "dynamic: libssl.so.3, libcrypto.so.3 (OpenSSL)",
        "kernel": platform.platform(),
        "cpu": next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), ""),
        "nproc": os.cpu_count(),
    }
    work = Path(tempfile.mkdtemp(prefix="crust-net-p0-"))
    try:
        b1 = build(work / "b1")
        b2 = build(work / "b2")
        receipt["build"] = {"command": "gcc " + " ".join(CFLAGS) + " -o crust_net_adapter adapter/crust_net_adapter.c -lssl -lcrypto",
                            "sha256_build1": sha(b1), "sha256_build2": sha(b2),
                            "repeatable": sha(b1) == sha(b2), "binary_bytes": b1.stat().st_size,
                            "status": "PASS" if sha(b1) == sha(b2) else "FAIL"}
        binary = b1

        certs = work / "certs"
        subprocess.run(["sh", str(HERE / "gen_test_certs.sh"), str(certs)], check=True)
        receipt["test_certificates"] = {"generated_at_runtime": True, "committed": False,
                                        "note": "disposable local test CA and leaves; never committed"}

        cases = []
        started = 0
        budget_used = 0
        fx = Fixture(certs / "leaf.pem", certs / "leaf.key")
        try:
            expect = fx.info["fixtures"]
            for path in ["/health", "/empty", "/small.json", "/max.bin"]:
                m = adapter(binary, fx.port, path, certs / "ca.pem")
                state, res = account(m, started, budget_used)
                started += 1
                ok = (m["exit_code"] == 0 and m.get("body_sha256") == expect[path]["sha256"]
                      and m.get("body_bytes") == expect[path]["bytes"] and res == 1
                      and m.get("tls_version") == "TLSv1.3" and m.get("http_version") == "HTTP/1.1"
                      and m.get("verify_result") == 0)
                if res == 1:
                    budget_used += m["body_bytes"]
                cases.append({"case": f"byte_match {path}", "pass": ok, "expected_sha256": expect[path]["sha256"],
                              "adapter": m, "crust_state": state, "crust_result": res})
            m = adapter(binary, fx.port, "/over.bin", certs / "ca.pem")
            state, res = account(m, started, budget_used)
            started += 1
            cases.append({"case": "over_limit /over.bin (4097 B > 4096 B)",
                          "pass": m["exit_code"] == 9 and m.get("over_limit") is True and res == 4,
                          "adapter": m, "crust_state": state, "crust_result": res})
            m = adapter(binary, fx.port, "/slow", certs / "ca.pem", timeout_ms=500)
            state, res = account(m, started, budget_used)
            started += 1
            cases.append({"case": "timeout /slow (500 ms deadline, fixture delays 2 s)",
                          "pass": m["exit_code"] == 6 and state == 3 and res == 6, "adapter": m,
                          "crust_state": state, "crust_result": res})
            m = adapter(binary, fx.port, "/slow", certs / "ca.pem", timeout_ms=5000, cancel_after_ms=300)
            state, res = account(m, started, budget_used)
            started += 1
            cases.append({"case": "cancel /slow (cancel after 300 ms)",
                          "pass": m["exit_code"] == 7 and state == 2 and res == 5, "adapter": m,
                          "crust_state": state, "crust_result": res})
            m = adapter(binary, fx.port, "/slow", certs / "ca.pem", timeout_ms=5000)
            state, res = account(m, started, budget_used)
            started += 1
            cases.append({"case": "slow completes within 5 s deadline",
                          "pass": m["exit_code"] == 0 and res == 1 and m.get("body_sha256") == expect["/slow"]["sha256"],
                          "adapter": m, "crust_state": state, "crust_result": res})
            m = adapter(binary, fx.port, "/health", certs / "other-ca.pem")
            cases.append({"case": "negative: untrusted CA rejected",
                          "pass": m["exit_code"] == 4 and m.get("verify_result") not in (0, None), "adapter": m})
            for opt, val in [("--host", "example.invalid"), ("--proxy", "http://127.0.0.1:1"),
                             ("--header", "X-Test: y"), ("--user", "a:b")]:
                m = adapter(binary, fx.port, "/health", certs / "ca.pem", extra=(opt, val))
                cases.append({"case": f"negative: option {opt} refused", "pass": m["exit_code"] == 2, "adapter": m})
            m = adapter(binary, fx.port, "/not-a-fixture", certs / "ca.pem")
            cases.append({"case": "negative: path outside fixed fixture list refused", "pass": m["exit_code"] == 2, "adapter": m})
            # Request-count limit: the 65th request (started == 64) is refused by Crust accounting.
            m = adapter(binary, fx.port, "/health", certs / "ca.pem")
            state, res = account(m, MAX_REQUESTS, 0)
            cases.append({"case": "request-count limit (started == max_requests 64) refused by Crust",
                          "pass": m["exit_code"] == 0 and res == 9, "adapter": m, "crust_state": state, "crust_result": res})
            # Total budget: a valid /max.bin after 63,000 of 65,536 budget bytes is over budget.
            m = adapter(binary, fx.port, "/max.bin", certs / "ca.pem")
            state, res = account(m, 0, 63000)
            cases.append({"case": "total budget exceeded (63000 + 4096 > 65536) refused by Crust",
                          "pass": m["exit_code"] == 0 and res == 4, "adapter": m, "crust_state": state, "crust_result": res})
        finally:
            fx.close()

        fx2 = Fixture(certs / "wrongip.pem", certs / "wrongip.key")
        try:
            m = adapter(binary, fx2.port, "/health", certs / "ca.pem")
            cases.append({"case": "negative: wrong-IP certificate rejected",
                          "pass": m["exit_code"] == 4 and m.get("verify_result") not in (0, None), "adapter": m})
        finally:
            fx2.close()

        passed = sum(bool(c["pass"]) for c in cases)
        negotiated = sorted({(c["adapter"].get("http_version"), c["adapter"].get("tls_version"))
                             for c in cases if c["adapter"].get("http_version")})
        receipt["runtime_interop"] = {
            "cases": cases, "passed": passed, "failed": len(cases) - passed, "total": len(cases),
            "negotiated_http_tls_observed": [list(x) for x in negotiated],
            "budget_used_after_successes": budget_used,
            "status": "PASS" if passed == len(cases) else "FAIL",
        }

        fx = Fixture(certs / "leaf.pem", certs / "leaf.key")
        try:
            paths = ["/health", "/empty", "/small.json", "/max.bin"]
            workload = [paths[i % 4] for i in range(40)]
            rng = random.Random(20261226)
            repeats = 8
            lat = {"adapter": [], "curl": []}
            cpu = {"adapter": 0.0, "curl": 0.0}
            rss = {"adapter": 0, "curl": 0}
            mism = 0
            order_log = []
            curl_versions = set()
            env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
            for rep in range(repeats):
                order = ["adapter", "curl"]
                rng.shuffle(order)
                order_log.append(order)
                wl = workload[:]
                rng.shuffle(wl)
                for client in order:
                    for path in wl:
                        before = resource.getrusage(resource.RUSAGE_CHILDREN)
                        t0 = time.perf_counter_ns()
                        if client == "adapter":
                            m = adapter(binary, fx.port, path, certs / "ca.pem")
                            good = m.get("body_sha256") == fx.info["fixtures"][path]["sha256"]
                        else:
                            cp = subprocess.run(["curl", "-sS", "--noproxy", "*", "--http1.1", "--tlsv1.3", "--tls-max", "1.3",
                                                 "--cacert", str(certs / "ca.pem"), "-w", "%{http_version}",
                                                 "-o", str(work / "curl.out"), f"https://127.0.0.1:{fx.port}{path}"],
                                                capture_output=True, text=True, env=env)
                            good = cp.returncode == 0 and hashlib.sha256((work / "curl.out").read_bytes()).hexdigest() == fx.info["fixtures"][path]["sha256"]
                            curl_versions.add(cp.stdout.strip())
                        dt = (time.perf_counter_ns() - t0) / 1000
                        after = resource.getrusage(resource.RUSAGE_CHILDREN)
                        cpu[client] += (after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime)
                        rss[client] = max(rss[client], after.ru_maxrss)
                        if not good:
                            mism += 1
                        lat[client].append(dt)
        finally:
            fx.close()

        receipt["benchmark"] = {
            "method": "paired per repeat; client order shuffled per repeat; request order shuffled per repeat; "
                      "wall time per request INCLUDING process spawn, measured by the Python driver",
            "workload": "40 requests per client per repeat over /health,/empty,/small.json,/max.bin; 8 repeats",
            "samples_per_client": len(lat["adapter"]),
            "order_log": order_log,
            "digest_mismatches": mism,
            "curl_reported_http_version": sorted(curl_versions),
            "units": "microseconds (wall, includes process spawn)",
            **{c: {"p50": pct(lat[c], 50), "p95": pct(lat[c], 95), "p99": pct(lat[c], 99),
                   "mean": round(statistics.mean(lat[c]), 1),
                   "child_cpu_seconds_total": round(cpu[c], 4),
                   "max_child_rss_kib": rss[c]} for c in lat},
            "raw_us": {c: [round(x, 1) for x in lat[c]] for c in lat},
            "status": "PASS" if mism == 0 else "FAIL",
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)

    cp = subprocess.run([sys.executable, str(HERE / "test_net_account.py")], cwd=ROOT, capture_output=True, text=True)
    last = cp.stdout.strip().splitlines()[-1] if cp.stdout.strip() else "{}"
    receipt["differential"] = {**json.loads(last), "exit_code": cp.returncode,
                               "status": "PASS" if cp.returncode == 0 else "FAIL"}

    lp = subprocess.run(["lean", "NetAccountProof.lean"], cwd=HERE, capture_output=True, text=True)
    src = (HERE / "NetAccountProof.lean").read_text()
    theorems = [l.split()[1] for l in src.splitlines() if l.startswith("theorem ")]
    axdir = Path(tempfile.mkdtemp())
    axfile = axdir / "Ax.lean"
    axfile.write_text(src + "\n" + "\n".join(f"#print axioms CrustNet.{t}" for t in theorems) + "\n")
    ap = subprocess.run(["lean", str(axfile)], capture_output=True, text=True)
    axioms = sorted({a.strip() for line in ap.stdout.splitlines() if "depends on axioms" in line
                     for a in line.split("[", 1)[1].rstrip("]").split(",") if a.strip()})
    shutil.rmtree(axdir, ignore_errors=True)
    receipt["lean_model_proof"] = {
        "lean": version(["lean", "--version"]), "exit_code": lp.returncode, "theorems": len(theorems),
        "theorem_names": theorems, "axioms_used": axioms,
        "sorry_in_source": bool(__import__("re").search(r"\bsorry\b", "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("--", "/-", "No Mathlib"))))),
        "scope": "model proof of the Crust accounting functions only; not compiler correspondence, not HTTP/TLS verification",
        "status": "PASS" if lp.returncode == 0 and ap.returncode == 0 and set(axioms) <= {"propext", "Quot.sound", "Classical.choice"} else "FAIL",
    }
    receipt["sources_sha256"] = {str(p.relative_to(HERE)): sha(p) for p in sorted(HERE.rglob("*"))
                                 if p.is_file() and p.name != "receipt.json" and "__pycache__" not in p.parts}
    receipt["exact_artifact_check"] = {"status": "NOT RUN",
                                       "note": "no compiled Crust artifact is claimed; the accounting module runs in the Crust interpreter and Python backend"}
    receipt["deployment"] = {"status": "NOT RUN", "note": "no deployment; local only"}
    (HERE / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    keys = ["build", "runtime_interop", "benchmark", "differential", "lean_model_proof", "exact_artifact_check", "deployment"]
    summary = {k: receipt[k].get("status") for k in keys}
    print(json.dumps(summary))
    return 0 if all(v == "PASS" for k, v in summary.items() if k not in ("exact_artifact_check", "deployment")) else 1


if __name__ == "__main__":
    sys.exit(main())
