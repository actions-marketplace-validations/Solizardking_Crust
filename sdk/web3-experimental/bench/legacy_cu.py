#!/usr/bin/env python3
"""Run legacy transactions in LiteSVM and report compute units. Reads one JSON request on stdin."""
import base64
import json
import sys

from solders.account import Account
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import TransactionMetadata

req = json.load(sys.stdin)


def run(b64):
    vm = LiteSVM().with_sigverify(False).with_blockhash_check(False)
    vm.add_program(Pubkey.from_string(req["programId"]), open(req["elf"], "rb").read())
    b = req["budgetAccount"]
    vm.set_account(Pubkey.from_string(req["budget"]), Account(b["lamports"], bytes.fromhex(b["data"]), Pubkey.from_string(b["owner"]), False, 0))
    vm.airdrop(Pubkey.from_string(req["agent"]), 10**10)
    tx = Transaction.from_bytes(base64.b64decode(b64))
    answer = vm.send_transaction(tx)
    ok = isinstance(answer, TransactionMetadata)
    meta = answer if ok else answer.meta()
    logs = list(meta.logs())
    if not ok:
        logs.append("ERR " + str(answer.err()))
    line = next((l for l in logs if l.startswith("Program " + req["programId"] + " consumed")), None)
    return {"ok": ok, "totalCu": meta.compute_units_consumed(),
            "programCu": int(line.split(" consumed ")[1].split(" ")[0]) if line else None, "logs": logs}


print(json.dumps({"plain": run(req["plain"]), "withComputeBudget": run(req["withComputeBudget"])}))
