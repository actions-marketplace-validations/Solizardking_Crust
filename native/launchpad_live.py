#!/usr/bin/env python3
"""The same walk as ``launchpad_walk``, as real transactions on a Solana test network.

    python3 -m native.launchpad_live --secret FILE --launchpad ADDRESS --verifier PATH --out PATH
    python3 -m native.launchpad_live --network devnet --source PATH ...   # after examples/launchpad/DEVNET.md

EdgeNet, or Devnet when named. The genesis hash is compared with the pinned one before every transaction, and there
is no fallback from one network to another. Their SOL is free and worthless. FILE holds 32 random bytes that exist for this run alone; every wallet in the walk is derived from it.
Never use a wallet you care about. Attacks are sent without a preflight check, so the cluster itself refuses them.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import time
from pathlib import Path

from compiler.program_sbpf import compile_program
from crustcli.solana_ops import GENESIS, rpc_call

from . import launchpad_devnet, launchpad_walk
from .launchpad_replay import SOURCE, Failed

LOADER_DATA_HEAD, SLICE = 45, 16_000
WALLETS = {"alice": 110, "creator": 2, "thief": 5, "agent": 1, "crank": 1, "protocol": 1}  # SOL
DEVNET_WALLETS = {"alice": 10, "creator": 0.1, "thief": 1.5, "agent": 0.1, "crank": 0.1, "protocol": 0.1}
DEVNET_BUDGET = 13  # SOL the payer needs for one Devnet walk
NAMES = {"edgenet": "EdgeNet", "devnet": "Devnet"}
network = "edgenet"  # main() sets it once, before the first request


def rpc(method, params=(), tries=6):
    for n in range(tries):
        try:
            return rpc_call(network, method, list(params))
        except Exception as error:  # a busy or briefly unreachable endpoint
            if n == tries - 1:
                raise Failed(f"{method}: {error}") from None
            time.sleep(2 * n + 1)


def check_network():
    seen = rpc("getGenesisHash")
    if seen != GENESIS[network]:
        raise Failed(f"this is not the pinned {NAMES[network]}: {seen}")


class LiveWorld(launchpad_walk.World):
    can_plant = False

    def __init__(self, launchpad, payer, source):
        from solders.pubkey import Pubkey
        self.pk, self.payer, self.runtime = Pubkey.from_bytes, payer, f"Solana {NAMES[network]} " + rpc("getVersion")["solana-core"]
        self.genesis = GENESIS[network]
        if network == "devnet":
            self.target, self.fill = launchpad_devnet.TARGET, launchpad_devnet.FILL
        # EdgeNet runs the ordinary build. Devnet runs the optimized one, which is the build the proof is about.
        self.build = compile_program(source, optimize=network == "devnet")
        self.program, self.types = self.build.program, self.build.program.accounts
        self.verifier_id, self.id = self.types["Verdict"].owner, bytes(Pubkey.from_string(launchpad))
        self.rows, self.made, self.rent, self.last = [], 0, {}, None
        self.ins = {i.name: i for i in self.program.instructions}
        self.codes = launchpad_walk.require_codes(self.program)
        self.sent = 0

    def wallet(self, name, sol=0):
        from solders.keypair import Keypair
        pair = Keypair.from_seed(launchpad_walk.seed("wallet:" + name))
        self.must(self.send([self.transfer_from(self.payer, bytes(pair.pubkey()), round((DEVNET_WALLETS if network == "devnet" else WALLETS)[name] * 10**9))]))
        return pair

    def account(self, size, owner, lamports=None):
        if size not in self.rent:
            self.rent[size] = rpc("getMinimumBalanceForRentExemption", [size])
        return super().account(size, owner, lamports or self.rent[size])

    def put(self, *_):
        raise Failed("accounts cannot be planted on a real network")

    def get(self, address):
        value = rpc("getAccountInfo", [str(self.pk(address)), {"encoding": "base64", "commitment": "confirmed"}])["value"]
        return (base64.b64decode(value["data"][0]), value["lamports"]) if value else (b"", 0)

    def send(self, instructions, signers=(), units=None):
        from solders.compute_budget import set_compute_unit_limit
        from solders.hash import Hash
        from solders.message import Message
        from solders.transaction import Transaction
        if units:
            instructions = [set_compute_unit_limit(units), *instructions]
        check_network()
        recent = rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["value"]
        tx = Transaction([self.payer, *signers], Message(instructions, self.payer.pubkey()), Hash.from_string(recent["blockhash"]))
        raw = base64.b64encode(bytes(tx)).decode()
        self.last, self.sent = str(tx.signatures[0]), self.sent + 1
        for _ in range(40):  # sending the same signed transaction again cannot run it twice
            rpc("sendTransaction", [raw, {"encoding": "base64", "skipPreflight": True, "maxRetries": 5}])
            time.sleep(1.5)
            status = rpc("getSignatureStatuses", [[self.last]])["value"][0]
            if status and status["confirmationStatus"] in ("confirmed", "finalized"):
                break
            if rpc("getBlockHeight", [{"commitment": "confirmed"}]) > recent["lastValidBlockHeight"]:
                raise Failed(f"transaction {self.last} expired")
        else:
            raise Failed(f"transaction {self.last} was not confirmed")
        for _ in range(20):
            found = rpc("getTransaction", [self.last, {"commitment": "confirmed", "maxSupportedTransactionVersion": 0}])
            if found:
                break
            time.sleep(1)
        else:
            raise Failed(f"transaction {self.last} has no record")
        meta = found["meta"]
        err, used = meta["err"], meta.get("computeUnitsConsumed")
        if err is None:
            return 0, used
        inner = err.get("InstructionError", [None, None])[1] if isinstance(err, dict) else None
        return (inner["Custom"] if isinstance(inner, dict) and "Custom" in inner else repr(err)), used

    def receipt(self):
        return {"signature": self.last}

    def step(self, *args, **more):
        used = super().step(*args, **more)
        self.rows[-1].update(self.receipt())
        print(f"  {self.rows[-1]['result'] or 'ok':>5}  {self.rows[-1]['step']}", flush=True)
        return used


def on_chain(program):
    """The program's bytes and the slot they were deployed in, as the cluster has them now."""
    from solders.pubkey import Pubkey
    head = base64.b64decode(rpc("getAccountInfo", [program, {"encoding": "base64"}])["value"]["data"][0])
    data = b""
    while len(data) % SLICE == 0:  # the RPC helper caps the size of one answer
        part = {"encoding": "base64", "commitment": "confirmed", "dataSlice": {"offset": len(data), "length": SLICE}}
        more = base64.b64decode(rpc("getAccountInfo", [str(Pubkey(head[4:36])), part])["value"]["data"][0])
        data += more
        if not more:
            break
    return data[LOADER_DATA_HEAD:], int.from_bytes(data[4:12], "little")


def run(secret, launchpad, verifier, source):
    from solders.keypair import Keypair
    from solders.pubkey import Pubkey
    private = lambda name: hashlib.sha256(secret + name.encode()).digest()
    launchpad_walk.seed = private  # every wallet, account and post-quantum key comes from this run's secret
    check_network()
    payer = Keypair.from_seed(private("payer"))
    if network == "devnet":
        held = rpc("getBalance", [str(payer.pubkey())])["value"]
        if held < DEVNET_BUDGET * 10**9:
            raise Failed(f"send {DEVNET_BUDGET} Devnet SOL to {payer.pubkey()} first. It holds {held / 10**9:g}")
    w = LiveWorld(launchpad, payer, source)
    programs = {}
    for name, address, elf in (("launchpad", launchpad, w.build.elf), ("verifier", str(Pubkey(w.verifier_id)), verifier)):
        data, slot = on_chain(address)
        if data[:len(elf)] != elf or any(data[len(elf):]):
            raise Failed(f"the {name} on {NAMES[network]} is not the build from this repository")
        programs[name] = {"address": address, "elf_sha256": hashlib.sha256(elf).hexdigest(), "deployed_slot": slot}
    first = rpc("getSlot")
    launchpad_walk.walk(verifier, w)
    return {"schema": "crust/launchpad-live/v1", "network": f"solana-{network}", "genesis": GENESIS[network], "runtime": w.runtime,
            "slots": [first, rpc("getSlot")], "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "programs": programs, "transactions": w.sent,
            "passed": sum(not r["step"].startswith("refused") for r in w.rows),
            "refused": sum(r["step"].startswith("refused") for r in w.rows), "steps": w.rows}


def main():
    global network
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("secret", "launchpad", "verifier", "out"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--network", choices=NAMES, default="edgenet")
    ap.add_argument("--source", help="the launchpad source; needed for Devnet, where the verifier has its own address")
    args = ap.parse_args()
    if (args.network == "devnet") != bool(args.source):
        raise SystemExit("--source goes with --network devnet: the file that native.launchpad_devnet wrote")
    network = args.network
    source = Path(args.source or SOURCE).read_text(encoding="utf-8")
    if network == "devnet":
        launchpad_devnet.check_source(source)
        launchpad_devnet.check_verifier(Path(args.verifier).read_bytes())
    secret = Path(args.secret).read_bytes()
    if len(secret) != 32:
        raise SystemExit("the secret file must hold 32 random bytes")
    try:
        row = run(secret, args.launchpad, Path(args.verifier).read_bytes(), source)
    except Failed as error:
        raise SystemExit(f"stopped: {error}") from None
    Path(args.out).write_text(json.dumps(row, indent=1) + "\n", encoding="utf-8")
    print(f"{row['passed']} steps passed, {row['refused']} attacks refused, {row['transactions']} transactions")


if __name__ == "__main__":
    main()
