#!/usr/bin/env python3
"""TEST ONLY: deterministic offline checker for the fictional Crust Fair Launch prototype.

    python3 examples/fair-launch/check.py            # check and write results.json
    python3 examples/fair-launch/check.py --stdout   # check and print results.json only

For every fixture it runs each per-participant kernel of fair_launch_ledger.crust in
the Crust SDK sandbox (the evaluator behind `./crust eval`), rebuilds the ledger
outcome from those kernel results, and compares it with the independent integer
reference in reference.py. It also checks conservation and limits, confirms that
every deliberately wrong control in controls/ is detected, and checks that the
static preview carries the TEST ONLY banner and makes no network calls.

Everything is local: no network, wallets, keys, or live data. The output uses
repo-relative paths only and contains no timestamps, so two runs are byte-identical.
Exit code 0 means every check passed.
"""
import hashlib
import importlib.util
import json
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sdk" / "crust-native"))
sys.path.insert(0, str(HERE))

import reference  # noqa: E402
from sandbox import sdk  # noqa: E402

CONTROLS = ["round_half_up", "remainder_to_first", "cap_ignored"]
COMPARED = ["status", "reason", "mode", "fee", "distributable", "capped_requests",
            "total_capped", "allocations", "allocated_sum", "unallocated"]
PREVIEW_FORBIDDEN = ["fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon",
                     "wallet", "Wallet", "solana", "Solana", "rpc", "RPC", "http://", "https://",
                     "<form", "signTransaction", "sendTransaction"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def load_control(name):
    spec = importlib.util.spec_from_file_location("fair_launch_control_" + name, HERE / "controls" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Kernels:
    def __init__(self, source):
        self.source = source
        self.calls = 0
        self.traps = 0

    def call(self, fn, *args):
        self.calls += 1
        result = sdk.run(self.source, fn, list(args))
        if not result.ok:
            self.traps += 1
            raise RuntimeError(f"{fn} failed in the SDK sandbox: {result.error.code}")
        return result.value


def crust_outcome(kernels, case):
    """Rebuild the ledger outcome using only Crust kernel results for the arithmetic."""
    want = reference.allocate(case)
    if want["status"] == "refused":
        # Refusals are decided by input validation in the reference; no kernel runs.
        return dict(want)
    supply = reference.parse_u64(case["supply"])
    fee_bps = reference.parse_u64(case["fee_bps"])
    cap = reference.parse_u64(case["participant_cap"])
    requests = [reference.parse_u64(r) for r in case["requests"]]
    fee = kernels.call("fee", supply, fee_bps)
    distributable = kernels.call("distributable", supply, fee_bps)
    capped = [kernels.call("capped", r, cap) for r in requests]
    total = sum(capped)
    allocations = [kernels.call("allocation", distributable, c, total) for c in capped]
    allocated = sum(allocations)
    unallocated = kernels.call("remainder", distributable, allocated)
    if total == 0:
        mode = "no_demand"
    elif total < distributable:
        mode = "undersubscribed"
    elif total == distributable:
        mode = "exact_fill"
    else:
        mode = "oversubscribed"
    return {
        "status": "accepted", "reason": None, "mode": mode, "fee": fee,
        "distributable": distributable, "capped_requests": capped, "total_capped": total,
        "allocations": allocations, "allocated_sum": allocated, "unallocated": unallocated,
    }


def preview_checks():
    out = {}
    html = (HERE / "preview" / "fair-launch.html").read_text(encoding="utf-8")
    js = (HERE / "preview" / "fair-launch.js").read_text(encoding="utf-8")
    css = (HERE / "preview" / "fair-launch.css").read_text(encoding="utf-8")
    out["banner_in_html"] = "TEST ONLY" in html
    out["local_script_only"] = 'src="fair-launch.js"' in html and "<script>" not in html
    out["local_style_only"] = 'href="fair-launch.css"' in html
    found = sorted({token for token in PREVIEW_FORBIDDEN if token in html or token in js or token in css})
    out["forbidden_tokens_found"] = found
    ledger_sha = sha(HERE / "fair_launch_ledger.crust")
    out["shows_ledger_source_sha256"] = ledger_sha in html or ledger_sha in js
    out["passed"] = (out["banner_in_html"] and out["local_script_only"] and out["local_style_only"]
                     and not found and out["shows_ledger_source_sha256"])
    return out


def run():
    ledger = HERE / "fair_launch_ledger.crust"
    check = subprocess.run([str(ROOT / "crust"), "check", rel(ledger)], cwd=ROOT,
                           capture_output=True, text=True)
    rules_check = subprocess.run([str(ROOT / "crust"), "check", rel(HERE / "fair_launch_rules.crust")],
                                 cwd=ROOT, capture_output=True, text=True)
    kernels = Kernels(ledger.read_text(encoding="utf-8"))
    fixtures = json.loads((HERE / "fixtures.json").read_text(encoding="utf-8"))

    rows, mismatches, conservation_failures, limit_failures = [], 0, 0, 0
    accepted = refused = 0
    for case in fixtures["cases"]:
        want = reference.allocate(case)
        got = crust_outcome(kernels, case)
        same = all(want[k] == got[k] for k in COMPARED)
        mismatches += not same
        ok_cons = reference.conserved(want) and (want["status"] != "accepted" or
                                                want["fee"] + want["allocated_sum"] + want["unallocated"]
                                                == reference.parse_u64(case["supply"]))
        conservation_failures += not ok_cons
        ok_lim = reference.within_limits(case, want)
        limit_failures += not ok_lim
        accepted += want["status"] == "accepted"
        refused += want["status"] == "refused"
        rows.append({"id": case["id"], "reference": want, "crust": got, "match": same,
                     "conserved": ok_cons, "within_limits": ok_lim})

    controls = {}
    for name in CONTROLS:
        mod = load_control(name)
        differing = []
        for case in fixtures["cases"]:
            want = reference.allocate(case)
            try:
                got = mod.allocate(case)
            except Exception:  # a control that crashes is also detected as wrong
                differing.append(case["id"])
                continue
            if any(want[k] != got.get(k) for k in COMPARED):
                differing.append(case["id"])
        controls[name] = {"detected": bool(differing), "differing_fixtures": differing}

    preview = preview_checks()
    version = subprocess.run([str(ROOT / "crust"), "--version"], cwd=ROOT, capture_output=True, text=True)
    files = ["README.md", "fair_launch_ledger.crust", "fair_launch_rules.crust", "reference.py",
             "fixtures.json", "check.py", "controls/round_half_up.py", "controls/remainder_to_first.py",
             "controls/cap_ignored.py", "preview/fair-launch.html", "preview/fair-launch.js",
             "preview/fair-launch.css"]
    passed = (check.returncode == 0 and rules_check.returncode == 0 and mismatches == 0
              and conservation_failures == 0 and limit_failures == 0
              and all(c["detected"] for c in controls.values()) and preview["passed"])
    return {
        "schema": "crust/fair-launch-check/v1",
        "scope": "TEST ONLY fictional allocation math; not a token sale, proof of a deployed program, or audit",
        "status": "passed" if passed else "failed",
        "toolchain": {"crust": version.stdout.strip() or version.stderr.strip(),
                      "python": platform.python_version(),
                      "evaluator": "crust-sdk-sandbox 0.1.0 (same evaluator as ./crust eval)"},
        "sha256": {**{"examples/fair-launch/" + f: sha(HERE / f) for f in files},
                   "tests/test_fair_launch.py": sha(ROOT / "tests" / "test_fair_launch.py")},
        "crust_check": {"fair_launch_ledger.crust": "ok" if check.returncode == 0 else "failed",
                        "fair_launch_rules.crust": "ok" if rules_check.returncode == 0 else "failed"},
        "fixtures": len(fixtures["cases"]),
        "accepted_fixtures": accepted,
        "refused_fixtures": refused,
        "crust_kernel_calls": kernels.calls,
        "model_reference_mismatches": mismatches,
        "conservation_failures": conservation_failures,
        "limit_failures": limit_failures,
        "controls": controls,
        "preview": preview,
        "cases": rows,
        "stages": {
            "build": "passed" if check.returncode == 0 and rules_check.returncode == 0 else "failed",
            "local_replay": "passed" if mismatches == 0 else "failed",
            "runtime_replay_litesvm_agave": "not run",
            "scoped_z3_proof": "not run by check.py; run ./crust program examples/fair-launch/fair_launch_rules.crust separately",
            "lean_exact_elf_proof": "not run",
            "deployment": "not run",
        },
    }


def main(argv):
    if argv not in ([], ["--stdout"]):
        print("usage: check.py [--stdout]", file=sys.stderr)
        return 2
    result = run()
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if argv != ["--stdout"]:
        (HERE / "results.json").write_text(text, encoding="utf-8", newline="\n")
    sys.stdout.write(text)
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
