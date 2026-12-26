#!/usr/bin/env python3
"""Replay the fictional Crust LP fixtures through the host-Crust model and the reference.

Usage, from the repository root:
    python3 research/liquidity-pools/run.py            # print the normalized results
    python3 research/liquidity-pools/run.py --write    # write results.json
    python3 research/liquidity-pools/run.py --check    # fail unless results.json is current

The .crust model runs in the repository's own source interpreter (compiler.interp).
Position bookkeeping (which fictional label holds which shares) is done by this runner;
every arithmetic result and every status code comes from the .crust functions.
Output is deterministic: sorted keys, no timestamps, no absolute paths.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import reference  # noqa: E402
from compiler.interp import load_module, call  # noqa: E402

MODEL = HERE / "model" / "fictional_lp.crust"
FIXTURES = HERE / "fixtures.json"
RESULTS = HERE / "results.json"
U64_LIMIT = 2**64


class FixtureError(ValueError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def check_u64(value, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value >= U64_LIMIT:
        raise FixtureError("%s is not a u64" % where)
    return value


class CrustModel:
    def __init__(self, source: str):
        self.module = load_module(source)

    def c(self, name: str, *args):
        return call(self.module, name, *args)

    def step(self, state: dict, step: dict) -> dict:
        s = state
        ra, rb, supply = s["reserve_a"], s["reserve_b"], s["lp_supply"]
        psum = sum(s["positions"].values())
        op = step["op"]
        if op == "initial_deposit":
            who = step["who"]
            aa, ab = check_u64(step["amount_a"], "amount_a"), check_u64(step["amount_b"], "amount_b")
            status = self.c("initial_status", ra, rb, supply, psum, aa, ab)
            if status:
                return {"status": status, "state": s, "outputs": {}}
            shares = self.c("initial_shares", aa, ab)
            new = dict(s, reserve_a=aa, reserve_b=ab, lp_supply=shares, positions={who: shares})
            return {"status": 0, "state": new, "outputs": {"shares": shares}}
        if op == "deposit":
            who = step["who"]
            aa, max_b = check_u64(step["amount_a"], "amount_a"), check_u64(step["max_b"], "max_b")
            args = (ra, rb, supply, psum, aa, max_b)
            status = self.c("deposit_status", *args)
            if status:
                return {"status": status, "state": s, "outputs": {}}
            matched = self.c("deposit_match_b", *args)
            shares = self.c("deposit_shares", *args)
            positions = dict(s["positions"])
            positions[who] = positions.get(who, 0) + shares
            new = dict(s, reserve_a=ra + aa, reserve_b=rb + matched, lp_supply=supply + shares,
                       positions=dict(sorted(positions.items())))
            return {"status": 0, "state": new, "outputs": {
                "matched_b": matched,
                "shares": shares,
                "residue_b_numerator": self.c("deposit_residue_b", *args),
                "share_residue_numerator": self.c("deposit_share_residue", *args),
            }}
        if op == "redeem":
            who = step["who"]
            shares = check_u64(step["shares"], "shares")
            position = s["positions"].get(who, 0)
            args = (ra, rb, supply, psum, position, shares)
            status = self.c("redeem_status", *args)
            if status:
                return {"status": status, "state": s, "outputs": {}}
            out_a, out_b = self.c("redeem_a", *args), self.c("redeem_b", *args)
            positions = dict(s["positions"])
            positions[who] = position - shares
            if positions[who] == 0:
                del positions[who]
            new = dict(s, reserve_a=ra - out_a, reserve_b=rb - out_b, lp_supply=supply - shares,
                       positions=positions)
            return {"status": 0, "state": new, "outputs": {
                "out_a": out_a,
                "out_b": out_b,
                "residue_a_numerator": self.c("redeem_residue_a", *args),
                "residue_b_numerator": self.c("redeem_residue_b", *args),
            }}
        if op == "swap":
            direction = step["direction"]
            if direction not in ("a_to_b", "b_to_a"):
                raise FixtureError("unknown swap direction")
            side_in, side_out = ("a", "b") if direction == "a_to_b" else ("b", "a")
            rin, rout = s["reserve_" + side_in], s["reserve_" + side_out]
            bucket = s["protocol_bucket_" + side_in]
            amount, min_out = check_u64(step["amount_in"], "amount_in"), check_u64(step["min_out"], "min_out")
            args = (rin, rout, supply, psum, bucket, s["fee_bps"], s["protocol_bps"], amount, min_out)
            status = self.c("swap_status", *args)
            if status:
                return {"status": status, "state": s, "outputs": {}}
            fee = self.c("swap_fee", *args)
            protocol = self.c("swap_protocol_fee", *args)
            out = self.c("swap_out", *args)
            new = dict(s)
            new["reserve_" + side_in] = rin + amount - protocol
            new["reserve_" + side_out] = rout - out
            new["protocol_bucket_" + side_in] = bucket + protocol
            return {"status": 0, "state": new, "outputs": {
                "fee": fee,
                "protocol_fee": protocol,
                "lp_fee": fee - protocol,
                "net_in": amount - fee,
                "amount_out": out,
                "residue_out_numerator": self.c("swap_residue_out", *args),
            }}
        raise FixtureError("unknown operation: %s" % op)


def normalize_state(raw: dict) -> dict:
    state = reference.pool_state(raw)
    for key in reference.STATE_KEYS:
        check_u64(state[key], key)
    check_u64(state["fee_bps"], "fee_bps")
    check_u64(state["protocol_bps"], "protocol_bps")
    for label, value in state["positions"].items():
        check_u64(value, "position " + label)
    return state


def run_case(model: CrustModel, case: dict) -> dict:
    start = normalize_state(case.get("state", {}))
    crust_state, ref_state = copy.deepcopy(start), copy.deepcopy(start)
    steps = []
    for index, step in enumerate(case["steps"]):
        c = model.step(crust_state, step)
        r = reference.apply(ref_state, step)
        agree = c["status"] == r["status"] and c["outputs"] == r["outputs"] and c["state"] == r["state"]
        expected = step.get("expect_status")
        expected_ok = expected is None or expected == c["status"] == r["status"]
        unchanged = c["status"] == 0 or c["state"] == crust_state
        steps.append({
            "index": index,
            "op": step["op"],
            "status": c["status"],
            "status_name": reference.STATUS_NAMES[c["status"]],
            "outputs": c["outputs"],
            "state_after": c["state"],
            "reference_status": r["status"],
            "agree": agree,
            "expected_status_ok": expected_ok,
            "rejected_state_unchanged": unchanged,
        })
        crust_state, ref_state = c["state"], r["state"]
    passed = all(s["agree"] and s["expected_status_ok"] and s["rejected_state_unchanged"] for s in steps)
    return {"id": case["id"], "kind": case["kind"], "passed": passed, "steps": steps}


def build_results() -> dict:
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    model = CrustModel(MODEL.read_text(encoding="utf-8"))
    cases = [run_case(model, case) for case in fixtures["cases"]]
    steps = [s for c in cases for s in c["steps"]]
    accepted = [s for s in steps if s["status"] == 0]
    rejected = [s for s in steps if s["status"] != 0]
    codes = {}
    for s in rejected:
        codes[s["status_name"]] = codes.get(s["status_name"], 0) + 1
    return {
        "schema": "crust-lp-fictional-pool-results-v1",
        "scope": "Offline fictional two-asset pool accounting. Host-Crust source interpreter versus an independent exact-integer Python reference. Not a compiled ELF, not a runtime replay, not a proof, not a deployment.",
        "provenance": {
            "model": "research/liquidity-pools/model/fictional_lp.crust",
            "model_sha256": sha256(MODEL),
            "reference": "research/liquidity-pools/reference.py",
            "reference_sha256": sha256(HERE / "reference.py"),
            "fixtures": "research/liquidity-pools/fixtures.json",
            "fixtures_sha256": sha256(FIXTURES),
            "runner": "research/liquidity-pools/run.py",
            "runner_sha256": sha256(HERE / "run.py"),
            "interpreter": "compiler.interp (repository source interpreter)",
            "command": "python3 research/liquidity-pools/run.py --check",
        },
        "summary": {
            "cases": len(cases),
            "cases_passed": sum(c["passed"] for c in cases),
            "steps": len(steps),
            "accepted_steps": len(accepted),
            "rejected_steps": len(rejected),
            "disagreements": sum(not s["agree"] for s in steps),
            "expected_status_mismatches": sum(not s["expected_status_ok"] for s in steps),
            "rejection_codes_seen": dict(sorted(codes.items())),
            "all_passed": all(c["passed"] for c in cases),
        },
        "stages": {
            "host_crust_interpreter": "passed" if all(c["passed"] for c in cases) else "failed",
            "reference_comparison": "passed" if all(s["agree"] for s in steps) else "failed",
            "compiled_elf_build": "not run",
            "litesvm_or_agave_replay": "not run",
            "lean_or_z3_proof": "not run",
            "deployment": "not run",
        },
        "cases": cases,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true", help="write results.json")
    group.add_argument("--check", action="store_true", help="compare results.json with a fresh run")
    args = parser.parse_args(argv)
    try:
        text = canonical(build_results())
    except FixtureError as exc:
        print("fixture error: %s" % exc, file=sys.stderr)
        return 2
    if args.write:
        RESULTS.write_text(text, encoding="utf-8")
        print("wrote research/liquidity-pools/results.json")
    elif args.check:
        if not RESULTS.exists() or RESULTS.read_text(encoding="utf-8") != text:
            print("results.json is missing or differs from a fresh run", file=sys.stderr)
            return 1
        print("results.json matches a fresh run")
    else:
        sys.stdout.write(text)
    summary = json.loads(text)["summary"]
    if args.write or args.check:
        print(json.dumps(summary, sort_keys=True))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
