#!/usr/bin/env python3
"""Run the SIMD 0772 synthetic fixtures through Crust offline and write receipts.

Usage: CRUST=/path/to/Crust/crust python3 run_fixtures.py [--out DIR] [--check]

Every model evaluation is one `crust eval` call on model/pq_finality_evidence.crust.
The runner writes:
  receipts/eval/<case>[-step].json   the raw crust sdk-sandbox receipt of each call
  receipts/fixtures-receipt.json    machine-readable summary (deterministic)
  receipts/fixtures-receipt.txt     human-readable summary (deterministic)
With --check, the fresh fixtures-receipt.json is compared byte for byte with the
committed one, and a difference is a failure.
No network access, no keys, no transactions.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "model" / "pq_finality_evidence.crust"
FIXTURES = HERE / "fixtures" / "fixtures.json"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def find_crust() -> str:
    c = os.environ.get("CRUST") or shutil.which("crust")
    if not c:
        sys.exit("crust not found: set CRUST=/path/to/Crust/crust")
    return c


class Runner:
    def __init__(self, crust: str, out: Path):
        self.crust = crust
        self.out = out
        (out / "eval").mkdir(parents=True, exist_ok=True)
        self.calls = 0

    def call(self, name: str, fn: str, args: list) -> dict:
        proc = subprocess.run(
            [self.crust, "eval", str(MODEL), fn, json.dumps(args)],
            capture_output=True, text=True)
        try:
            receipt = json.loads(proc.stdout)
        except json.JSONDecodeError:
            raise SystemExit(f"{name}: crust eval produced no JSON receipt: {proc.stderr.strip()}")
        path = self.out / "eval" / f"{name}.json"
        path.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        self.calls += 1
        return receipt


def value_of(receipt: dict):
    o = receipt["outcome"]
    if o.get("status") == "ok":
        return ("ok", o["value"]["value"])
    return ("error", o.get("kind"), o.get("code"))


def stake_args(flags, weights):
    a = []
    for f, w in zip(flags, weights):
        a += [bool(f), int(w)]
    return a


def run_case(r: Runner, c: dict) -> dict:
    cid = c["id"]
    res = {"id": cid, "group": c["group"], "text": c["text"]}
    if c["kind"] == "call":
        got = value_of(r.call(cid, c["fn"], c["args"]))
        exp = c["expect"]
        if exp["status"] == "ok":
            ok = got == ("ok", exp["value"])
        else:
            ok = got[0] == "error" and got[1] == exp["kind"] and ("code" not in exp or got[2] == exp["code"])
        res.update({"function": c["fn"], "observed": list(got), "expected": exp, "pass": ok})
    elif c["kind"] == "joint":
        E, N, S = c["epochE"], c["epochN"], c["signerSet"]
        totalE = value_of(r.call(f"{cid}-totalE", "total6", E))[1]
        totalN = value_of(r.call(f"{cid}-totalN", "total6", N))[1]
        stakeE = value_of(r.call(f"{cid}-stakeE", "stake6", stake_args(S, E)))[1]
        stakeN = value_of(r.call(f"{cid}-stakeN", "stake6", stake_args(S, N)))[1]
        direct = value_of(r.call(f"{cid}-direct", "direct_proof", [stakeE, totalE, stakeN, totalN]))[1]
        votersE = c.get("rawVotersE", S)
        rawE = value_of(r.call(f"{cid}-rawE", "stake6", stake_args(votersE, E)))[1]
        singleE = value_of(r.call(f"{cid}-singleE", "single_epoch_only", [rawE, totalE]))[1]
        obs = {"stakeE": stakeE, "stakeN": stakeN, "direct": direct, "singleE": singleE}
        if "rawVoterWeightE" in c["expect"]:
            obs["rawVoterWeightE"] = rawE
        res.update({"totalE": totalE, "totalN": totalN, "signerSet": c["signerSetNames"],
                    "observed": obs, "expected": c["expect"], "pass": obs == c["expect"]})
    elif c["kind"] == "continuity":
        d = c["d"]
        rep = []
        for k in range(1, 5):
            rep.append(value_of(r.call(f"{cid}-reported{k}", f"reported{k}", d[:k]))[1])
        last = value_of(r.call(f"{cid}-last", "last_reported_epoch", d))[1]
        ok = rep == c["expectReported"] and last == c["expectLast"]
        res.update({"directProofByEpoch": d, "observed": {"reported": rep, "lastReportedEpoch": last},
                    "expected": {"reported": c["expectReported"], "lastReportedEpoch": c["expectLast"]},
                    "pass": ok})
    else:
        raise SystemExit(f"unknown case kind {c['kind']}")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "receipts"))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    crust = find_crust()
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    r = Runner(crust, out)
    results = [run_case(r, c) for c in fixtures["cases"]]
    version = subprocess.run([crust, "--version"], capture_output=True, text=True).stdout.strip()
    groups = {}
    for x in results:
        g = groups.setdefault(x["group"], {"cases": 0, "passed": 0})
        g["cases"] += 1
        g["passed"] += 1 if x["pass"] else 0
    summary = {
        "schema": "simd-0772-fixtures-receipt/v1",
        "evidence_class": "finite examples (executable evaluation of an abstract model)",
        "not_claimed": "No runtime certification, no cryptographic certification, no consensus result.",
        "model": {"path": "model/pq_finality_evidence.crust", "sha256": sha256(MODEL)},
        "fixtures": {"path": "fixtures/fixtures.json", "sha256": sha256(FIXTURES)},
        "toolchain": {"crust": version, "evaluator": "crust-sdk-sandbox"},
        "model_calls": r.calls,
        "cases_total": len(results),
        "cases_passed": sum(1 for x in results if x["pass"]),
        "by_group": groups,
        "results": results,
    }
    js = json.dumps(summary, sort_keys=True, indent=2) + "\n"
    lines = ["SIMD 0772 synthetic fixtures: offline Crust evaluation",
             f"model sha256:    {summary['model']['sha256']}",
             f"fixtures sha256: {summary['fixtures']['sha256']}",
             f"toolchain:       {version}",
             "evidence class:  finite examples; no runtime or cryptographic certification",
             ""]
    group_titles = {"records": "Epoch records (invented identities and weights)",
                    "intersection": "Weighted-set quorum intersection",
                    "joint-epoch": "Joint-epoch rule (S = voters admitted in both epochs)",
                    "continuity": "Epoch continuity of reporting",
                    "four-notions": "Commitment / possession / signature / finality assertion",
                    "rejected": "Synthetic invalid inputs that must be rejected"}
    current = None
    for x in results:
        if x["group"] != current:
            current = x["group"]
            lines += ["", f"## {group_titles.get(current, current)}"]
        mark = "PASS" if x["pass"] else "FAIL"
        lines.append(f"[{mark}] {x['id']}: {x['text']}")
        if x["group"] == "joint-epoch" and "signerSet" in x:
            o = x["observed"]
            extra = f", voters' epoch-E weight {o['rawVoterWeightE']}" if "rawVoterWeightE" in o else ""
            lines.append(f"         S={{{', '.join(x['signerSet'])}}} stake(E,S)={o['stakeE']}/{x['totalE']} "
                         f"stake(E+1,S)={o['stakeN']}/{x['totalN']}{extra}; direct_proof={str(o['direct']).lower()}; "
                         f"single_epoch_only={str(o['singleE']).lower()}")
        elif x["group"] == "continuity":
            o = x["observed"]
            lines.append(f"         direct proofs by epoch {['yes' if d else 'no' for d in x['directProofByEpoch']]}; "
                         f"reported {['yes' if d else 'no' for d in o['reported']]}; "
                         f"last reported epoch {o['lastReportedEpoch']}")
        elif x["group"] == "rejected":
            lines.append(f"         observed: {x['observed'][1]} ({x['observed'][2]})")
        else:
            lines.append(f"         observed: {json.dumps(x['observed'][1])}")
    lines += ["", f"Result: {summary['cases_passed']}/{summary['cases_total']} cases matched their expected outcome "
                  f"({r.calls} model calls)."]
    txt = "\n".join(lines) + "\n"
    if a.check:
        committed = HERE / "receipts" / "fixtures-receipt.json"
        same = committed.read_text(encoding="utf-8") == js
        print(txt, end="")
        print("committed receipt matches fresh run" if same else "MISMATCH: fresh run differs from committed receipt")
        return 0 if same and summary["cases_passed"] == summary["cases_total"] else 1
    (out / "fixtures-receipt.json").write_text(js, encoding="utf-8")
    (out / "fixtures-receipt.txt").write_text(txt, encoding="utf-8")
    print(txt, end="")
    return 0 if summary["cases_passed"] == summary["cases_total"] else 1


if __name__ == "__main__":
    sys.exit(main())
