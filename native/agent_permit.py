#!/usr/bin/env python3
"""Replay the agent-permission check beside Metaplex's own registry and Core code.

usage: python3 -m native.agent_permit --out-dir DIR [--validator PATH] [--no-agave]

1. Lean checks the rules in chains/demos/agent_permit.crust, and Z3 checks the compiled program.
2. Metaplex's registry code, built from pinned source and run on this machine, grants and revokes a
   delegate. The records it writes are the ones the Crust program reads.
3. Each case is put to Metaplex Core's own approval function and to the Crust program, in LiteSVM
   and, when solana-test-validator is available, on a local Agave validator.

No wallet, RPC or real agent is used. All keys are fixed test keys inside the local runtimes.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from compiler import sbpf_agent_permit as P

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "chains/demos/agent_permit.crust"
PROOF = ROOT / "chains/demos/receipts/agent_permit.receipt.json"
CRATE = ROOT / "sdk/metaplex-agent-reference"
RECEIPT = ROOT / "native/receipts/agent-permit.json"
METAPLEX = {"registry": {"repository": "https://github.com/metaplex-foundation/mpl-agent",
                         "commit": "a46fba6a13f079c0bc5d4abd983fe12a95905bd6"},
            "core": {"repository": "https://github.com/metaplex-foundation/mpl-core",
                     "commit": "c85a8f2749db92dba69111b79916df1cf523fded"}}
SYSTEM, DAY = bytes(32), 86_400


class PermitError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise PermitError(message)


def keypair(name):
    from solders.keypair import Keypair
    return Keypair.from_seed(hashlib.sha256(b"crust-agent-permit:test-only:" + name.encode()).digest())


def key(name):
    return bytes(keypair(name).pubkey())


PROGRAM = "permit-program"


def note(agent, delegate, owner, expires):
    """The demo's own expiry note. Nothing in Metaplex writes or reads it."""
    return P.NOTE_TAG + agent + delegate + owner + expires.to_bytes(8, "little")


def expected(case, now):
    """The answer written out independently of the Crust source and the compiler."""
    record, agent = case["record"], case["agent"]
    if len(record["data"]) not in (0, 104):
        return 1
    if not record["data"]:
        return 6000
    if agent["program"] != P.CORE_PROGRAM or len(agent["data"]) < 43 or agent["data"][0] != 1:
        return 1
    n = case["note"]
    for code, ok in (
            (6000, record["program"] == P.TOOLS_PROGRAM and record["data"][0] == 2),
            (6001, record["data"][72:104] == agent["key"]),
            (6002, record["data"][40:72] == case["delegate"]),
            (6003, case["signed"]),
            (6004, n["program"] == key(PROGRAM) and n["data"][:72] == P.NOTE_TAG + agent["key"] + case["delegate"]),
            (6005, n["data"][72:104] == agent["data"][1:33]),
            (6006, now < int.from_bytes(n["data"][104:], "little"))):
        if not ok:
            return code
    return 0


# -- Metaplex's side -------------------------------------------------------------------------

class Metaplex:
    def __init__(self):
        subprocess.run(["cargo", "build", "--release", "--locked", "--quiet"], cwd=CRATE, check=True)
        self.bin = CRATE / "target/release"

    def asset(self, owner):
        out = subprocess.run([self.bin / "core_check", "--asset", owner.hex()], capture_output=True, text=True, check=True)
        return bytes.fromhex(out.stdout.strip())

    def story(self, owner, delegate, agent, stranger):
        """Metaplex's register, grant and revoke, with the record account after each step."""
        out = subprocess.run([self.bin / "registry", *(x.hex() for x in (owner, delegate, agent, stranger, self.asset(owner)))],
                             capture_output=True, text=True, check=True)
        story = json.loads(out.stdout.splitlines()[-1])      # the lines before it are the registry's own log
        for step in story["steps"]:
            step["record"] = {"program": bytes.fromhex(step["record"]["program"]),
                              "data": bytes.fromhex(step["record"]["data"]), "lamports": step["record"]["lamports"]}
        return story

    def decide(self, cases):
        """Core's own answer for each case, and the owner Core reads from the agent."""
        text = "".join(" ".join((c["record"]["program"].hex(), c["record"]["data"].hex() or "-", c["agent"]["key"].hex(),
                                 c["delegate"].hex(), c["agent"]["data"].hex() or "-")) + "\n" for c in cases)
        lines = subprocess.run([self.bin / "core_check"], input=text, capture_output=True, text=True, check=True).stdout.splitlines()
        lines = [line[7:] for line in lines if line.startswith("answer ")]     # the rest is Core's own log
        check(len(lines) == len(cases), "Core skipped a case")
        return [line.split() for line in lines]


# -- cases -------------------------------------------------------------------------------------

def build_cases(metaplex, now):
    """Each case has its own agent, owner and delegate, so all of them can share one ledger."""
    cases = []

    def add(name, change=lambda c: None, step="owner grants", expires=now + DAY, want=0):
        tag = f"case{len(cases)}-"
        owner, delegate, agent, stranger = (key(tag + r) for r in ("owner", "delegate", "agent", "stranger"))
        story = metaplex.story(owner, delegate, agent, stranger)
        record = next(s["record"] for s in story["steps"] if s["step"] == step)
        case = {"name": name, "want": want, "tag": tag, "delegate": delegate, "signer": tag + "delegate", "signed": True,
                "record": dict(record, key=bytes.fromhex(story["record_address"])),
                "agent": {"key": agent, "program": P.CORE_PROGRAM, "data": metaplex.asset(owner)},
                "note": {"key": key(tag + "note"), "program": key(PROGRAM), "data": note(agent, delegate, owner, expires)}}
        change(case)
        check(expected(case, now) == want, name + ": the case does not test what it says")
        cases.append(case)

    def sold(c):
        c["agent"]["data"] = metaplex.asset(key(c["tag"] + "new-owner"))

    def other_delegate(c):
        c.update(delegate=key(c["tag"] + "stranger"), signer=c["tag"] + "stranger")

    def other_agent(c):
        c["agent"]["key"] = key(c["tag"] + "other-agent")
        c["note"]["data"] = note(c["agent"]["key"], c["delegate"], key(c["tag"] + "owner"), now + DAY)

    def unsigned(c):
        c["signed"] = False

    def note_of_another(c):
        c["note"]["data"] = note(c["agent"]["key"], key(c["tag"] + "stranger"), key(c["tag"] + "owner"), now + DAY)

    def forged_note(c):
        c["note"]["program"] = key("another-program")

    def forged_record(c):
        c["record"]["program"] = key("another-program")

    def stranger_note(c):
        c["note"]["data"] = note(c["agent"]["key"], c["delegate"], key(c["tag"] + "stranger"), now + DAY)

    add("granted by the owner, not expired")
    add("grant expired a day ago", expires=now - DAY, want=6006)
    add("delegate revoked by the owner", step="owner revokes", want=6000)
    add("delegate never granted", step="delegate registers a profile", want=6000)
    add("agent sold after the grant", sold, want=6005)
    add("a stranger uses someone else's grant", other_delegate, want=6002)
    add("a grant for a different agent", other_agent, want=6001)
    add("the delegate did not sign", unsigned, want=6003)
    add("the note names a different delegate", note_of_another, want=6004)
    add("the note was written by another program", forged_note, want=6004)
    add("the note was set by someone who does not own the agent", stranger_note, want=6005)
    add("the record was written by another program", forged_record, want=6000)
    return cases


def instruction(case):
    from solders.instruction import AccountMeta, Instruction
    from solders.pubkey import Pubkey
    pk = Pubkey.from_bytes
    metas = [AccountMeta(pk(case["note"]["key"]), False, False), AccountMeta(pk(case["delegate"]), case["signed"], False),
             AccountMeta(pk(case["record"]["key"]), False, False), AccountMeta(pk(case["agent"]["key"]), False, False)]
    return Instruction(pk(key(PROGRAM)), b"", metas)


def transaction(case, blockhash):
    from solders.message import Message
    from solders.transaction import Transaction
    payer = keypair("fee-payer")
    signers = [payer] + ([keypair(case["signer"])] if case["signed"] else [])
    return Transaction(signers, Message([instruction(case)], payer.pubkey()), blockhash)


def accounts(case):
    rent = lambda data: (128 + len(data)) * 6960
    rows = [(case[k]["key"], case[k]["program"], case[k]["data"], rent(case[k]["data"])) for k in ("note", "agent")]
    if case["record"]["lamports"]:
        rows.append((case["record"]["key"], case["record"]["program"], case["record"]["data"], case["record"]["lamports"]))
    return rows


class Lite:
    def __init__(self, elf, now):
        from solders import __version__
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.name, self.pk, self.vm = f"LiteSVM (solders {__version__})", Pubkey.from_bytes, LiteSVM()
        self.vm.add_program(self.pk(key(PROGRAM)), elf)
        self.vm.airdrop(keypair("fee-payer").pubkey(), 10 ** 12)
        self.set_time(now)

    def set_time(self, now):
        clock = self.vm.get_clock()
        clock.unix_timestamp = now
        self.vm.set_clock(clock)

    def load(self, case):
        from solders.account import Account
        self.vm.set_account(self.pk(case["record"]["key"]), Account(0, b"", self.pk(SYSTEM)))
        for address, program, data, lamports in accounts(case):
            self.vm.set_account(self.pk(address), Account(lamports, data, self.pk(program)))

    def state(self, case):
        rows = [self.vm.get_account(self.pk(case[k]["key"])) for k in ("note", "record", "agent")]
        return [None if a is None or not a.lamports else (a.lamports, bytes(a.owner), bytes(a.data)) for a in rows]

    def run(self, case):
        """(exit code, compute units, whether the three accounts are unchanged)"""
        self.load(case)
        before = self.state(case)
        self.vm.expire_blockhash()
        result = self.vm.send_transaction(transaction(case, self.vm.latest_blockhash()))
        same = self.state(case) == before
        if hasattr(result, "err"):
            code = getattr(result.err().err, "code", None)
            check(code is not None, f"unexpected runtime error {result.err()}")
            return code, result.meta().compute_units_consumed(), same
        return 0, result.compute_units_consumed(), same


class Agave:
    """A loopback-only validator with the program and every fixture in genesis."""

    def __init__(self, validator, elf, cases):
        from solders.pubkey import Pubkey
        self.pk, self.work = Pubkey.from_bytes, Path(tempfile.mkdtemp(prefix="crust-agent-permit-"))
        ports = []
        for _ in range(3):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports.append(str(s.getsockname()[1]))
        (self.work / "permit.so").write_bytes(elf)
        command = [str(validator), "--bind-address", "127.0.0.1", "--reset", "--quiet", "--ledger", str(self.work / "ledger"),
                   "--rpc-port", ports[0], "--faucet-port", ports[1], "--gossip-port", ports[2],
                   "--mint", str(keypair("fee-payer").pubkey()),
                   "--bpf-program", str(self.pk(key(PROGRAM))), str(self.work / "permit.so")]
        for case in cases:
            for address, program, data, lamports in accounts(case):
                path = self.work / f"{self.pk(address)}.json"
                path.write_text(json.dumps({"pubkey": str(self.pk(address)), "account": {
                    "lamports": lamports, "data": [base64.b64encode(data).decode(), "base64"], "owner": str(self.pk(program)),
                    "executable": False, "rentEpoch": 0, "space": len(data)}}))
                command += ["--account", str(self.pk(address)), str(path)]
        self.url = "http://127.0.0.1:" + ports[0]
        self.child = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 90
        while True:
            check(self.child.poll() is None, "the validator exited early")
            check(time.monotonic() < deadline, "the validator did not start in 90 seconds")
            try:
                if self.rpc("getHealth") == "ok" and self.rpc("getSlot", {"commitment": "confirmed"}) > 1:
                    break
            except (OSError, PermitError):
                pass
            time.sleep(0.3)
        self.name = f"agave {self.rpc('getVersion')['solana-core']} (local validator)"

    def close(self):
        self.child.kill()
        self.child.wait()
        shutil.rmtree(self.work, ignore_errors=True)

    def rpc(self, method, *params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        request = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        reply = json.load(opener.open(request, timeout=10))
        check("error" not in reply, f"{method}: {reply.get('error')}")
        return reply["result"]

    def state(self, case):
        keys = [str(self.pk(case[k]["key"])) for k in ("note", "record", "agent")]
        rows = self.rpc("getMultipleAccounts", keys, {"encoding": "base64", "commitment": "confirmed"})["value"]
        return [None if a is None else (a["lamports"], a["owner"], a["data"][0]) for a in rows]

    def run(self, case):
        from solders.hash import Hash
        before = self.state(case)
        blockhash = self.rpc("getLatestBlockhash", {"commitment": "confirmed"})["value"]["blockhash"]
        raw = base64.b64encode(bytes(transaction(case, Hash.from_string(blockhash)))).decode()
        signature = self.rpc("sendTransaction", raw, {"encoding": "base64", "skipPreflight": True})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            found = self.rpc("getTransaction", signature, {"commitment": "confirmed", "maxSupportedTransactionVersion": 0})
            if found:
                error = found["meta"]["err"]
                code = 0 if error is None else error["InstructionError"][1]["Custom"]
                return code, found["meta"]["computeUnitsConsumed"], self.state(case) == before
            time.sleep(0.1)
        raise PermitError("the transaction was not confirmed in 30 seconds")


def replay(chain, cases, core):
    rows = []
    for case, (decision, _) in zip(cases, core):
        code, units, same = chain.run(case)
        check(code == case["want"], f"{chain.name}: {case['name']}: expected {case['want']}, got {code}")
        check(same, f"{chain.name}: {case['name']}: an account changed")
        rows.append({"case": case["name"], "metaplex_core": decision, "crust_check": "allows" if code == 0 else "refuses",
                     "error_code": code or None, "compute_units": units, "accounts_unchanged": True})
    return rows


def timeline(lite, metaplex, now):
    """One agent over time: grant, the last second, expiry, a new note, then Metaplex's revoke."""
    owner, delegate, agent = key("time-owner"), key("time-delegate"), key("time-agent")
    story = metaplex.story(owner, delegate, agent, key("time-stranger"))
    records = {s["step"]: s["record"] for s in story["steps"]}
    case = {"delegate": delegate, "signer": "time-delegate", "signed": True,
            "record": dict(records["owner grants"], key=bytes.fromhex(story["record_address"])),
            "agent": {"key": agent, "program": P.CORE_PROGRAM, "data": metaplex.asset(owner)},
            "note": {"key": key("time-note"), "program": key(PROGRAM), "data": note(agent, delegate, owner, now + 3600)}}
    rows = []

    def step(name, at, want):
        lite.set_time(at)
        code, _, same = lite.run(case)
        check(code == want == expected(case, at) and same, f"timeline: {name}: expected {want}, got {code}")
        rows.append({"step": name, "seconds": at - now, "metaplex_core": metaplex.decide([case])[0][0], "error_code": code or None})
    step("the owner grants for one hour", now, 0)
    step("the last second", now + 3599, 0)
    step("the hour is up", now + 3600, 6006)
    case["note"]["data"] = note(agent, delegate, owner, now + 7200)
    step("the owner extends it", now + 3601, 0)
    case["record"].update(records["owner revokes"])
    step("the owner revokes early", now + 3602, 6000)
    lite.set_time(now)
    return rows


def compare_with_core(lite, metaplex, now, count, seed=33):
    """Random records and keys: the Crust check passes Metaplex's part exactly when Core approves."""
    rng, cases = random.Random(seed), []
    people, agents = [key(f"person{i}") for i in range(3)], [key(f"agent{i}") for i in range(2)]
    base = metaplex.story(people[0], people[1], agents[0], people[2])["steps"][2]["record"]
    assets = {o: metaplex.asset(o) for o in people}
    for _ in range(count):
        data = bytearray(base["data"])
        if rng.random() < 0.2:
            data[40:72] = rng.choice(people)
        if rng.random() < 0.2:
            data[72:104] = rng.choice(agents)
        roll = rng.random()
        if roll < 0.25:                                 # one bit anywhere in the record
            data[rng.randrange(104)] ^= 1 << rng.randrange(8)
        elif roll < 0.35:
            data = bytearray()
        who, agent = 1 if rng.random() < 0.8 else rng.randrange(3), agents[rng.random() < 0.15]
        cases.append({
            "delegate": people[who], "signer": f"person{who}", "signed": True,
            "record": {"key": key("random-record"), "data": bytes(data), "lamports": 1_614_720,
                       "program": P.TOOLS_PROGRAM if rng.random() < 0.85 else rng.choice((SYSTEM, P.CORE_PROGRAM))},
            "agent": {"key": agent, "program": P.CORE_PROGRAM, "data": assets[rng.choice(people)]},
            "note": {"key": key("random-note"), "program": key(PROGRAM),
                     "data": note(agent, people[who], people[0], now + rng.choice((-1, 0, 1, DAY)))}})
    tally = {}
    for case, (decision, owner) in zip(cases, metaplex.decide(cases)):
        code, _, same = lite.run(case)
        check(code == expected(case, now) and same, f"random case: expected {expected(case, now)}, got {code}")
        check((decision == "approves") == (code not in (6000, 6001, 6002)), f"Core {decision}, Crust {code}")
        check(bytes.fromhex(owner) == case["agent"]["data"][1:33], "Core reads a different owner")
        tally[decision] = tally.get(decision, 0) + 1
    return {"cases": count, "core": tally, "disagreements": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--validator", help="path to solana-test-validator; found on PATH by default")
    p.add_argument("--no-agave", action="store_true", help="LiteSVM only")
    a = p.parse_args()
    missing = [t for t in ("cargo", "lean", "git") if not shutil.which(t)]
    try:
        import solders  # noqa: F401
        from verify.agent_permit import prove
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing) + " (see docs/agent-permit.md)")
    out = a.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "crustcli", "verify", str(PROOF)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    print("rules     4 statements proved in Lean")
    source = SPEC.read_text(encoding="utf-8")
    elf = P.compile_agent_permit(source)
    (out / "agent_permit.so").write_bytes(elf)
    proof = prove(source, elf)
    print(f"binary    {len(elf)} bytes proved against the rules on all {proof['result']['paths']} paths")
    metaplex, now = Metaplex(), int(time.time())
    registry = [{k: s[k] for k in ("step", "accepted", "error")} for s in metaplex.story(
        *(key("story-" + r) for r in ("owner", "delegate", "agent", "stranger")))["steps"]]
    check([(s["accepted"], s["error"]) for s in registry] == [(True, None), (False, 10), (True, None), (False, 13), (True, None)],
          "Metaplex's registry did not behave as expected")
    print("metaplex  registry code granted and revoked a delegate, and refused a stranger twice")
    cases = build_cases(metaplex, now)
    core = metaplex.decide(cases)
    lite = Lite(elf, now)
    runs = [{"runtime": lite.name, "passed": True, "cases": replay(lite, cases, core), "timeline": timeline(lite, metaplex, now),
             "random_against_core": compare_with_core(lite, metaplex, now, 4000)}]
    print(f"replay    {len(cases)} cases, a timeline and 4000 random records pass on {lite.name}")
    validator = None if a.no_agave else a.validator or shutil.which("solana-test-validator")
    if validator:
        agave = Agave(validator, elf, cases)
        try:
            runs.append({"runtime": agave.name, "passed": True, "cases": replay(agave, cases, core)})
        finally:
            agave.close()
        print(f"replay    {len(cases)} cases pass on {agave.name}")
    else:
        print("replay    Agave not run: solana-test-validator was not found or --no-agave was given")
    receipt = {
        "schema": "crust/protocol-replay/v1",
        "protocol": "Metaplex agent execution delegates, with an expiry",
        "instructions": {"check": "read-only: may this delegate act for this agent now?"},
        "reference": METAPLEX,
        "crust": {"sources": {SPEC.name: hashlib.sha256(source.encode()).hexdigest()}},
        "binary": [{"file": "agent_permit.so", "bytes": len(elf), "sha256": hashlib.sha256(elf).hexdigest()}],
        "rules_proof": {"checker": "Lean 4.36.0", "status": "proved", "receipt": str(PROOF.relative_to(ROOT))},
        "binary_proof": {k: v for k, v in proof.items() if k != "result"} | {
            "result": {k: v for k, v in proof["result"].items() if k != "seconds"}},
        "metaplex_registry": registry,
        "runtimes": runs,
        "execution": {
            "real": ["the exact Crust ELF above, the clock sysvar and signature checks, in each runtime",
                     "Metaplex's register, grant and revoke code, on the host", "Metaplex Core's approval function, on the host"],
            "seeded": ["the agent, record and note accounts are written into each runtime",
                       "the agent's identity account, and the rent sysvar and System Program calls the registry makes"],
            "mocked": []},
        "added_by_this_demo": ["the expiry note and its layout: Metaplex's record has no expiry",
                               "the rule that a grant ends when the agent changes owner"],
        "not_covered": ["Metaplex's deployed programs and Core's full execute instruction", "how the owner writes the note",
                        "compressed agents"],
        "not_claimed": ["enforcement: Metaplex Core does not call this check, so a delegate who skips it is not stopped",
                        "custody or signing for an agent", "a proof of Metaplex's code", "a deployment", "a security audit",
                        "endorsement by Metaplex"],
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"receipt   {out / 'receipt.json'}")


if __name__ == "__main__":
    main()
