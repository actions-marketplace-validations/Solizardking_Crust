#!/usr/bin/env python3
"""Take one token through the whole Crust launchpad in LiteSVM, and attack it on the way.

    python3 -m native.launchpad_walk [--verifier PATH] [--out PATH]

Every account is created by a transaction, through the real SPL Token program, as an app would do it.
With ``--verifier`` the post-quantum steps run too: a real ML-DSA-44 signature, checked on chain by the
program in examples/launchpad/pq-verifier. All keys are fixed test values. Nothing touches a network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from compiler.program import ERR_ACCOUNT, ERR_ARITHMETIC, TOKEN_PROGRAM_BYTES as TOKEN
from compiler.program_sbpf import compile_program
from crustcli.solana_ops import EDGENET_GENESIS

from .launchpad_replay import MIGRATION, REWARD, SOURCE, SUPPLY, VS, VT, Failed, Vm, seed, unpack

SYSTEM = bytes(32)
DOMAIN = b"crust:launchpad-request:ml-dsa-44:v1\0"
STAGE_LEN, VERDICT_LEN, CHUNK = 40 + 1312 + 2420, 120, 900
FEE_WALLET, KEY = 1, 2


def require_codes(program):
    """Error code by (instruction tag, text): two instructions may have a ``require`` with the same text."""
    starts = sorted((i.line, struct.pack("<Q", i.tag)) for i in program.instructions)
    return {(max(t for t in starts if t[0] < r.line)[1], r.text): r.code for r in program.requires}


class World(Vm):
    can_plant = True
    genesis = EDGENET_GENESIS         # the network the post-quantum requests are signed for
    target, fill = 85 * 10**9, 90 * 10**9  # SOL raised at graduation, and the buy that gets there

    def __init__(self, verifier=None, source=None):
        self.build = compile_program(source or SOURCE.read_text(encoding="utf-8"), optimize=True)
        self.program, self.types = self.build.program, self.build.program.accounts
        self.verifier_id = self.types["Verdict"].owner
        super().__init__({"launchpad": self.build.elf})
        if verifier:
            self.vm.add_program(self.pk(self.verifier_id), verifier)
        self.id, self.rows, self.made = seed("launchpad"), [], 0
        self.ins = {i.name: i for i in self.program.instructions}
        self.codes = require_codes(self.program)

    def receipt(self):
        """What a step's row says about its transaction. A local VM has nothing to look up."""
        return {}

    # --- plumbing ---
    def wallet(self, name, sol=0):
        from solders.keypair import Keypair
        pair = Keypair.from_seed(seed("wallet:" + name))
        if sol:
            self.put(bytes(pair.pubkey()), b"", SYSTEM, sol * 10**9)
        return pair

    def account(self, size, owner, lamports=None):
        from solders.keypair import Keypair
        from solders.system_program import CreateAccountParams, create_account
        self.made += 1
        pair = Keypair.from_seed(seed(f"account:{self.made}"))
        lamports = lamports or self.vm.minimum_balance_for_rent_exemption(size)
        return pair, create_account(CreateAccountParams(from_pubkey=self.payer.pubkey(), to_pubkey=pair.pubkey(),
                                                        lamports=lamports, space=size, owner=self.pk(owner)))

    def must(self, result):
        if result[0]:
            raise Failed(f"a setup step failed with {result[0]}")
        return result[1]

    def of(self, account):
        """The address that holds a program account's tokens."""
        from solders.pubkey import Pubkey
        return bytes(Pubkey.find_program_address([account], self.pk(self.id))[0])

    def tokens(self, mint, owner):
        pair, create = self.account(165, TOKEN)
        self.must(self.send([create, self.ix(TOKEN, b"\x12" + owner, (pair.pubkey(), False, True), (mint, False, False))], [pair]))
        return bytes(pair.pubkey())

    def balance(self, account):
        return struct.unpack_from("<Q", self.get(account)[0], 64)[0]

    def call(self, name, accounts, *values):
        """One instruction. Accounts by name; the ones Crust adds are filled in here."""
        ins, metas = self.ins[name], []
        for n, kind, _ in ins.accounts:
            if kind == "authority":
                key = self.of(accounts[n[:-len("_authority")]])
            else:
                key = {"system": SYSTEM, "token_program": TOKEN}.get(kind) or accounts[n]
            metas.append((key, kind in ("signer", "payer", "new"), kind in ("mut", "new", "payer", "wallet", "mut_tokens")))
        data = struct.pack("<Q", ins.tag) + b"".join(v if isinstance(v, bytes) else struct.pack("<Q", v) for v in values)
        if len(data) != ins.size:
            raise Failed(f"{name}: wrong number of values")
        return self.ix(self.id, data, *metas)

    def new(self, typ):
        t = self.types[typ]
        return self.account(t.size, self.id, t.reserve)

    def state(self, typ, account):
        return unpack(self.types[typ], self.get(account)[0])

    def step(self, what, instructions, signers, want=0, units=None):
        """``want`` is 0, an error code, or the text of the ``require`` that must refuse it."""
        code, used = self.send(instructions, signers, units)
        want = self.codes[bytes(instructions[-1].data)[:8], want] if isinstance(want, str) else want
        if code != want:
            raise Failed(f"{what}: got {code}, expected {want}")
        self.rows.append({"step": what, "result": code, "compute_units": used})
        return used

    # --- post-quantum requests ---
    def request(self, pq, subject, value, kind, epoch, sent=None, domain=DOMAIN, genesis=None):
        """Sign a request, have the verifier check it. Returns (code, units, verdict)."""
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from solders.pubkey import Pubkey
        body = subject + value + struct.pack("<QQ", kind, epoch)
        genesis = genesis or bytes(Pubkey.from_string(self.genesis))
        blob = pq.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) + pq.sign(domain + genesis + self.verifier_id + body)
        me = bytes(self.payer.pubkey())
        stage, create = self.account(STAGE_LEN, self.verifier_id)
        address = bytes(stage.pubkey())
        self.must(self.send([create, self.ix(self.verifier_id, b"\0", (address, True, True), (me, True, False))], [stage]))
        for at in range(0, len(blob), CHUNK):
            self.must(self.send([self.ix(self.verifier_id, b"\1" + struct.pack("<H", at) + blob[at:at + CHUNK],
                                         (address, False, True), (me, True, False))]))
        verdict, create = self.account(VERDICT_LEN, self.verifier_id)
        self.must(self.send([create], [verdict]))
        code, units = self.send([self.ix(self.verifier_id, b"\2" + (sent or body), (address, False, False),
                                         (verdict.pubkey(), True, True))], [verdict], units=1_400_000)
        return code, units, bytes(verdict.pubkey())


def pq_key(name):
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    return MLDSA44PrivateKey.from_seed_bytes(seed("pq:" + name))


def key_hash(pq):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return hashlib.sha256(pq.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).digest()


def mint(w, creator, revoke=True, amount=SUPPLY):
    """A 6-decimal SPL token whose whole supply sits with the creator."""
    me = bytes(creator.pubkey())
    coin, create = w.account(82, TOKEN)
    address = bytes(coin.pubkey())
    w.must(w.send([create, w.ix(TOKEN, b"\x14\x06" + me + b"\0", (address, False, True))], [coin]))
    held = w.tokens(address, me)
    steps = [w.ix(TOKEN, b"\x07" + struct.pack("<Q", amount), (address, False, True), (held, False, True), (me, True, False))]
    if revoke:
        steps.append(w.ix(TOKEN, b"\x06\0\0", (address, False, True), (me, True, False)))
    w.must(w.send(steps, [creator]))
    return address, held


def walk(verifier=None, world=None):
    w = world or World(verifier)
    creator, alice, thief, agent, crank = (w.wallet(n, 500) for n in ("creator", "alice", "thief", "agent", "crank"))
    protocol, me = bytes(w.wallet("protocol", 1).pubkey()), lambda k: bytes(k.pubkey())

    # --- launch ---
    def launch(coin, held):
        pair, create = w.new("Curve")
        w.must(w.send([w.transfer_from(w.payer, w.of(me(pair)), 10**6)]))
        vault = w.tokens(coin, w.of(me(pair)))
        go = w.call("launch", dict(curve=me(pair), creator=me(creator), coin=coin, from_wallet=held, vault=vault), protocol, w.target)
        return pair, vault, [create, go]
    coin, held = mint(w, creator, revoke=False)
    pair, _, steps = launch(coin, held)
    w.step("refused: launch while the creator can still mint more", steps, [pair, creator], ERR_ACCOUNT)
    coin, held = mint(w, creator, amount=SUPPLY - 1)
    pair, _, steps = launch(coin, held)
    w.step("refused: launch with less than the full supply", steps, [pair, creator], "coin.supply == total_supply() && coin.decimals == 6")
    coin, held = mint(w, creator)
    pair, vault, steps = launch(coin, held)
    w.step("launch", steps, [pair, creator])
    curve = me(pair)

    def position(owner):
        p, create = w.new("Position")
        w.step("open a position", [create, w.call("open_position", dict(position=me(p), curve=curve), owner)], [p])
        return me(p)
    hers, his = position(me(alice)), position(me(thief))

    # --- trade ---
    def buy(who, pos, paid, minimum=0, deposit=None):
        deposit = paid if deposit is None else deposit
        return ([w.transfer_from(who, curve, deposit)] if deposit else []) + [
            w.call("buy", dict(curve=curve, position=pos, buyer=me(who)), paid, minimum)]
    quote = (99 * 10**7) * (VT + SUPPLY) // (VS + 99 * 10**7)
    w.step("refused: buy with a minimum one token unit too high", buy(alice, hers, 10**9, quote + 1), [alice],
           "out > 0 && out >= minimum && out < curve.coins")
    w.step("buy for 1 SOL", buy(alice, hers, 10**9, quote), [alice])
    if w.state("Position", hers)["coins"] != quote or quote != 34_277_831_558_567:  # the mainnet curve gives this too
        raise Failed("the first buy does not match the mainnet curve")
    w.step("refused: buy without paying", buy(thief, his, 10**9, deposit=0), [thief],
           "curve.available >= curve.sol + curve.creator_fees + curve.protocol_fees + paid")
    w.step("refused: sell someone else's position", [w.call("sell", dict(curve=curve, position=hers, seller=me(thief)), 1000, 0)],
           [thief], "position.owner == seller")
    w.step("refused: sell tokens the position does not hold",
           [w.call("sell", dict(curve=curve, position=his, seller=me(thief)), 10**9, 0)], [thief], ERR_ARITHMETIC)
    w.step("sell a tenth", [w.call("sell", dict(curve=curve, position=hers, seller=me(alice)), quote // 10, 0)], [alice])

    # --- an agent with a spending limit ---
    allowance, create = w.new("Allowance")
    allow = me(allowance)
    w.step("give an agent 2 SOL to spend", [create, w.call("open_allowance", dict(allowance=allow, owner=me(alice), curve=curve), me(agent)),
                                            w.transfer_from(alice, allow, 2 * 10**9)], [allowance, alice])

    def agent_buy(who, pos, paid):
        return [w.call("agent_buy", dict(curve=curve, position=pos, allowance=allow, agent=me(who)), paid, 0)]
    w.step("the agent buys for its owner", agent_buy(agent, hers, 15 * 10**8), [agent])
    w.step("refused: the agent spends past its limit", agent_buy(agent, hers, 6 * 10**8), [agent], 4)
    w.step("refused: the agent buys for someone else", agent_buy(agent, his, 10**8), [agent], "position.owner == allowance.owner")
    w.step("refused: another key uses the allowance", agent_buy(thief, hers, 10**8), [thief], "agent == allowance.agent")
    w.step("refused: the agent takes the rest", [w.call("close_allowance", dict(allowance=allow, owner=me(agent)))], [agent],
           "owner == allowance.owner")
    w.step("the owner takes the rest back", [w.call("close_allowance", dict(allowance=allow, owner=me(alice)))], [alice])

    # --- fees, and who may move them ---
    def claim(to):
        return [w.call("claim_fees", dict(curve=curve, fee_wallet=to, protocol=protocol))]
    w.step("refused: claim the fees to another wallet", claim(me(thief)), [], "fee_wallet == curve.fee_wallet")
    due, before = w.state("Curve", curve)["creator_fees"], w.get(me(creator))[1]
    w.step("claim the fees", claim(me(creator)), [])
    if w.get(me(creator))[1] != before + due:
        raise Failed("the creator got the wrong amount")
    pq, bad = (pq_key(n) for n in ("creator", "thief")) if verifier else (None, None)
    locked = key_hash(pq) if pq else seed("agent key")
    w.step("lock the fee wallet to a post-quantum key",
           [w.call("lock_fee_wallet", dict(curve=curve, creator=me(creator)), locked)], [creator])
    w.step("refused: redirect the fees with the creator's Ed25519 key alone",
           [w.call("set_fee_wallet", dict(curve=curve, creator=me(creator)), me(thief))], [creator], "curve.locked == 0")
    w.step("refused: replace the key with the Ed25519 key alone",
           [w.call("lock_fee_wallet", dict(curve=curve, creator=me(creator)), seed("other"))], [creator], "curve.locked == 0")
    if verifier:
        post_quantum(w, curve, creator, thief, pq, bad)

    # --- fill, graduate, redeem ---
    pool, pool_create = w.new("Pool")
    w.must(w.send([w.transfer_from(w.payer, w.of(me(pool)), 10**6)]))
    pool_vault = w.tokens(coin, w.of(me(pool)))
    graduate = [w.call("graduate", dict(curve=curve, pool=me(pool), vault=vault, pool_vault=pool_vault, protocol=protocol,
                                        crank=me(crank)))]
    w.step("refused: graduate too early", [pool_create, *graduate], [pool, crank], "curve.stage == 1")
    redeem_to = w.tokens(coin, me(alice))
    redeem = lambda who, pos, n, to=redeem_to: [w.call("redeem", dict(curve=curve, position=pos, owner=me(who), vault=vault, to=to), n)]
    w.step("refused: redeem before graduation", redeem(alice, hers, 1), [alice], "curve.stage == 2")
    w.step("fill the curve", buy(alice, hers, w.fill), [alice])
    w.step("refused: buy from a full curve", buy(thief, his, 10**9), [thief], "curve.stage == 0")
    full, last = w.state("Curve", curve), w.get(me(crank))[1]
    w.step("graduate", [pool_create, *graduate], [pool, crank])
    p, c = w.state("Pool", me(pool)), w.state("Curve", curve)
    plan = (full["sol"] - MIGRATION, (full["sol"] - MIGRATION) * (VT + full["coins"]) // (VS + full["sol"]))
    if (p["sol"], p["coins"]) != plan or w.balance(pool_vault) != p["coins"] or w.get(me(crank))[1] != last + REWARD:
        raise Failed("the pool does not match the mainnet program's settlement plan")
    again, create = w.new("Pool")
    w.must(w.send([w.transfer_from(w.payer, w.of(me(again)), 10**6)]))
    w.step("refused: graduate twice", [create, w.call("graduate", dict(curve=curve, pool=me(again), vault=vault,
           pool_vault=w.tokens(coin, w.of(me(again))), protocol=protocol, crank=me(crank)))], [again, crank], "curve.stage == 1")
    mine = w.state("Position", hers)["coins"]
    if w.balance(vault) != mine + c["coins"]:
        raise Failed("the vault does not cover every position")
    w.step("refused: redeem more than the position holds", redeem(alice, hers, mine + 1), [alice], ERR_ARITHMETIC)
    w.step("refused: redeem someone else's position", redeem(thief, hers, 1, w.tokens(coin, me(thief))), [thief],
           "position.owner == owner")
    w.step("redeem everything", redeem(alice, hers, mine), [alice])

    # --- the pool ---
    trade = lambda name, who, wallet, *v: w.call(name, {"pool": me(pool), "vault": pool_vault, **who, **wallet}, *v)
    out = w.tokens(coin, me(thief))
    w.step("buy from the pool", [w.transfer_from(thief, me(pool), 10**9), trade("pool_buy", {"buyer": me(thief)}, {"to": out}, 10**9, 1)], [thief])
    w.step("refused: buy from the pool without paying", [trade("pool_buy", {"buyer": me(thief)}, {"to": out}, 10**9, 1)], [thief],
           "pool.available >= pool.sol + paid")
    w.step("sell to the pool", [trade("pool_sell", {"seller": me(thief)}, {"from_wallet": out}, w.balance(out), 1)], [thief])
    q = w.state("Pool", me(pool))
    if not (q["sol"] * q["coins"] > p["sol"] * p["coins"] and q["coins"] == w.balance(pool_vault)):
        raise Failed("a round trip took value out of the pool")
    return w


def post_quantum(w, curve, creator, thief, pq, bad):
    me = lambda k: bytes(k.pubkey())
    new, other = seed("new fee wallet"), seed("other")

    def use(name, verdict, epoch, who=creator):
        return [w.call(name, dict(curve=curve, creator=me(who), verdict=verdict), epoch)]
    code, units, good = w.request(pq, curve, new, FEE_WALLET, 0)
    w.must((code, units))
    # ML-DSA signatures are randomized, so the exact cost changes a little each time. Round up to 50,000.
    w.rows.append({"step": "verify an ML-DSA-44 signature on chain", "result": 0, "compute_units": -(-units // 50_000) * 50_000,
                   **w.receipt()})
    refuse = lambda what, *a, **k: w.step("refused: " + what, *a, **k)
    for what, change in (("a signature moved to another wallet", {"sent": curve + other + struct.pack("<QQ", FEE_WALLET, 0)}),
                         ("a signature made for another cluster", {"genesis": seed("another cluster")})):
        if w.request(pq, curve, new, FEE_WALLET, 0, **change)[0] != 6204:
            raise Failed(f"the verifier accepted {what}")
        w.rows.append({"step": "refused: " + what, "result": 6204, "compute_units": None, **w.receipt()})
    code, _, forged = w.request(bad, curve, me(thief), FEE_WALLET, 0)
    w.must((code, 0))  # a valid signature, by the wrong key
    refuse("a thief with the Ed25519 key and their own post-quantum key", use("set_fee_wallet_pq", forged, 0), [creator],
           "verdict.agent_key == curve.agent_key")
    refuse("the post-quantum signature without the creator", use("set_fee_wallet_pq", good, 0, thief), [thief], "creator == curve.creator")
    refuse("a fee-wallet signature used to replace the key", use("rotate_agent_key_pq", good, 0), [creator], "verdict.kind == 2")
    if w.can_plant:  # only a local VM lets us write an account for another program
        planted = seed("planted verdict")
        w.put(planted, w.get(good)[0], seed("another program"), 10**9)
        refuse("a copy of the verdict made by another program", use("set_fee_wallet_pq", planted, 0), [creator], ERR_ACCOUNT)
    code, _, elsewhere = w.request(pq, other, new, FEE_WALLET, 0)
    w.must((code, 0))
    refuse("a signature for another curve", use("set_fee_wallet_pq", elsewhere, 0), [creator], "verdict.subject == curve.address")
    w.step("move the fee wallet with both signatures", use("set_fee_wallet_pq", good, 0), [creator])
    if w.state("Curve", curve)["fee_wallet"] != new:
        raise Failed("the fee wallet did not move")
    refuse("the same signature again", use("set_fee_wallet_pq", good, 0), [creator], "verdict.epoch == epoch && epoch == curve.epoch")
    nxt = pq_key("creator-2")
    code, _, swap = w.request(pq, curve, key_hash(nxt), KEY, 1)
    w.must((code, 0))
    w.step("replace the post-quantum key", use("rotate_agent_key_pq", swap, 1), [creator])
    code, _, stale = w.request(pq, curve, other, FEE_WALLET, 2)
    w.must((code, 0))
    refuse("the old post-quantum key after it was replaced", use("set_fee_wallet_pq", stale, 2), [creator],
           "verdict.agent_key == curve.agent_key")


def run(verifier=None, world=None, source=None):
    w = walk(verifier, world)
    return {"schema": "crust/launchpad-walk/v1", "runtime": w.runtime, "network": "local", "deployed": False,
            "source_sha256": hashlib.sha256(source.encode() if source else SOURCE.read_bytes()).hexdigest(),
            "elf_sha256": hashlib.sha256(w.build.elf).hexdigest(),
            "verifier_sha256": hashlib.sha256(verifier).hexdigest() if verifier else None,
            "signed_for_genesis": w.genesis if verifier else None,
            "passed": sum(not r["step"].startswith("refused") for r in w.rows),
            "refused": sum(r["step"].startswith("refused") for r in w.rows), "steps": w.rows}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--verifier")
    ap.add_argument("--out")
    args = ap.parse_args()
    text = json.dumps(run(Path(args.verifier).read_bytes() if args.verifier else None), indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
