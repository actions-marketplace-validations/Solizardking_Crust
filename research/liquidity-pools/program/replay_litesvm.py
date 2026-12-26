#!/usr/bin/env python3
"""Local LiteSVM replay of the compiled fictional LP pool program.

Usage, from the repository root, with a Python that has Solders 0.29.0 (LiteSVM):
    python3 research/liquidity-pools/program/replay_litesvm.py --elf PATH --write
    python3 research/liquidity-pools/program/replay_litesvm.py --elf PATH --check

Every fixture case in ../fixtures.json is loaded straight into local program
accounts, then each step is sent as one transaction. After every step the pool
and position accounts are decoded and compared with ../reference.py: accept or
reject, reserves, LP supply, protocol buckets and every position's shares.
Rejected steps must leave every account byte unchanged.

Local only: LiteSVM runs in this process. No RPC, cluster, wallet, token account
or funds. Output is deterministic and uses repo-relative paths only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LP = HERE.parent
ROOT = LP.parents[1]
sys.path.insert(0, str(LP))

import reference  # noqa: E402

FIXTURES = LP / "fixtures.json"
IDL = HERE / "fictional_lp_pool.idl.json"
RESULTS = HERE / "replay_results.json"
LABELS = ("fict-alice", "fict-bob", "fict-carol", "fict-dave")
# The compiled program sees one position per call. It checks that the acting
# position holds at most lp_supply shares, but it cannot see the other positions,
# so it cannot reject a pool whose positions together differ from lp_supply.
KNOWN_DIFFERENCES = {
    "deposit-position-sum-mismatch": "program checks only the acting position's shares <= lp_supply; the reference also checks that all positions sum to lp_supply",
}
U64 = 2**64


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


class Replay:
    def __init__(self, elf: bytes):
        import solders
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey

        if solders.__version__ != "0.29.0":
            raise RuntimeError("expected Solders 0.29.0")
        self.solders_version = solders.__version__
        self.Pubkey, self.LiteSVM = Pubkey, LiteSVM
        idl = json.loads(IDL.read_text(encoding="utf-8"))
        self.disc = {i["name"]: bytes(i["discriminator"]) for i in idl["instructions"]}
        self.pool_disc = bytes(next(a["discriminator"] for a in idl["accounts"] if a["name"] == "Pool"))
        self.pos_disc = bytes(next(a["discriminator"] for a in idl["accounts"] if a["name"] == "Position"))
        self.elf = elf
        seed = lambda label: hashlib.sha256(("crust-lp-fictional:" + label).encode()).digest()
        self.program = Keypair.from_seed(seed("program"))
        self.payer = Keypair.from_seed(seed("payer"))
        self.authority = Keypair.from_seed(seed("authority"))
        self.pool = Keypair.from_seed(seed("pool"))
        self.holders = {label: Keypair.from_seed(seed(label)) for label in LABELS}
        self.positions = {label: Keypair.from_seed(seed("position:" + label)) for label in LABELS}

    # ---- account codecs ----
    def pack_pool(self, s: dict) -> bytes:
        return (self.pool_disc + bytes(self.authority.pubkey())
                + struct.pack("<7Q", s["reserve_a"], s["reserve_b"], s["lp_supply"],
                              s["protocol_bucket_a"], s["protocol_bucket_b"], s["fee_bps"], s["protocol_bps"]))

    def pack_position(self, label: str, shares: int) -> bytes:
        return (self.pos_disc + bytes(self.pool.pubkey()) + bytes(self.holders[label].pubkey())
                + struct.pack("<Q", shares))

    def unpack_pool(self, data: bytes) -> dict:
        vals = struct.unpack("<7Q", data[40:96])
        return dict(zip(("reserve_a", "reserve_b", "lp_supply", "protocol_bucket_a",
                         "protocol_bucket_b", "fee_bps", "protocol_bps"), vals))

    def unpack_position(self, data: bytes) -> int:
        return struct.unpack("<Q", data[72:80])[0]

    # ---- VM ----
    def fresh_vm(self, state: dict):
        from solders.account import Account
        from solders.transaction_metadata import TransactionMetadata

        vm = self.LiteSVM()
        pid = self.program.pubkey()
        vm.add_program(pid, self.elf)
        if not isinstance(vm.airdrop(self.payer.pubkey(), 10**12), TransactionMetadata):
            raise RuntimeError("local fixture funding failed")
        rent = vm.minimum_balance_for_rent_exemption(96)
        vm.set_account(self.pool.pubkey(), Account(rent, self.pack_pool(state), pid))
        for label in LABELS:
            vm.set_account(self.positions[label].pubkey(),
                           Account(rent, self.pack_position(label, state["positions"].get(label, 0)), pid))
        return vm

    def snapshot(self, vm) -> dict:
        pool = self.unpack_pool(bytes(vm.get_account(self.pool.pubkey()).data))
        pool["positions"] = {}
        for label in LABELS:
            account = vm.get_account(self.positions[label].pubkey())
            if account is None:
                continue
            shares = self.unpack_position(bytes(account.data))
            if shares:
                pool["positions"][label] = shares
        return pool

    def raw(self, vm) -> list:
        keys = [self.pool.pubkey()] + [self.positions[l].pubkey() for l in LABELS]
        return [bytes(vm.get_account(k).data) for k in keys]

    def raw_or_missing(self, vm) -> list:
        """Like raw(), but records None for accounts the lifecycle has not created yet."""
        keys = [self.pool.pubkey()] + [self.positions[l].pubkey() for l in LABELS]
        out = []
        for k in keys:
            account = vm.get_account(k)
            out.append(None if account is None else bytes(account.data))
        return out

    def send(self, vm, ix):
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata

        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer(ix, self.payer.pubkey(), [self.payer, *self.signers], vm.latest_blockhash())
        result = vm.send_transaction(tx)
        ok = isinstance(result, TransactionMetadata)
        cu = None
        if ok:
            units = result.compute_units_consumed
            cu = units() if callable(units) else units
        return ok, cu

    def instruction(self, step: dict, ref_out: dict):
        from solders.instruction import AccountMeta, Instruction

        pid = self.program.pubkey()
        op = step["op"]
        pool = AccountMeta(self.pool.pubkey(), False, True)
        if op in ("initial_deposit", "deposit", "redeem"):
            who = step["who"]
            holder = self.holders[who]
            metas = [pool, AccountMeta(self.positions[who].pubkey(), False, True), AccountMeta(holder.pubkey(), True, False)]
            self.signers = [holder]
        if op == "initial_deposit":
            a, b = step["amount_a"], step["amount_b"]
            claimed = ref_out["outputs"].get("shares", 0) if ref_out["status"] == 0 else 1
            if a >= U64 or b >= U64:
                raise ValueError("fixture value does not fit u64")
            data = self.disc["initial_deposit"] + struct.pack("<3Q", a, b, claimed)
        elif op == "deposit":
            data = self.disc["deposit"] + struct.pack("<2Q", step["amount_a"], step["max_b"])
        elif op == "redeem":
            data = self.disc["redeem"] + struct.pack("<Q", step["shares"])
        elif op == "swap":
            name = "swap_a_to_b" if step["direction"] == "a_to_b" else "swap_b_to_a"
            data = self.disc[name] + struct.pack("<2Q", step["amount_in"], step["min_out"])
            metas = [pool]
            self.signers = []
        else:
            raise ValueError("unknown op")
        return [Instruction(pid, data, metas)]

    def lifecycle(self) -> dict:
        """Create a pool and positions through the program, then run one of each operation."""
        from solders.instruction import AccountMeta, Instruction
        from solders.system_program import CreateAccountParams, create_account
        from solders.transaction_metadata import TransactionMetadata

        vm = self.LiteSVM()
        pid = self.program.pubkey()
        vm.add_program(pid, self.elf)
        vm.airdrop(self.payer.pubkey(), 10**12)
        rows = []

        def create(kp, space):
            rent = vm.minimum_balance_for_rent_exemption(space)
            return create_account(CreateAccountParams(from_pubkey=self.payer.pubkey(), to_pubkey=kp.pubkey(),
                                                      lamports=rent, space=space, owner=pid))

        def run(name, ixs, signers, expect_ok):
            self.signers = signers
            before = self.raw_or_missing(vm)
            ok, cu = self.send(vm, ixs)
            after = self.raw_or_missing(vm)
            # A refused step must leave every pool and position account byte unchanged.
            unchanged = ok or before == after
            rows.append({"step": name, "accepted": ok, "expected_accepted": expect_ok,
                         "rejected_state_unchanged": unchanged, "compute_units": cu})

        pool_meta = AccountMeta(self.pool.pubkey(), True, True)
        run("create_pool", [create(self.pool, 96), Instruction(pid, self.disc["create_pool"] + struct.pack("<2Q", 30, 5),
            [pool_meta, AccountMeta(self.authority.pubkey(), True, False)])], [self.pool, self.authority], True)
        for label in ("fict-alice", "fict-bob"):
            pos = self.positions[label]
            run("open_position " + label, [create(pos, 80), Instruction(pid, self.disc["open_position"],
                [AccountMeta(pos.pubkey(), True, True), AccountMeta(self.pool.pubkey(), False, False),
                 AccountMeta(self.holders[label].pubkey(), True, False)])], [pos, self.holders[label]], True)
        alice, bob = self.holders["fict-alice"], self.holders["fict-bob"]
        pa, pb = self.positions["fict-alice"], self.positions["fict-bob"]
        pm = AccountMeta(self.pool.pubkey(), False, True)
        # The wrong claimed share count (floor(sqrt(5_000_000 * 3_000_000)) + 1) is sent while the
        # pool is still empty, before the successful initial deposit. Otherwise the nonempty-pool
        # precondition would refuse it whether or not the square-root check works.
        empty_before = self.snapshot(vm)
        run("initial_deposit wrong claimed_shares", [Instruction(pid, self.disc["initial_deposit"] + struct.pack("<3Q", 5_000_000, 3_000_000, 3_872_984),
            [pm, AccountMeta(pa.pubkey(), False, True), AccountMeta(alice.pubkey(), True, False)])], [alice], False)
        rows[-1]["pool_empty_before"] = (empty_before["lp_supply"] == 0 and empty_before["reserve_a"] == 0
                                         and empty_before["reserve_b"] == 0 and not empty_before["positions"])
        run("initial_deposit", [Instruction(pid, self.disc["initial_deposit"] + struct.pack("<3Q", 5_000_000, 3_000_000, 3_872_983),
            [pm, AccountMeta(pa.pubkey(), False, True), AccountMeta(alice.pubkey(), True, False)])], [alice], True)
        run("deposit", [Instruction(pid, self.disc["deposit"] + struct.pack("<2Q", 77_777, reference.MAX),
            [pm, AccountMeta(pb.pubkey(), False, True), AccountMeta(bob.pubkey(), True, False)])], [bob], True)
        run("swap_a_to_b", [Instruction(pid, self.disc["swap_a_to_b"] + struct.pack("<2Q", 123_457, 0), [pm])], [], True)
        run("swap_b_to_a", [Instruction(pid, self.disc["swap_b_to_a"] + struct.pack("<2Q", 65_537, 0), [pm])], [], True)
        run("redeem", [Instruction(pid, self.disc["redeem"] + struct.pack("<Q", 60_106),
            [pm, AccountMeta(pb.pubkey(), False, True), AccountMeta(bob.pubkey(), True, False)])], [bob], True)
        run("redeem more than held", [Instruction(pid, self.disc["redeem"] + struct.pack("<Q", 1_000_000_000),
            [pm, AccountMeta(pb.pubkey(), False, True), AccountMeta(bob.pubkey(), True, False)])], [bob], False)
        state = self.snapshot(vm)
        wrong = next(r for r in rows if r["step"] == "initial_deposit wrong claimed_shares")
        return {"steps": rows, "final_state": state,
                "passed": all(r["accepted"] == r["expected_accepted"] and r["rejected_state_unchanged"] for r in rows)
                and wrong["pool_empty_before"]}


def expected_deposit_without_aggregate_check(s: dict, step: dict):
    """Deposit result the reference would produce if it skipped only its aggregate-position check.

    Returns None unless the reference rejects this deposit for exactly one reason: the
    positions together differ from lp_supply (status 5). Every other reference check on the
    state and on the deposit is applied unchanged, so the returned state is the ordinary
    deposit transition (reserves, supply, buckets and position balances).
    """
    if step["op"] != "deposit":
        return None
    who, amount_a, max_b = step["who"], int(step["amount_a"]), int(step["max_b"])
    if amount_a > reference.MAX or max_b > reference.MAX:
        return None
    nums = [s[k] for k in reference.STATE_KEYS] + list(s["positions"].values())
    if any(n < 0 for n in nums) or any(n > reference.MAX for n in nums):
        return None
    if sum(s["positions"].values()) == s["lp_supply"]:
        return None  # the aggregate check is not what the reference rejects here
    if s["lp_supply"] == 0 or s["reserve_a"] == 0 or s["reserve_b"] == 0:
        return None
    if s["positions"].get(who, 0) > s["lp_supply"]:
        return None  # the program itself checks the acting position against lp_supply
    if amount_a == 0:
        return None
    matched = reference.ceil_fraction(reference.Fraction(amount_a * s["reserve_b"], s["reserve_a"]))
    shares = (amount_a * s["lp_supply"]) // s["reserve_a"]
    if max(matched, s["reserve_a"] + amount_a, s["reserve_b"] + matched, s["lp_supply"] + shares) > reference.MAX:
        return None
    if shares == 0 or matched > max_b:
        return None
    positions = dict(s["positions"])
    positions[who] = positions.get(who, 0) + shares
    return dict(s, reserve_a=s["reserve_a"] + amount_a, reserve_b=s["reserve_b"] + matched,
                lp_supply=s["lp_supply"] + shares, positions=dict(sorted(positions.items())))


def compare_state(onchain: dict, ref: dict) -> bool:
    keys = ("reserve_a", "reserve_b", "lp_supply", "protocol_bucket_a", "protocol_bucket_b", "fee_bps", "protocol_bps")
    return all(onchain[k] == ref[k] for k in keys) and onchain["positions"] == ref["positions"]


def build(elf_path: Path) -> dict:
    elf = elf_path.read_bytes()
    rp = Replay(elf)
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    cases, cu_by_op = [], {}
    totals = dict(steps=0, accepted=0, rejected=0, mismatches=0, rejected_state_changed=0)
    for case in fixtures["cases"]:
        start = reference.pool_state(case.get("state", {}))
        vm = rp.fresh_vm(start)
        ref_state = start
        rows = []
        for index, step in enumerate(case["steps"]):
            ref_out = reference.apply(ref_state, step)
            before = rp.raw(vm)
            ok, cu = rp.send(vm, rp.instruction(step, ref_out))
            after = rp.raw(vm)
            onchain = rp.snapshot(vm)
            expect_ok = ref_out["status"] == 0
            state_ok = compare_state(onchain, ref_out["state"])
            unchanged = ok or before == after
            match = ok == expect_ok and state_ok and unchanged
            known = case["id"] in KNOWN_DIFFERENCES
            known_state_ok = None
            if known:
                # The difference must be exactly: the reference rejects only because all
                # positions together differ from lp_supply, the program accepts, and the
                # accepted state equals the ordinary deposit transition. Any other resulting
                # reserves, supply, buckets or position balances is a mismatch.
                expected = expected_deposit_without_aggregate_check(ref_state, step)
                known_state_ok = expected is not None and compare_state(onchain, expected)
                match = ((not expect_ok) and ref_out["status"] == reference.BAD_STATE and ok
                         and expected is not None and known_state_ok)
            totals["steps"] += 1
            totals["accepted" if ok else "rejected"] += 1
            totals["mismatches"] += not match
            totals["rejected_state_changed"] += not unchanged
            name = step["op"] + ("_" + step["direction"] if step["op"] == "swap" else "")
            if ok:
                cu_by_op.setdefault(name, []).append(cu)
            rows.append({"index": index, "op": name, "known_difference": known, "vm_accepted": ok, "reference_status": ref_out["status"],
                         "state_matches_reference": state_ok, "rejected_state_unchanged": unchanged,
                         "compute_units": cu, "match": match})
            if known:
                rows[-1]["state_matches_expected_deposit"] = known_state_ok
            ref_state = ref_out["state"]
        cases.append({"id": case["id"], "known_difference": case["id"] in KNOWN_DIFFERENCES,
                      "passed": all(r["match"] for r in rows), "steps": rows})
    life = rp.lifecycle()
    cu = {}
    for name, vals in sorted(cu_by_op.items()):
        cu[name] = {"accepted_calls": len(vals), "min": min(vals), "median": statistics.median(vals), "max": max(vals)}
    all_passed = all(c["passed"] for c in cases) and life["passed"]
    return {
        "schema": "crust-lp-fictional-pool-litesvm-replay-v1",
        "scope": "Local LiteSVM replay of the compiled fictional LP pool program against the independent reference on the fixed fixtures. Not a proof, not an audit, not a deployment.",
        "provenance": {
            "program_source": "research/liquidity-pools/program/fictional_lp_pool.crust",
            "program_source_sha256": sha256(HERE / "fictional_lp_pool.crust"),
            "elf_sha256": hashlib.sha256(elf).hexdigest(),
            "elf_bytes": len(elf),
            "idl": "research/liquidity-pools/program/fictional_lp_pool.idl.json",
            "idl_sha256": sha256(IDL),
            "fixtures": "research/liquidity-pools/fixtures.json",
            "fixtures_sha256": sha256(FIXTURES),
            "reference": "research/liquidity-pools/reference.py",
            "reference_sha256": sha256(LP / "reference.py"),
            "runtime": "LiteSVM / Solders " + rp.solders_version,
            "command": "python3 research/liquidity-pools/program/replay_litesvm.py --elf <compiled fictional_lp_pool.so> --check",
        },
        "summary": {
            "cases": len(cases),
            "cases_passed": sum(c["passed"] for c in cases),
            **totals,
            "lifecycle_passed": life["passed"],
            "known_differences": dict(sorted(KNOWN_DIFFERENCES.items())),
            "known_difference_cases_confirmed": sum(c["passed"] for c in cases if c["known_difference"]),
            "all_passed": all_passed,
        },
        "compute_units_accepted_fixture_calls": cu,
        "lifecycle": life,
        "cases": cases,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--elf", required=True, type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = canonical(build(args.elf))
    if args.write:
        RESULTS.write_text(text, encoding="utf-8")
        print("wrote research/liquidity-pools/program/replay_results.json")
    elif args.check:
        if not RESULTS.exists() or RESULTS.read_text(encoding="utf-8") != text:
            print("replay_results.json is missing or differs from a fresh run", file=sys.stderr)
            return 1
        print("replay_results.json matches a fresh run")
    else:
        sys.stdout.write(text)
    summary = json.loads(text)["summary"]
    if args.write or args.check:
        print(json.dumps(summary, sort_keys=True))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
