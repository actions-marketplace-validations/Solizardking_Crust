#!/usr/bin/env python3
"""BOT-04 refusal/boundary replay: local LiteSVM only, synthetic, no funds."""
import sys, json, hashlib, struct
from pathlib import Path
_here = Path(__file__).resolve()
ROOT = next((a for a in _here.parents if (a / "sdk/python").exists()), _here.parents[1] / "Crust")
sys.path[:0] = [str(ROOT), str(ROOT / "sdk/python")]
from crust_sdk import LocalVm, prove
from crust_sdk.app import address_bytes

SRC = Path(__file__).with_name("lantern_vault.crust")
U64_MAX = (1 << 64) - 1
build = prove(SRC)
vm = LocalVm(build); app = vm.app
payer = vm.wallet("bot04-payer"); owner = vm.wallet("bot04-owner"); wrong = vm.wallet("bot04-wrong")
acct = vm.address("bot04-lantern")
cases = []

def state():
    try: return vm.read("Lantern", acct)
    except Exception: return None

def run(name, *ixs):
    before = vm.data(acct)
    r = vm.send(*ixs)
    cases.append({"case": name, "verdict": "accepted" if r.ok else "rejected",
                  "error_code": r.code, "message": r.error, "compute_units": r.units,
                  "state_after": state(),
                  "account_bytes_unchanged": (before == vm.data(acct)) if not r.ok else None,
                  "logs": list(r.logs)})
    print(f"{name}: {'accepted' if r.ok else 'rejected'} code={r.code} msg={r.error!r} state={state()}")

run("open cap=100 (owner signer)", app.create("Lantern", acct, payer),
    app.instruction("open", {"lantern": acct, "owner": owner}, {"cap": 100}))
run("tip 0", app.instruction("tip", {"lantern": acct}, {"amount": 0}))
run("tip 60", app.instruction("tip", {"lantern": acct}, {"amount": 60}))
run("tip 41 (past cap)", app.instruction("tip", {"lantern": acct}, {"amount": 41}))
run("tip u64-max (overflow trap case)", app.instruction("tip", {"lantern": acct}, {"amount": U64_MAX}))
run("tip 40 (exactly to cap)", app.instruction("tip", {"lantern": acct}, {"amount": 40}))
run("withdraw 0", app.instruction("withdraw", {"lantern": acct, "owner": owner}, {"amount": 0}))
run("withdraw 101 (more than balance)", app.instruction("withdraw", {"lantern": acct, "owner": owner}, {"amount": 101}))
run("withdraw 10 wrong key", app.instruction("withdraw", {"lantern": acct, "owner": wrong}, {"amount": 10}))
run("withdraw 100 (exactly balance)", app.instruction("withdraw", {"lantern": acct, "owner": owner}, {"amount": 100}))
run("withdraw 1 from empty", app.instruction("withdraw", {"lantern": acct, "owner": owner}, {"amount": 1}))

# Counter overflow: seed a synthetic account with tips=u64-max, balance<cap, then tip 1.
# Layout from IDL decode order: discriminator? inspect by decoding current data offsets via app.
data = bytearray(vm.data(acct))
print("account data len", len(data), data.hex())
# find tips value (2) as little-endian u64 and set to max
for off in range(0, len(data) - 7):
    if struct.unpack_from("<Q", data, off)[0] == 2:
        struct.pack_into("<Q", data, off, U64_MAX)
        print("tips field offset", off)
        break
vm._put(acct, 10**9, bytes(data), app.program_id)
print("seeded state", state())
run("tip 1 with tips=u64-max (counter overflow)", app.instruction("tip", {"lantern": acct}, {"amount": 1}))

out = {"schema": "bot04/refusal-replay/v1", "scope": "local LiteSVM, synthetic only, signature verification disabled in SDK test VM",
       "source_sha256": hashlib.sha256(SRC.read_bytes()).hexdigest(),
       "elf_sha256": build.sha256, "elf_bytes": len(build.elf),
       "proof_status": build.receipt["status"],
       "rules_proved": sum(r["status"] == "proved" for r in build.receipt["rules"]),
       "cases": cases}
Path(__file__).with_name("refusal-replay.json").write_text(json.dumps(out, indent=2) + "\n")
print("wrote refusal-replay.json")
