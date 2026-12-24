"""Independent check of examples/launchpad at 06263af. Local LiteSVM, fixed test keys, no network.

    python -I -X utf8 launchpad_check.py CRUST_CHECKOUT SOLDERS_DIR

CRUST_CHECKOUT is the folder that holds compiler/ and native/. SOLDERS_DIR is where solders 0.29.0 is installed
(pip install --target SOLDERS_DIR solders==0.29.0).

The Model class was written from launchpad.crust alone and shares no code with native/launchpad_replay.py.
Only the VM wrapper (Vm, World, mint) is reused from the repository.
"""
import hashlib, json, pathlib, platform, random, struct, sys, types

ROOT = pathlib.Path(sys.argv[1]).resolve()
sys.path[:0] = [str(ROOT), sys.argv[2]]
# launchpad_walk imports one constant from crustcli.solana_ops, which also holds network code. Stub it.
stub = types.ModuleType("crustcli.solana_ops"); stub.EDGENET_GENESIS = "1" * 32
sys.modules.update({"crustcli": types.ModuleType("crustcli"), "crustcli.solana_ops": stub})
import native.launchpad_replay as R, native.launchpad_walk as W
from compiler.program_sbpf import compile_program

SOL, U64 = 10**9, 2**64 - 1


class Model:
    """launchpad.crust in plain integers. A method returns False and changes nothing when it refuses."""
    V_SOL, V_TOK, SUPPLY, MIGRATE, LEAST = 30 * SOL, 73_000_000 * 10**6, 10**9 * 10**6, 6 * SOL, SOL // 10

    def __init__(self, target):
        self.target, self.sol, self.coins, self.cf, self.pf, self.stage, self.held, self.cash = target, 0, self.SUPPLY, 0, 0, 0, 0, 0

    def ready(self, sol, coins):
        if sol < self.MIGRATE + self.LEAST:
            return False
        pool = (sol - self.MIGRATE) * (self.V_TOK + coins) // (self.V_SOL + sol)
        return 0 < pool <= coins

    def buy(self, paid, minimum, deposit):
        fee = paid // 100
        net = paid - fee
        out = net * (self.V_TOK + self.coins) // (self.V_SOL + self.sol + net)
        sol, coins = self.sol + net, self.coins - out
        full = sol >= self.target
        if self.stage or out == 0 or out < minimum or out >= self.coins or self.cash + deposit < self.sol + self.cf + self.pf + paid \
                or (full and not self.ready(sol, coins)):
            return False
        half = paid // 200
        self.sol, self.coins, self.held, self.cf, self.pf = sol, coins, self.held + out, self.cf + half, self.pf + fee - half
        self.cash += deposit
        self.stage = int(full)
        return True

    def sell(self, amount, minimum):
        gross = (self.V_SOL + self.sol) * amount // (self.V_TOK + self.coins + amount)
        pays = gross - gross // 100
        if self.stage or gross > self.sol or amount > self.SUPPLY - self.coins or pays == 0 or pays < minimum or amount > self.held:
            return False
        half = gross // 200
        self.sol, self.coins, self.held, self.cf, self.pf = self.sol - gross, self.coins + amount, self.held - amount, self.cf + half, self.pf + gross // 100 - half
        self.cash -= pays
        return True

    def claim(self):
        if self.cf + self.pf == 0:
            return False
        self.cash -= self.cf + self.pf
        self.cf = self.pf = 0
        return True

    def view(self):
        return dict(sol=self.sol, coins=self.coins, creator_fees=self.cf, protocol_fees=self.pf, stage=self.stage, held=self.held, cash=self.cash)


class Live(W.World):
    """One launched curve in LiteSVM, driven by real transactions from launch onwards."""

    def __init__(self, target, source=None):
        old = W.SOURCE
        if source:
            W.SOURCE = types.SimpleNamespace(read_text=lambda encoding=None: source)
        try:
            super().__init__()
        finally:
            W.SOURCE = old
        self.creator, self.alice = self.wallet("creator", 10**5), self.wallet("alice", 10**6)
        self.proto = bytes(self.wallet("protocol", 1).pubkey())
        coin, held = W.mint(self, self.creator)
        pair, create = self.new("Curve"); self.curve = bytes(pair.pubkey())
        self.must(self.send([self.transfer_from(self.payer, self.of(self.curve), 10**6)]))
        vault = self.tokens(coin, self.of(self.curve))
        self.launched = self.send([create, self.call("launch", dict(curve=self.curve, creator=bytes(self.creator.pubkey()), coin=coin,
                                   from_wallet=held, vault=vault), self.proto, target)], [pair, self.creator])[0]
        if self.launched:
            return
        self.base = self.get(self.curve)[1]
        p, create = self.new("Position"); self.pos = bytes(p.pubkey())
        self.must(self.send([create, self.call("open_position", dict(position=self.pos, curve=self.curve), bytes(self.alice.pubkey()))], [p]))

    def buy(self, paid, minimum, deposit):
        go = self.call("buy", dict(curve=self.curve, position=self.pos, buyer=bytes(self.alice.pubkey())), paid, minimum)
        return self.send(([self.transfer_from(self.alice, self.curve, deposit)] if deposit else []) + [go], [self.alice])[0]

    def sell(self, amount, minimum):
        return self.send([self.call("sell", dict(curve=self.curve, position=self.pos, seller=bytes(self.alice.pubkey())), amount, minimum)], [self.alice])[0]

    def claim(self):
        return self.send([self.call("claim_fees", dict(curve=self.curve, fee_wallet=bytes(self.creator.pubkey()), protocol=self.proto))])[0]

    def view(self):
        c = self.state("Curve", self.curve)
        return dict(sol=c["sol"], coins=c["coins"], creator_fees=c["creator_fees"], protocol_fees=c["protocol_fees"], stage=c["stage"],
                    held=self.state("Position", self.pos)["coins"], cash=self.get(self.curve)[1] - self.base)


def sequences(count, steps, seed, source=None):
    """Random buy, sell and claim histories. State carries over from step to step."""
    rng, tally, compared = random.Random(seed), {}, 0
    for n in range(count):
        target = rng.choice((61 * SOL // 10, 20 * SOL, 85 * SOL, 95 * SOL))
        live, model = Live(target, source), Model(target)
        if live.launched:
            raise SystemExit("launch refused")
        for _ in range(steps):
            op = rng.choice(("buy", "buy", "sell", "claim"))
            if op == "buy":
                paid = rng.choice((rng.randrange(300), int(10 ** rng.uniform(2, 9.5)), int(10 ** rng.uniform(7, 9.5)), int(10 ** rng.uniform(7, 9.5)), int(10 ** rng.uniform(8, 11)),
                                   max(1, (target - model.sol) * 100 // 99 + rng.randrange(-3, 4)) if rng.random() < 0.1 else rng.randrange(1, 10**9)))
                net = paid - paid // 100
                quote = net * (Model.V_TOK + model.coins) // (Model.V_SOL + model.sol + net)
                args = (paid, rng.choice((0, quote, quote + 1)), rng.choice((paid, paid, paid, max(0, paid - 1))))
            elif op == "sell":
                amount = rng.choice((0, 1, model.held, model.held + 1, rng.randrange(model.held + 1)))
                gross = (Model.V_SOL + model.sol) * amount // (Model.V_TOK + model.coins + amount)
                args = (amount, rng.choice((0, gross - gross // 100, gross - gross // 100 + 1)))
            else:
                args = ()
            want, code = getattr(model, op)(*args), getattr(live, op)(*args)
            key = (op, "accepted" if want else "refused"); tally[key] = tally.get(key, 0) + 1; compared += 1
            if want != (code == 0) or live.view() != model.view():
                return dict(difference=dict(sequence=n, op=op, args=args, model=want, code=str(code), model_state=model.view(), program_state=live.view()), compared=compared)
        tally["filled"] = tally.get("filled", 0) + model.stage
    return dict(difference=None, sequences=count, compared=compared, **{" ".join(k) if isinstance(k, tuple) else k: v for k, v in sorted(tally.items(), key=str)})


def highest_target():
    lo, hi = 85 * SOL, 100 * SOL
    after = lambda s: Model.SUPPLY - s * (Model.V_TOK + Model.SUPPLY) // (Model.V_SOL + s)
    m = Model(0)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if m.ready(mid, after(mid)) else (lo, mid)
    return lo


def try_target(target, source=None):
    """Buy up to one lamport below the target, then try to cross it."""
    w = Live(target, source)
    if w.launched:
        return dict(target_sol=target / SOL, launch="refused")
    for _ in range(40):
        gap = target - w.view()["sol"]
        if gap <= 1 or w.view()["stage"]:
            break
        pay = (gap - 1) * 100 // 99
        while pay - pay // 100 >= gap:
            pay -= 1
        if w.buy(pay, 0, pay):
            break
    before = w.view()["sol"]
    crossing = {str(p): "refused" if w.buy(p, 0, p) else "accepted" for p in (1, 2, 10**6, SOL // 2, SOL, 10 * SOL, 300 * SOL) if not w.view()["stage"]}
    s = w.view()
    return dict(target_sol=target / SOL, launch="accepted", sol_before_crossing=before, crossing_buys=crossing, stage=s["stage"],
                sell_still_works=None if s["stage"] else w.sell(10**9, 0) == 0)


def must_differ(name, change, text):
    old, new = change
    assert text.count(old) == 1, name
    got = sequences(12, 40, 7, text.replace(old, new))
    return dict(control=name, caught=got["difference"] is not None, after=got["compared"])


# --- controls that must be refused by the program, and mutants that must be noticed ---
def receipts():
    """Every SHA-256 this script can recompute, against the checked-in receipts. Then the same with one digit changed."""
    folder = ROOT / "examples/launchpad"
    load = lambda n: json.loads((folder / f"results/{n}.json").read_text(encoding="utf-8"))
    source, elf = hashlib.sha256(R.SOURCE.read_bytes()).hexdigest(), hashlib.sha256(compile_program(R.SOURCE.read_text(encoding="utf-8")).elf).hexdigest()
    main = hashlib.sha256(R.mainnet_elf()).hexdigest()
    found = {("proof", "source_sha256"): source, ("proof", "elf_sha256"): elf, ("replay", "source_sha256"): source,
             ("replay", "programs", "crust", "elf_sha256"): elf, ("replay", "programs", "mainnet", "elf_sha256"): main,
             ("walk", "source_sha256"): source, ("walk", "elf_sha256"): elf, ("edgenet", "elf_sha256"): elf}
    def at(path):
        v = load(path[0])
        for k in path[1:]:
            v = v[k]
        return v
    flip = lambda h: h[:20] + ("0" if h[20] != "0" else "1") + h[21:]
    return dict(match=all(at(p) == h for p, h in found.items()), checked=len(found), one_digit_changed_is_noticed=all(flip(at(p)) != h for p, h in found.items()))


def slippage(source=None):
    """The same first buy three times: one lamport short, one token unit too greedy, exact."""
    w, paid = Live(85 * SOL, source), SOL
    net = paid - paid // 100
    quote = net * (Model.V_TOK + Model.SUPPLY) // (Model.V_SOL + net)
    return dict(one_lamport_short=w.buy(paid, quote, paid - 1), minimum_one_unit_too_high=w.buy(paid, quote + 1, paid), exact=w.buy(paid, quote, paid))


def over_claim(source=None):
    w = Live(85 * SOL, source)
    assert w.buy(10 * SOL, 0, 10 * SOL) == 0
    me, thief = bytes(w.creator.pubkey()), bytes(w.wallet("thief", 1).pubkey())
    go = lambda a, b: w.send([w.call("claim_fees", dict(curve=w.curve, fee_wallet=a, protocol=b))])[0]
    out = dict(creator_part_to_thief=go(thief, w.proto), protocol_part_to_thief=go(me, thief))
    due, had = w.view(), (w.get(me)[1], w.get(w.proto)[1])
    out["correct_claim"] = go(me, w.proto)
    out["paid_exactly"] = (w.get(me)[1] - had[0], w.get(w.proto)[1] - had[1]) == (due["creator_fees"], due["protocol_fees"])
    w.vm.expire_blockhash()
    return dict(out, second_claim=go(me, w.proto))


def verdicts():
    """The launchpad's side of the post-quantum path, with verdict accounts planted in the local VM. The verifier program is not run."""
    w = Live(85 * SOL)
    creator, thief, key = w.creator, w.wallet("thief", 1), R.seed("agent key")
    w.must(w.send([w.call("lock_fee_wallet", dict(curve=w.curve, creator=bytes(creator.pubkey())), key)], [creator]))
    kind, new = w.types["Verdict"], R.seed("new fee wallet")
    good = dict(agent_key=key, subject=w.curve, value=new, kind=1, epoch=0)
    n = 0
    def use(fields={}, tag=None, owner=None, size=None, who=creator, epoch=0, call="set_fee_wallet_pq"):
        nonlocal n
        n += 1
        f = {**good, **fields}
        raw = struct.pack("<Q", tag or kind.tag) + f["agent_key"] + f["subject"] + f["value"] + struct.pack("<QQ", f["kind"], f["epoch"])
        assert len(raw) == kind.size
        at = R.seed(f"verdict {n}"); w.put(at, raw[:size], owner or w.verifier_id, 10**9)
        return w.send([w.call(call, dict(curve=w.curve, creator=bytes(who.pubkey()), verdict=at), epoch)], [who])[0]
    flip = lambda b: bytes([b[0] ^ 1]) + b[1:]
    rows = {"wrong owner program": use(owner=R.seed("x")), "tag changed": use(tag=kind.tag ^ 1), "one byte short": use(size=kind.size - 1),
            "agent key, one bit": use(dict(agent_key=flip(key))), "curve, one bit": use(dict(subject=flip(w.curve))),
            "kind 2 instead of 1": use(dict(kind=2)), "epoch 1 instead of 0": use(dict(epoch=1)), "epoch 1 in both places": use(dict(epoch=1), epoch=1),
            "signed by someone else": use(who=thief), "fee verdict used to replace the key": use(call="rotate_agent_key_pq")}
    kept = w.state("Curve", w.curve)["fee_wallet"] != new
    rows["untampered"] = use(); moved = w.state("Curve", w.curve)["fee_wallet"] == new
    rows["same request again"] = use()
    # The value field is not checked by the launchpad: only the verifier's signature check protects it.
    return dict(codes=rows, unchanged_until_accepted=kept, untampered_moves_the_wallet=moved)


def walk():
    got, want = W.run(), json.loads((ROOT / "examples/launchpad/results/walk.json").read_text(encoding="utf-8"))["steps"]
    return dict(passed=got["passed"], refused=got["refused"], every_step_equals_the_receipt=all(s in want for s in got["steps"]), steps_in_receipt=len(want))


if __name__ == "__main__":
    text = R.SOURCE.read_text(encoding="utf-8")
    import solders
    out = dict(platform=platform.platform(), python=platform.python_version(), solders=solders.__version__,
               source_sha256=hashlib.sha256(R.SOURCE.read_bytes()).hexdigest(), elf_sha256=hashlib.sha256(compile_program(text).elf).hexdigest())
    out["model_vs_program"] = sequences(400, 80, 254)
    out["controls"] = [must_differ("creator part 1/200 -> 1/199", ("{ amount / 200 }", "{ amount / 199 }"), text),
                       must_differ("fee 1/100 -> 1/101", ("{ amount / 100 }", "{ amount / 101 }"), text),
                       must_differ("sell quote rounds up by one", ("muldiv(virtual_sol() + sol, amount, virtual_tokens() + coins + amount)", "muldiv(virtual_sol() + sol, amount, virtual_tokens() + coins + amount) + 1"), text),
                       must_differ("sell drops the held-amount subtraction", ("    position.coins = position.coins - amount;\n    curve.sol = curve.sol - gross;", "    curve.sol = curve.sol - gross;"), text),
                       must_differ("creator is paid one lamport too much", ("    send creator_due from curve", "    send creator_due + 1 from curve"), text)]
    slip, short = "require out > 0 && out >= minimum && out < curve.coins;", "curve.creator_fees + curve.protocol_fees + paid;\n    curve.sol"
    assert text.count(slip) == 2 and text.count(short) >= 1
    out["receipts"] = receipts()
    out["slippage"] = slippage()
    out["slippage_mutant_allows_one_unit"] = slippage(text.replace(slip, slip.replace("out >= minimum", "out + 1 >= minimum"), 1))
    out["payment_mutant_allows_one_lamport"] = slippage(text.replace(short, short.replace("+ paid;", "+ paid - 1;"), 1))
    out["fee_over_claim"] = over_claim()
    out["tampered_verdicts"] = verdicts()
    out["walk_without_verifier"] = walk()
    out["highest_target_that_can_graduate"] = highest_target()
    out["targets"] = [try_target(t) for t in (85 * SOL, 95 * SOL, 95_990_000_000, 96 * SOL, 100 * SOL, 400 * SOL)]
    old = "    require target >= migration_fee() + least_liquidity();\n"
    assert text.count(old) == 1
    fixed = text.replace(old, old + "    require target <= most_target();\n").replace("fn least_liquidity()", "fn most_target() -> u64 { 95000000000 }\nfn least_liquidity()")
    out["with_upper_bound"] = [try_target(t, fixed) for t in (85 * SOL, 95 * SOL, 95 * SOL + 1, 96 * SOL)]
    out["with_upper_bound_model"] = sequences(40, 60, 255, fixed)["difference"]
    print(json.dumps(out, indent=1))
