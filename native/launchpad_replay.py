#!/usr/bin/env python3
"""Run the Crust launchpad next to the curve program that is live on Solana mainnet, in one local VM.

    python3 -m native.launchpad_replay [--rust PATH] [--rust-tuned PATH] [--cases N] [--out PATH]

``parity`` sends the same random trades to both programs from the same state and compares every number
that matters: tokens, SOL, reserves, both fee balances, and whether the trade was accepted.
``cost`` measures compute units on the trades both accept. ``--rust`` and
``--rust-tuned`` add the two Rust builds of the same instructions (examples/launchpad/rust).

The mainnet program is the exact ELF read from the chain; see examples/launchpad/README.md. Accounts are
local fixtures with fixed test keys. Nothing here touches a network.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import struct
from pathlib import Path

from compiler.program_sbpf import compile_program

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/launchpad"
SOURCE = HERE / "launchpad.crust"
MAINNET_SHA256 = "822da131e194151a7df013b882d0b2f8e8730081bb111f33285986e1ce8ceaec"
VS, VT, SUPPLY = 30 * 10**9, 73 * 10**12, 10**15
TARGET, MIGRATION, LEAST, REWARD = 85 * 10**9, 6 * 10**9, 10**8, 25 * 10**7
U64 = (1 << 64) - 1


class Failed(Exception):
    pass


def seed(name):
    return hashlib.sha256(b"crust-launchpad:test-only:" + name.encode()).digest()


def mainnet_elf():
    elf = gzip.decompress((HERE / "mainnet/lean-curve.so.gz").read_bytes())
    if hashlib.sha256(elf).hexdigest() != MAINNET_SHA256:
        raise Failed("the mainnet fixture is not the program that was read from the chain")
    return elf


def pack(typ, **values):
    """Account data for a Crust account type; fields that are not given are zero."""
    out = struct.pack("<Q", typ.tag)
    for name, kind in typ.fields:
        value = values.pop(name, bytes(32) if kind == "key" else 0)
        out += value if kind == "key" else struct.pack("<Q", value)
    if values:
        raise KeyError(f"{typ.name} has no {', '.join(values)}")
    return out


def unpack(typ, data):
    return {n: data[typ.offset(n):][:32] if t == "key" else struct.unpack_from("<Q", data, typ.offset(n))[0]
            for n, t in typ.fields}


class Vm:
    """One LiteSVM with a fee payer and a trader. Accounts are planted directly."""

    def __init__(self, programs):
        from solders import __version__
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.runtime, self.pk = f"LiteSVM (solders {__version__})", Pubkey.from_bytes
        self.vm = LiteSVM()
        for name, elf in programs.items():
            self.vm.add_program(self.pk(seed(name)), elf)
        self.payer, self.trader = Keypair.from_seed(seed("payer")), Keypair.from_seed(seed("trader"))
        self.put(bytes(self.payer.pubkey()), b"", bytes(32), 10**16)

    def put(self, address, data, owner, lamports):
        from solders.account import Account
        self.vm.set_account(self.pk(address), Account(lamports, data, self.pk(owner), False, 0))

    def get(self, address):
        a = self.vm.get_account(self.pk(address))
        return (bytes(a.data), a.lamports) if a else (b"", 0)

    def ix(self, program, data, *accounts):
        from solders.instruction import AccountMeta, Instruction
        return Instruction(self.pk(program), data, [AccountMeta(self.pk(bytes(k)), s, w) for k, s, w in accounts])

    def transfer(self, to, lamports):
        return self.transfer_from(self.trader, to, lamports)

    def transfer_from(self, who, to, lamports):
        from solders.system_program import TransferParams, transfer
        return transfer(TransferParams(from_pubkey=who.pubkey(), to_pubkey=self.pk(to), lamports=lamports))

    def send(self, instructions, signers=(), units=None):
        """(error code or 0, compute units of the whole transaction)."""
        from solders.compute_budget import set_compute_unit_limit
        from solders.message import Message
        from solders.transaction import Transaction
        if units:
            instructions = [set_compute_unit_limit(units), *instructions]
        self.vm.expire_blockhash()
        tx = Transaction([self.payer, *signers], Message(instructions, self.payer.pubkey()), self.vm.latest_blockhash())
        if len(bytes(tx)) > 1232:
            raise Failed(f"a {len(bytes(tx))}-byte transaction does not fit in a packet")
        result = self.vm.send_transaction(tx)
        if hasattr(result, "err"):
            err = result.err()
            return getattr(getattr(err, "err", None), "code", None) or repr(err), result.meta().compute_units_consumed()
        return 0, result.compute_units_consumed()


# --- one state, three programs ---------------------------------------------

def rent(size):
    return (128 + size) * 6960


class Mainnet:
    """The Lean curve's own accounts: the 664-byte layout and one-byte opcodes."""
    name, floor = "mainnet", rent(664)

    def __init__(self, vm):
        self.vm, self.id, self.curve, self.position = vm, seed("mainnet"), seed("m-curve"), seed("m-position")

    def plant(self, s):
        d = bytearray(664)
        d[0:32], d[32:64], d[280:312] = seed("coin"), seed("creator"), seed("protocol")
        for off, v in ((64, VT + s["tokens"]), (72, VS + s["sol"]), (80, s["tokens"]), (88, s["sol"]), (96, SUPPLY),
                       (240, MIGRATION), (248, LEAST), (256, TARGET), (264, self.floor), (272, REWARD),
                       (536, s["creator_fees"]), (544, s["protocol_fees"]), (552, 100 | 50 << 32)):
            struct.pack_into("<Q", d, off, v)
        self.vm.put(self.curve, bytes(d), self.id, self.floor + s["sol"] + s["creator_fees"] + s["protocol_fees"])
        self.vm.put(self.position, seed("coin") + bytes(self.vm.trader.pubkey()) + struct.pack("<Q", s["held"]), self.id, rent(72))

    def trade(self, op, amount, minimum):
        return self.vm.ix(self.id, struct.pack("<BQQ", 3 if op == "buy" else 4, amount, minimum), (self.curve, False, True),
                          (self.position, False, True), (self.vm.trader.pubkey(), True, True))

    def claim(self):
        return self.vm.ix(self.id, b"\x09", (self.curve, False, True), (self.vm.payer.pubkey(), True, False),
                          (seed("creator"), False, True), (seed("protocol"), False, True))

    def read(self):
        d, lamports = self.vm.get(self.curve)
        at = lambda off: struct.unpack_from("<Q", d, off)[0]
        if (at(64), at(72)) != (VT + at(80), VS + at(88)):
            raise Failed("the mainnet curve's virtual and real reserves moved apart")
        return {"sol": at(88), "tokens": at(80), "creator_fees": at(536), "protocol_fees": at(544), "full": at(104),
                "held": struct.unpack_from("<Q", self.vm.get(self.position)[0], 64)[0], "cash": lamports - self.floor}


class Crust:
    """The Crust launchpad. A Rust build of the same instructions uses the same accounts."""

    def __init__(self, vm, program, name="crust"):
        self.vm, self.name, self.id = vm, name, seed(name)
        self.curve, self.position = seed(name + "-curve"), seed(name + "-position")
        self.types, self.tags = program.accounts, {i.name: struct.pack("<Q", i.tag) for i in program.instructions}
        self.floor = self.types["Curve"].reserve

    def plant(self, s, **more):
        curve = {"creator": seed("creator"), "fee_wallet": seed("creator"), "protocol": seed("protocol"), "mint": seed("coin"),
                 "vault": seed("vault"), "sol": s["sol"], "coins": s["tokens"], "target": TARGET,
                 "creator_fees": s["creator_fees"], "protocol_fees": s["protocol_fees"], **more}
        self.vm.put(self.curve, pack(self.types["Curve"], **curve), self.id,
                    self.floor + s["sol"] + s["creator_fees"] + s["protocol_fees"])
        typ = self.types["Position"]
        self.vm.put(self.position, pack(typ, curve=self.curve, owner=bytes(self.vm.trader.pubkey()), coins=s["held"]),
                    self.id, typ.reserve)

    def trade(self, op, amount, minimum):
        return self.vm.ix(self.id, self.tags[op] + struct.pack("<QQ", amount, minimum), (self.curve, False, True),
                          (self.position, False, True), (self.vm.trader.pubkey(), True, op == "sell"))

    def claim(self):
        return self.vm.ix(self.id, self.tags["claim_fees"], (self.curve, False, True), (seed("creator"), False, True),
                          (seed("protocol"), False, True))

    def read(self):
        d, lamports = self.vm.get(self.curve)
        c = unpack(self.types["Curve"], d)
        return {"sol": c["sol"], "tokens": c["coins"], "creator_fees": c["creator_fees"], "protocol_fees": c["protocol_fees"],
                "full": c["stage"], "held": unpack(self.types["Position"], self.vm.get(self.position)[0])["coins"],
                "cash": lamports - self.floor}


def draw_state(rng):
    """A state the curve can be in: replay a few exact buys and sells from the start, then add fees."""
    sol, tokens = 0, SUPPLY
    for _ in range(rng.randrange(5)):
        paid = int(10 ** rng.uniform(3, 10.9))
        if sol + paid < TARGET:
            tokens -= paid * (VT + tokens) // (VS + sol + paid)
            sol += paid
        if rng.random() < 0.4 and tokens < SUPPLY:
            amount = rng.randrange(1, SUPPLY - tokens + 1)
            sol -= (VS + sol) * amount // (VT + tokens + amount)
            tokens += amount
    return {"sol": sol, "tokens": tokens, "creator_fees": rng.choice((0, rng.randrange(10**9))),
            "protocol_fees": rng.choice((0, rng.randrange(10**9))), "held": SUPPLY - tokens}


def draw_trade(rng, s):
    op = rng.choice(("buy", "sell"))
    near = max(1, TARGET - s["sol"])
    if op == "buy":
        amount = rng.choice((0, 1, 2, 99, 100, 199, 200, 10**6, int(10 ** rng.uniform(2, 11)), int(10 ** rng.uniform(6, 11)),
                             near, near * 100 // 99 + rng.randrange(-2, 3), rng.randrange(1, 3 * 10**12)))
        quote = (amount - amount // 100) * (VT + s["tokens"]) // (VS + s["sol"] + amount - amount // 100)
    else:
        held = s["held"]
        amount = rng.choice((0, 1, 40_000, held, held + 1, rng.randrange(held + 1), rng.randrange(held + 1),
                             int(10 ** rng.uniform(3, 15))))
        gross = (VS + s["sol"]) * amount // (VT + s["tokens"] + amount)
        quote = gross - gross // 100
    minimum = rng.choice((0, 0, max(quote, 0), max(quote, 0), max(quote, 0) + 1, quote // 2))
    return op, max(amount, 0), minimum


def attempt(vm, side, s, op, amount, minimum):
    """(accepted, compute units of the program alone, state after, seller's change in SOL)."""
    side.plant(s)
    who = bytes(vm.trader.pubkey())
    vm.put(who, b"", bytes(32), 10**16)
    steps = ([vm.transfer(side.curve, amount)] if op == "buy" and amount else []) + [side.trade(op, amount, minimum)]
    code, units = vm.send(steps, [vm.trader])
    if isinstance(code, str) and "InstructionError" not in code:
        raise Failed(f"{side.name}: the transaction never reached the program: {code}")
    after = side.read()
    return code == 0, units - 150 * (len(steps) - 1), after, vm.get(who)[1] - 10**16, code


def compare(sides, vm, cases, rng_seed=20261223):
    rng = random.Random(rng_seed)
    counts = {"buy": [0, 0], "sell": [0, 0]}
    filled, units = 0, {side.name: {"buy": [], "sell": []} for side in sides}
    for n in range(cases):
        s = draw_state(rng)
        op, amount, minimum = draw_trade(rng, s)
        rows = [attempt(vm, side, s, op, amount, minimum) for side in sides]
        for side, row in zip(sides[1:], rows[1:]):
            if (row[0], row[2], row[3]) != (rows[0][0], rows[0][2], rows[0][3]):
                raise Failed(f"case {n}: {op} {amount} (minimum {minimum}) from {s}: "
                             f"{sides[0].name} {rows[0]} but {side.name} {row}")
        ok = rows[0][0]
        counts[op][ok] += 1
        if ok:
            filled += rows[0][2]["full"]
            for side, row in zip(sides, rows):
                units[side.name][op].append(row[1])
        elif rows[0][2] != {**s, "full": 0, "cash": s["sol"] + s["creator_fees"] + s["protocol_fees"]}:
            raise Failed(f"case {n}: a refused trade changed something")
    if not (filled and all(min(c) > cases // 50 for c in counts.values())):
        raise Failed(f"the sample is too one-sided: {counts}, {filled} filled")
    return {"cases": cases, "seed": rng_seed, "disagreements": 0, "filled_the_curve": filled,
            **{op: {"accepted": c[1], "refused": c[0]} for op, c in counts.items()}}, units


def claims(sides, vm):
    """Pay out fees on each program: same amounts to the same two wallets."""
    s, out, seen = {"sol": 5 * 10**9, "tokens": SUPPLY - 10**14, "creator_fees": 12345678, "protocol_fees": 87654321, "held": 0}, {}, set()
    for side in sides:
        side.plant(s)
        for who in ("creator", "protocol"):
            vm.put(seed(who), b"", bytes(32), 10**9)
        code, units = vm.send([side.claim()])
        if code:
            raise Failed(f"{side.name}: claim failed with {code}")
        out[side.name] = units
        seen.add((vm.get(seed("creator"))[1], vm.get(seed("protocol"))[1], tuple(side.read().values())))
    if len(seen) != 1:
        raise Failed("the programs paid out different fees")
    return out


def middle(rows):
    rows = sorted(rows)
    return {"median": rows[len(rows) // 2], "worst": rows[-1], "trades": len(rows)}


def run(cases=2000, rust=None, rust_tuned=None):
    build = compile_program(SOURCE.read_text(encoding="utf-8"))
    programs = {"mainnet": mainnet_elf(), "crust": build.elf, **{n: Path(p).read_bytes() for n, p in (("rust", rust), ("rust_tuned", rust_tuned)) if p}}
    vm = Vm(programs)
    sides = [Mainnet(vm), *(Crust(vm, build.program, n) for n in programs if n != "mainnet")]
    parity, units = compare(sides, vm, cases)
    claim = claims(sides, vm)
    return {"schema": "crust/launchpad-replay/v1", "runtime": vm.runtime, "network": "local", "deployed": False,
            "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "programs": {n: {"elf_sha256": hashlib.sha256(e).hexdigest(), "elf_bytes": len(e)} for n, e in programs.items()},
            "parity": parity,
            "compute_units": {n: {"buy": middle(u["buy"]), "sell": middle(u["sell"]), "claim_fees": claim[n]}
                              for n, u in units.items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rust")
    ap.add_argument("--rust-tuned")
    ap.add_argument("--cases", type=int, default=2000)
    ap.add_argument("--out")
    args = ap.parse_args()
    text = json.dumps(run(args.cases, args.rust, args.rust_tuned), indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
