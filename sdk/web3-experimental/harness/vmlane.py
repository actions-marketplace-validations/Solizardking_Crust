#!/usr/bin/env python3
"""Local execution lane for the web3.js experimental adapter. No network, wallet or real key.

Reads one JSON request per line on stdin and writes one JSON answer per line:

  {"op": "load", "programs": {"<program id>": "<path to .so>"}}
  {"op": "fund", "accounts": [{"address": "...", "lamports": 1000}]}
  {"op": "blockhash"}
  {"op": "exec", "tx": "<base64 v2 wire transaction>", "sigverify": false, "commit": true}
  {"op": "account", "address": "..."}

A v2 transaction (SIMD-0759) is decoded here, independently of the TypeScript reader, and its
instructions run in LiteSVM. LiteSVM executes legacy transactions only, so the v2 message is
re-framed as a legacy message with the same addresses, header, blockhash and instructions, and
the v2 compute unit limit becomes a ComputeBudget instruction that LiteSVM understands. That
re-framing is for this local VM only; nothing is sent anywhere.

With sigverify false (the default) signatures are not checked, as in simulation. With sigverify
true, every Ed25519 typed signature is checked against the v2 message bytes. ML-DSA-44
signatures are not verified here.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys

from solders.account import Account
from solders.compute_budget import set_compute_unit_limit
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.litesvm import LiteSVM
from solders.message import Message
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.transaction import Transaction
from solders.transaction_metadata import TransactionMetadata


class Bad(ValueError):
    pass


class Reader:
    def __init__(self, data: bytes):
        self.d, self.at = data, 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.at + n > len(self.d):
            raise Bad("v2 transaction ends early")
        out = self.d[self.at:self.at + n]
        self.at += n
        return out


def decode_v2(wire: bytes) -> dict:
    r = Reader(wire)
    if r.take(1) != b"\x82":
        raise Bad("not a v2 transaction")
    nsig, ro_signed, ro_unsigned = r.take(3)
    if not 1 <= nsig <= 12:
        raise Bad("v2 transactions require 1 to 12 signers")
    mask = struct.unpack("<I", r.take(4))[0]
    if mask & ~0x1F or (mask & 3) in (1, 2):
        raise Bad("bad config mask")
    blockhash = r.take(32)
    nix, naddr = r.take(2)
    if nix > 64 or naddr > 64 or nsig > naddr:
        raise Bad("bad counts")
    addrs = [r.take(32) for _ in range(naddr)]
    if len(set(addrs)) != len(addrs):
        raise Bad("an address appears twice")
    config = {}
    if mask & 3 == 3:
        config["priorityFeeLamports"] = struct.unpack("<Q", r.take(8))[0]
    if mask & 4:
        config["computeUnitLimit"] = struct.unpack("<I", r.take(4))[0]
    if mask & 8:
        config["loadedAccountsDataSizeLimit"] = struct.unpack("<I", r.take(4))[0]
    if mask & 16:
        config["heapSize"] = struct.unpack("<I", r.take(4))[0]
    heads = [(r.take(1)[0], r.take(1)[0], struct.unpack("<H", r.take(2))[0]) for _ in range(nix)]
    ixs = []
    for prog, count, size in heads:
        idx = list(r.take(count))
        if prog >= naddr or any(i >= naddr for i in idx):
            raise Bad("index out of range")
        ixs.append((prog, idx, r.take(size)))
    message = wire[:r.at]
    sigs = []
    for _ in range(nsig):
        tag = r.take(1)[0]
        if tag == 0:
            sigs.append(("ed25519", r.take(64)))
        elif tag == 1:
            r.take(1)
            sigs.append(("ml-dsa-44", r.take(1312 + 2420)))
        else:
            raise Bad("unknown signature tag")
    if r.at != len(wire):
        raise Bad("trailing bytes")
    return dict(header=(nsig, ro_signed, ro_unsigned), blockhash=blockhash, addrs=addrs, config=config,
                ixs=ixs, message=message, sigs=sigs)


NATIVE = {"1" * 32, "ComputeBudget111111111111111111111111111111"}


class Lane:
    def __init__(self):
        self.programs: dict[str, bytes] = {}
        self.accounts: dict[str, tuple[int, bytes, str]] = {}
        self.nonce = 0

    def fresh(self) -> LiteSVM:
        vm = LiteSVM().with_sigverify(False)
        for pid, elf in self.programs.items():
            vm.add_program(Pubkey.from_string(pid), elf)
        for addr, (lamports, data, owner) in self.accounts.items():
            vm.set_account(Pubkey.from_string(addr), Account(lamports, data, Pubkey.from_string(owner), False, 0))
        return vm

    def snapshot(self, vm: LiteSVM, addrs: list[str]) -> None:
        for a in addrs:
            # Never copy program accounts or native programs back: that would replace the loaded ELF.
            if a in self.programs or a in NATIVE:
                continue
            acc = vm.get_account(Pubkey.from_string(a))
            if acc is None:
                self.accounts.pop(a, None)
            else:
                self.accounts[a] = (acc.lamports, bytes(acc.data), str(acc.owner))

    def blockhash(self) -> str:
        self.nonce += 1
        return str(Hash(hashlib.sha256(b"crust v2 lane blockhash " + struct.pack("<Q", self.nonce)).digest()))

    def execute(self, wire: bytes, sigverify: bool, commit: bool = True) -> dict:
        tx = decode_v2(wire)
        addrs = [str(Pubkey.from_bytes(a)) for a in tx["addrs"]]
        nsig, ro_signed, ro_unsigned = tx["header"]
        if sigverify:
            for i, (scheme, sig) in enumerate(tx["sigs"]):
                if scheme != "ed25519":
                    return {"ok": False, "error": "ML-DSA-44 signatures are not verified by this lane"}
                if sig == bytes(64):
                    return {"ok": False, "error": f"signature {i} is missing"}
                try:
                    good = Signature.from_bytes(sig).verify(Pubkey.from_bytes(tx["addrs"][i]), tx["message"])
                except Exception:
                    good = False
                if not good:
                    return {"ok": False, "error": f"signature {i} does not verify"}
        vm = self.fresh()
        loaded = 0
        for a in addrs:
            acc = vm.get_account(Pubkey.from_string(a))
            loaded += (len(bytes(acc.data)) + 64) if acc is not None else 0

        def run(instructions):
            payer = Pubkey.from_string(addrs[0])
            if vm.get_balance(payer) is None:
                vm.airdrop(payer, 10**9)
            msg = Message.new_with_blockhash(instructions, payer, vm.latest_blockhash())
            return msg, vm.send_transaction(Transaction.populate(msg, [Signature.default()] * msg.header.num_required_signatures))

        legacy = []
        cu = tx["config"].get("computeUnitLimit")
        if cu is not None:
            legacy.append(set_compute_unit_limit(cu))
        for prog, idx, data in tx["ixs"]:
            metas = []
            for i in idx:
                signer = i < nsig
                writable = (i < nsig - ro_signed) or (nsig <= i < len(addrs) - ro_unsigned)
                metas.append(AccountMeta(Pubkey.from_string(addrs[i]), signer, writable))
            legacy.append(Instruction(Pubkey.from_string(addrs[prog]), data, metas))
        msg, answer = run(legacy)
        ok = isinstance(answer, TransactionMetadata)
        meta = answer if ok else answer.meta()
        units = meta.compute_units_consumed()
        result = {"ok": ok, "unitsConsumed": units, "loadedAccountsDataSize": loaded,
                  "logs": list(meta.logs()), "config": {k: str(v) for k, v in tx["config"].items()},
                  "wireBytes": len(wire), "messageBytes": len(tx["message"]),
                  "signatureSchemes": [s for s, _ in tx["sigs"]],
                  "legacyFrame": {"keys": [str(k) for k in msg.account_keys],
                                  "header": [msg.header.num_required_signatures, msg.header.num_readonly_signed_accounts,
                                             msg.header.num_readonly_unsigned_accounts]}}
        if not ok:
            err = answer.err()
            result["error"] = str(err)
            result["code"] = getattr(getattr(err, "err", None), "code", None)
        elif commit:
            self.snapshot(vm, [str(k) for k in msg.account_keys])
        return result


def main() -> None:
    lane = Lane()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            op = req["op"]
            if op == "load":
                for pid, path in req["programs"].items():
                    with open(path, "rb") as f:
                        lane.programs[pid] = f.read()
                out = {"ok": True}
            elif op == "fund":
                for a in req["accounts"]:
                    lane.accounts[a["address"]] = (int(a["lamports"]), bytes.fromhex(a.get("data", "")), a.get("owner", "1" * 32))
                out = {"ok": True}
            elif op == "blockhash":
                out = {"ok": True, "blockhash": lane.blockhash()}
            elif op == "exec":
                out = lane.execute(base64.b64decode(req["tx"]), bool(req.get("sigverify", False)), bool(req.get("commit", True)))
            elif op == "account":
                found = lane.accounts.get(req["address"])
                out = {"ok": True, "lamports": found[0] if found else 0, "data": found[1].hex() if found else "", "owner": found[2] if found else None}
            else:
                out = {"ok": False, "error": f"unknown op {op}"}
        except Exception as e:  # fail closed, report the reason
            out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
