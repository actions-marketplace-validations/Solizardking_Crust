"""Continuous benchmark loop: plan, load, search and gate.

plan    size the load from the run number and split it into shards.
load    replay one shard of fresh seeded transactions against the oracles.
search  compile every target, rewrite each ELF to a fixed point, and replay
        any changed ELF before reporting it as a candidate.
gate    merge the shards and the search, compare with the committed baseline,
        and fail on a wrong result, a larger ELF or a higher fixed-lane CU.
update  rewrite the committed baseline after an intended change.

Everything runs in local LiteSVM on synthetic accounts. Nothing here opens a
network connection, holds a key with funds, or edits the compiler.
"""
import argparse
import hashlib
import json
import random
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import native.draft_amm_reference as amm
from compiler.sbpf_draft_amm import compile_draft_amm
from compiler.sbpf_peep import PeepError, optimize_elf
from native import finance_full_score, rise_margin, supply_replay, swap_route, token_replay, vault_replay
from native.draft_amm_replay import SPEC_PROGRAM_ID

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "benchmarks/loop/baseline.json"
SCHEMA = "crust/bench-loop/v1"

# Load grows by STEP per workflow run up to LOAD_CAP, SHARD transactions per job.
STEP, LOAD_CAP, SHARD, PR_LOAD = 100_000, 2_000_000, 125_000, 50_000
TRADING = {n.replace("_", "-"): (module, n) for module, names in (
    (swap_route, swap_route.PROGRAMS), (rise_margin, rise_margin.PROGRAMS)) for n in names}
FIXED = {"draft-amm": (42, 10_000), "finance-full": (20261220, 28_000), **dict.fromkeys(TRADING, (20261222, 2_000))}

TARGETS = {
    "canary": "native/examples/checked_debit.crust",
    "hello": "native/examples/hello.crust",
    "counter": "native/examples/counter.crust",
    "anton": "native/examples/anton_trade.crust",
    "token": "stdlib/token.crust",
    "token-supply": "stdlib/token_supply.crust",
    "lifecycle": "stdlib/token.crust",
    "pda-cpi": "native/examples/pda_cpi.crust",
    "wide-expr": "native/examples/dot5.crust",
    "finance": "native/examples/finance.crust",
    "finance-full": "native/examples/finance_amm.crust",
    "payment": "native/examples/vault.crust",
    "ctc1-vault": "native/examples/token_vault.crust",
    "draft-amm": "native/examples/draft_amm.crust",
    "schedule-b": "native/examples/schedule_b.crust",
    **{name: f"native/examples/{program}.crust" for name, (_, program) in TRADING.items()},
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def plan(run_number, event):
    """Transactions and shard list for one run; more load means more jobs."""
    if event == "pull_request":
        total = PR_LOAD
    else:
        total = min(LOAD_CAP, STEP * max(1, run_number))
    shards = max(1, -(-total // SHARD))
    return {"transactions": total, "shards": shards, "matrix": list(range(shards))}


def shard_size(total, shards, index):
    return total // shards + (index < total % shards)


# --- load lanes ----------------------------------------------------------

def amm_load(elf, seed, count):
    """Seeded swaps over random pools, checked against the integer oracle."""
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    if not isinstance(vm.airdrop(payer.pubkey(), 10**12), TransactionMetadata):
        raise RuntimeError("could not fund the local test payer")
    pid, key = Pubkey.from_string(SPEC_PROGRAM_ID), Pubkey.from_bytes(bytes([43]) * 32)
    vm.add_program(pid, elf)
    rng = random.Random(seed)
    trace, cu = hashlib.sha256(), []
    mismatches = rejected = 0
    pool = None
    for i in range(count):
        if i % 100 == 0:  # new pool, log-uniform from 500K to 5T a side
            pool = (amm.POOL_HEADER, int(5 * 10 ** rng.uniform(5, 12)), int(5 * 10 ** rng.uniform(5, 12)))
        tag = rng.choice((amm.SWAP_X_FOR_Y, amm.SWAP_Y_FOR_X))
        reserve = pool[1] if tag == amm.SWAP_X_FOR_Y else pool[2]
        amount = rng.randint(1, max(1, reserve // 10))
        try:
            minimum = amm.quote_only(pool, tag, amount)
        except amm.Reject:
            minimum = 1
        fault = rng.random()
        if fault < 0.02:
            minimum += 1       # one unit above the quote: slippage
        elif fault < 0.03:
            amount = 0         # zero input
        ix = (tag, amount, minimum)
        try:
            want = amm.process(pool, ix)
        except amm.Reject:
            want = None
        vm.expire_blockhash()
        vm.set_account(key, Account(10_000_000, struct.pack("<3Q", *pool), pid))
        result = vm.send_transaction(Transaction.new_signed_with_payer(
            [Instruction(pid, struct.pack("<3Q", *ix), [AccountMeta(key, False, True)])],
            payer.pubkey(), [payer], vm.latest_blockhash()))
        ok = isinstance(result, TransactionMetadata)
        state = struct.unpack("<3Q", bytes(vm.get_account(key).data))
        mismatches += (ok, state) != (want is not None, want or pool)
        trace.update(struct.pack("<?3Q", ok, *state))
        if ok:
            cu.append(result.compute_units_consumed())
        else:
            rejected += 1
        pool = want or pool
    return {"transactions": count, "accepted": len(cu), "rejected": rejected, "mismatches": mismatches,
            "cu_sum": sum(cu), "cu_mean": round(sum(cu) / len(cu), 4) if cu else None,
            "cu_max": max(cu, default=None), "results_sha256": trace.hexdigest()}


def finance_load(elf, seed, count):
    """Fresh cases for all 14 operations, checked against Python integers."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "finance.so"
        path.write_bytes(elf)
        r = finance_full_score._fresh(argparse.Namespace(elf=path, seed=seed, count=count, rootbit=None))
    accepted = sum(v["accepted"] for v in r["by_operation"].values())
    total = sum(r["success_cu"][k]["mean"] * r["by_operation"][k]["accepted"] for k in r["success_cu"])
    return {"transactions": count, "accepted": accepted, "rejected": count - accepted,
            "mismatches": r["mismatches"], "cu_sum": round(total),
            "cu_mean": round(total / accepted, 4) if accepted else None,
            "cu_max": max((v["max"] for v in r["success_cu"].values()), default=None),
            "results_sha256": r["results_sha256"]}


def trading_load(name):
    """Seeded cases for one Meteora, round-trip, settlement or Rise check, against big integers."""
    module, program = TRADING[name]

    def run(elf, seed, count):
        from native.wide_expr_bench import VM
        vm, trace, cu, mismatches = VM(), hashlib.sha256(), [], 0
        pid = vm.deploy(elf)
        for words in module.bases(program, count, seed):
            got, used = vm.run(pid, words)
            mismatches += got != module.REFERENCE[program](*words)
            trace.update(f"{got};".encode())
            if got is not None:
                cu.append(used)
        return {"transactions": count, "accepted": len(cu), "rejected": count - len(cu), "mismatches": mismatches,
                "cu_sum": sum(cu), "cu_mean": round(sum(cu) / len(cu), 4) if cu else None,
                "cu_max": max(cu, default=None), "results_sha256": trace.hexdigest()}
    return run


LOADS = {"draft-amm": amm_load, "finance-full": finance_load, **{name: trading_load(name) for name in TRADING}}
# Small deterministic replays for targets with no load lane.
REPLAYS = {"token": token_replay.replay, "token-supply": supply_replay.replay, "ctc1-vault": vault_replay.replay}


def load(total, shards, index, seed):
    count = shard_size(total, shards, index)
    split = {"draft-amm": count // 2, "finance-full": count - count // 2}
    lanes = {}
    for name, n in split.items():
        elf = compile_target(name)
        begin = time.perf_counter()
        # Each shard and lane gets its own seed, so shards never repeat inputs.
        lanes[name] = LOADS[name](elf, int(sha(f"{seed}:{index}:{name}".encode())[:15], 16), n)
        lanes[name]["elf_sha256"] = sha(elf)
        lanes[name]["per_second"] = round(n / (time.perf_counter() - begin))
    return {"schema": SCHEMA, "kind": "load", "seed": seed, "index": index, "shards": shards, "lanes": lanes}


# --- compile and search --------------------------------------------------

def compile_target(name):
    if name == "draft-amm":
        return compile_draft_amm((ROOT / TARGETS[name]).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.so"
        subprocess.run([sys.executable, "-m", "crustcli", "compile", TARGETS[name],
                        "--target", "sbpf-wide-expr" if name in TRADING else f"sbpf-{name}", "--out", str(out)],
                       cwd=ROOT, check=True, capture_output=True)
        return out.read_bytes()


def fixed(name, elf):
    """The deterministic lane: same seed and inputs on every run."""
    seed, count = FIXED[name]
    return LOADS[name](elf, seed, count)


def behaviour(name, elf):
    """(outcome fingerprint, mean CU or None) for one ELF, or None if no replay."""
    if name in LOADS:
        r = fixed(name, elf)
        if r["mismatches"]:
            raise AssertionError(f"{r['mismatches']} results differ from the oracle")
        return r["results_sha256"], r["cu_mean"]
    if name in REPLAYS:
        try:
            cases = REPLAYS[name](elf)["cases"]
        except RuntimeError as exc:
            raise AssertionError(str(exc)) from exc
        cu = [c.pop("cu") for c in cases]
        return sha(json.dumps(cases, sort_keys=True).encode()), round(sum(cu) / len(cu), 4)
    return None


def fixed_point(elf, limit=32):
    """Feed the optimizer its own output until the bytes stop changing."""
    seen, applied = {sha(elf)}, 0
    for rounds in range(limit):
        new, report = optimize_elf(elf)
        applied += len(report["applied"])
        if sha(new) in seen:
            return new, rounds + 1, applied
        seen.add(sha(new))
        elf = new
    raise PeepError("rewrites did not settle")


def search_one(name):
    times, elf = [], None
    for _ in range(3):
        begin = time.perf_counter()
        built = compile_target(name)
        times.append(time.perf_counter() - begin)
        if elf is not None and built != elf:
            raise AssertionError(f"{name}: two compiles gave different bytes")
        elf = built
    row = {"elf_bytes": len(elf), "elf_sha256": sha(elf),
           "compile_ms": round(statistics.median(times) * 1000, 1), "candidate": None}
    if name in FIXED:
        row["fixed"] = fixed(name, elf)
    try:
        new, rounds, applied = fixed_point(elf)
    except PeepError as exc:
        row["search"] = f"not searched: {exc}"
        return row
    row["search"] = f"{applied} rewrites in {rounds} rounds"
    if new == elf:
        return row
    found = {"elf_bytes": len(new), "elf_sha256": sha(new), "saved_bytes": len(elf) - len(new)}
    try:
        before, after = behaviour(name, elf), behaviour(name, new)
    except AssertionError as exc:
        row["candidate"] = dict(found, verdict="rejected", reason=str(exc))
        return row
    if before is None:
        found.update(verdict="untested", reason="no replay lane for this target")
    elif before[0] != after[0]:
        found.update(verdict="rejected", reason="replayed results changed")
    else:
        found.update(cu_before=before[1], cu_after=after[1])
        better = len(new) < len(elf) or after[1] < before[1]
        worse = len(new) > len(elf) or after[1] > before[1]
        found["verdict"] = "candidate" if better and not worse else "no gain"
    row["candidate"] = found
    return row


def search():
    return {"schema": SCHEMA, "kind": "search", "targets": {name: search_one(name) for name in TARGETS}}


# --- gate ----------------------------------------------------------------

def fixed_lanes():
    return {k: {"seed": s, "transactions": n} for k, (s, n) in FIXED.items()}


def baseline_from(found):
    wrong = [n for n, t in found["targets"].items() if t.get("fixed", {}).get("mismatches")]
    if wrong:
        raise SystemExit(f"refusing a baseline with wrong results: {', '.join(wrong)}")
    return {"schema": SCHEMA, "fixed_lanes": fixed_lanes(),
            "targets": {name: dict(elf_bytes=t["elf_bytes"],
                                   **({"cu_mean": t["fixed"]["cu_mean"], "cu_max": t["fixed"]["cu_max"]}
                                      if "fixed" in t else {}))
                        for name, t in found["targets"].items()}}


def compare(found, base):
    """(regressions, improvements) against the committed baseline."""
    worse, better = [], []
    if base["fixed_lanes"] != fixed_lanes():
        worse.append("fixed lanes changed: run `update` and explain why")
    for name in base["targets"].keys() - found["targets"].keys():
        worse.append(f"{name}: target disappeared")
    for name, now in found["targets"].items():
        old = base["targets"].get(name)
        if old is None:
            worse.append(f"{name}: no baseline")
            continue
        pairs = [("ELF bytes", old["elf_bytes"], now["elf_bytes"])]
        if "fixed" in now:
            if now["fixed"]["mismatches"]:
                worse.append(f"{name}: {now['fixed']['mismatches']} wrong results on the fixed lane")
            pairs += [(label, old[key], now["fixed"][key])
                      for label, key in (("mean CU", "cu_mean"), ("max CU", "cu_max"))]
        for label, was, is_now in pairs:
            if is_now is None:
                worse.append(f"{name}: {label} missing, every transaction was refused")
            elif is_now != was:
                (worse if is_now > was else better).append(f"{name}: {label} {was:,} -> {is_now:,}")
    return worse, better


def merge(loads):
    lanes = {}
    for part in loads:
        for name, r in part["lanes"].items():
            t = lanes.setdefault(name, dict(transactions=0, accepted=0, rejected=0, mismatches=0,
                                            cu_sum=0, cu_max=0, per_second=0))
            for key in ("transactions", "accepted", "rejected", "mismatches", "cu_sum", "per_second"):
                t[key] += r[key]
            t["cu_max"] = max(t["cu_max"], r["cu_max"] or 0)
    for t in lanes.values():
        t["cu_mean"] = round(t["cu_sum"] / t["accepted"], 4) if t["accepted"] else None
    return lanes


def gate(found, loads, base, expected=None):
    worse, better = compare(found, base)
    lanes = merge(loads)
    for name, t in lanes.items():
        if t["mismatches"]:
            worse.append(f"{name}: {t['mismatches']} wrong results under load")
    done = sum(t["transactions"] for t in lanes.values())
    if expected is not None and done != expected:
        worse.append(f"load incomplete: {done:,} of {expected:,} transactions")
    return {"schema": SCHEMA, "kind": "report", "passed": not worse, "regressions": worse,
            "improvements": better, "shards": len(loads), "transactions": done, "load": lanes,
            "targets": found["targets"]}


def markdown(r):
    out = [f"## Crust benchmark loop: {'pass' if r['passed'] else 'FAIL'}", ""]
    out += [f"- Regression: {x}" for x in r["regressions"]]
    out += [f"- Improvement: {x}. Run `python -m native.bench_loop update` to lower the baseline."
            for x in r["improvements"]]
    out += ["", f"### Load: {r['transactions']:,} fresh transactions on {r['shards']} shard(s)", "",
            "| Program | Transactions | Wrong results | Mean CU | Max CU | Replays per second, all shards |",
            "| --- | ---: | ---: | ---: | ---: | ---: |"]
    out += [f"| {n} | {t['transactions']:,} | {t['mismatches']} | {t['cu_mean']} | {t['cu_max']} | {t['per_second']:,} |"
            for n, t in r["load"].items()]
    out += ["", "### Compile and search", "", "| Target | ELF bytes | Compile ms | Search | Candidate |",
            "| --- | ---: | ---: | --- | --- |"]
    for n, t in r["targets"].items():
        c = t["candidate"]
        note = "none" if c is None else f"{c['verdict']}: {c['elf_bytes']:,} B ({-c['saved_bytes']:+,})" + (
            f", {c['reason']}" if "reason" in c else f", CU {c['cu_before']} -> {c['cu_after']}")
        out.append(f"| {n} | {t['elf_bytes']:,} | {t['compile_ms']} | {t['search']} | {note} |")
    return "\n".join(out + ["", "Local LiteSVM, synthetic accounts. Sampling, not a proof. "
                            "A candidate is a lead for a reviewed compiler change; it is never shipped from here.", ""])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("plan")
    q.add_argument("--run-number", type=int, required=True)
    q.add_argument("--event", required=True)
    q = sub.add_parser("load")
    for name in ("transactions", "shards", "index", "seed"):
        q.add_argument(f"--{name}", type=int, required=True)
    sub.add_parser("search")
    q = sub.add_parser("gate")
    q.add_argument("--results", type=Path, required=True)
    q.add_argument("--transactions", type=int)
    q.add_argument("--markdown", type=Path)
    sub.add_parser("update")
    a = p.parse_args(argv)
    if a.cmd == "plan":
        print(json.dumps(plan(a.run_number, a.event), separators=(",", ":")))
    elif a.cmd == "load":
        print(json.dumps(load(a.transactions, a.shards, a.index, a.seed), indent=1))
    elif a.cmd == "search":
        print(json.dumps(search(), indent=1))
    elif a.cmd == "update":
        BASELINE.write_text(json.dumps(baseline_from(search()), indent=1) + "\n", encoding="utf-8")
    else:
        parts = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(a.results.rglob("*.json"))]
        found = [x for x in parts if x["kind"] == "search"]
        if len(found) != 1:
            raise SystemExit("expected exactly one search result")
        report = gate(found[0], [x for x in parts if x["kind"] == "load"],
                      json.loads(BASELINE.read_text(encoding="utf-8")), a.transactions)
        if a.markdown:
            with a.markdown.open("a", encoding="utf-8") as f:
                f.write(markdown(report))
        print(json.dumps(report, indent=1))
        if not report["passed"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
