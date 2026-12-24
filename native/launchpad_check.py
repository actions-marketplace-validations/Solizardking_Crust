# SPDX-License-Identifier: Apache-2.0
"""Offline source-model check. From the repository root: python3 -m native.launchpad_check."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import subprocess
import tempfile
from collections import Counter, namedtuple
from dataclasses import fields, replace
from pathlib import Path

from compiler import ast_nodes as A
from compiler import interp, program
from native import launchpad_replay as replay

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "native/Launchpad.lean"
RECEIPT = "examples/launchpad/results/replay.json"
BASE = "81843905c8e375709a5eb621da1b59fd3a9b5450"
PINS = {
    RECEIPT: "70ad70ea58256687698118e5188b8acf053afe50c16d374d22dc60903a6cc2e0",
    "examples/launchpad/launchpad.crust": "edd82f5b993eba0db76d963f372dd768ef54acb3ce06edd172ecab4414cff1ba",
    "compiler/interp.py": "ff1f4ff668c94bea5424915c5764d663181d06c5db5d744bed7fc0e51482792b",
    "compiler/program.py": "4036c3e786f79e398ba943b7422b53e59f5a7d3b23a2b28370c74c24a3f7162f",
    "native/launchpad_replay.py": "53a7ae979fcf626fd4ee0c5e8a26a63cf7ee2b87474908e2122595989bae1dfc",
}
U, SUPPLY, TARGET = replay.U64, replay.SUPPLY, replay.TARGET
NAMES = ("curve.sol curve.coins curve.target curve.creator_fees curve.protocol_fees curve.stage "
         "position.coins curve.lamports seller.lamports fee_wallet.lamports protocol.lamports "
         "vault.amount pool_vault.amount pool.lamports crank.lamports pool.sol pool.coins").split()
FN = ("muldiv", "buy_quote", "sell_quote", "pool_tokens", "can_graduate", "fee")
INS = ("buy", "sell", "claim_fees", "graduate", "buy")


def require(condition, text):
    if not condition:
        raise RuntimeError(text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lower(expr):
    """Only rewrite field reads to ordinary interpreter variables."""
    if isinstance(expr, program.Field):
        return A.Ident(name=f"{expr.account}.{expr.name}")
    if isinstance(expr, A.Node):
        return replace(expr, **{f.name: lower(getattr(expr, f.name)) for f in fields(expr)})
    if isinstance(expr, (list, tuple)):
        return type(expr)(map(lower, expr))
    return expr


class Source:
    """Walk parsed statement bodies. interp.py evaluates expressions, including calls."""

    def __init__(self, source):
        prog = program.parse_program(source)
        self.fn = prog.functions
        self.bodies = {i.name: i.body for i in prog.instructions if i.name in INS}
        self.floors = {k.lower(): prog.accounts[k].reserve for k in ("Curve", "Pool")}
        self.exprs = {}
        for body in self.bodies.values():
            self.prepare(body)

    def prepare(self, body):
        for stmt in body:
            if isinstance(stmt, program.IfStmt):
                expr = stmt.cond
                self.prepare(stmt.then)
                self.prepare(stmt.otherwise)
            elif isinstance(stmt, program.Send):
                expr = stmt.amount
            elif isinstance(stmt, (program.Require, A.Let, program.Assign)):
                expr = stmt.expr
            else:
                raise TypeError(type(stmt))
            self.exprs[id(stmt)] = lower(expr)

    def execute(self, body, env):
        for stmt in body:
            for account, floor in self.floors.items():
                env[account + ".available"] = max(0, env[account + ".lamports"] - floor)
            value = interp._expr(self.fn, self.exprs[id(stmt)], env)
            if isinstance(stmt, program.Require):
                if not value:
                    raise interp.CrustTrap(stmt.text)
            elif isinstance(stmt, A.Let):
                env[stmt.name] = value
            elif isinstance(stmt, program.Assign):
                env[stmt.target.account + "." + stmt.target.name] = value
            elif isinstance(stmt, program.IfStmt):
                self.execute(stmt.then if value else stmt.otherwise, env)
            elif isinstance(stmt, program.Send):
                # Program sends preserve rent. Token sends here are amount arithmetic only.
                suffix = ".amount" if stmt.source == "vault" else ".lamports"
                src, dst = stmt.source + suffix, stmt.target + suffix
                if env[src] < self.floors.get(stmt.source, 0) + value:
                    raise interp.CrustTrap("insufficient spendable balance")
                env[dst] = interp._checked(env[dst] + value)
                env[src] = interp._checked(env[src] - value)

    def evaluate(self, row):
        op, *args = row
        require(all(0 <= n <= U for n in row), f"non-word fixture {row}")
        try:
            if op == 0:
                expr = A.Call(name="muldiv", args=[A.IntLit(value=x) for x in args])
                return (interp._expr(self.fn, expr, {}),)
            if op < 6:
                names = [FN[op]] + (["creator_part"] if op == 5 else [])
                return tuple(int(interp._call_fn(self.fn, self.fn[n], args)) for n in names)
            x, y, amount, minimum, *state = args
            env = dict(zip(NAMES, state, strict=True))
            # Synthetic labels, distinct accounts. x,y independently match
            # the two account comparisons in source order.
            env.update({"curve.address": 11, "position.curve": 11 if x else 99,
                        "position.owner": 12 if y else 99, "buyer": 12, "seller": 12,
                        "curve.fee_wallet": 13, "fee_wallet": 13 if x else 99,
                        "curve.protocol": 14, "protocol": 14 if y else 99,
                        "curve.vault": 15, "vault.address": 15 if x else 99,
                        "pool.address": 16, "pool_vault.address": 17, "curve.mint": 18,
                        "paid": amount, "amount": amount, "minimum": minimum})
            if op == 10:
                env["curve.lamports"] = interp._checked(env["curve.lamports"] + amount)
            self.execute(self.bodies[INS[op - 6]], env)
            return tuple(env[name] for name in NAMES)
        except interp.CrustTrap:
            return None


# The wire format follows Launchpad.State. Named fields keep boundary cases readable.
State = namedtuple("State", "sol coins target cf pf stage held balance seller creator treasury "
                           "vault pool_vault pool_balance crank pool_sol pool_coins")


def instruction(op, state, amount=0, minimum=0, x=1, y=1):
    return (op, x, y, amount, minimum, *state)


def fixtures(src, parity):
    rent, pool = src.floors["curve"], src.floors["pool"]
    start = State(0, SUPPLY, TARGET, 0, 0, 0, 0, rent, 0, 0, 0, SUPPLY, 0, pool, 0, 0, 0)
    rows = []
    named = {}

    def case(name, row, success=True):
        require(name not in named, "duplicate case name")
        result = src.evaluate(row)
        require((result is not None) == success, f"unexpected source result for {name}: {result}")
        named[name] = len(rows)
        rows.append(row)
        if result is not None and row[0] >= 6:
            return State(*result)
        return result

    case("wide intermediate", (0, U, U, U))
    case("wide quotient overflow", (0, U, U, U - 1), False)
    case("zero divisor", (0, 1, 0, 0), False)
    case("short circuit", (4, 0, U))
    case("subtraction trap", (3, 0, U), False)
    case("can_graduate overflow", (4, U, 0), False)
    case("denominator overflow", (1, U - replay.VS, 0, 1), False)
    case("sell addition overflow", (2, 0, U - replay.VT, 1), False)
    for n in [0, 1, 2, 98, 99, 100, 101, 198, 199, 200, 201, 299, 300, 399, 400, U]:
        case(f"split {n}", (5, n))
    before = case("199", instruction(10, start, 199))
    after = case("200", instruction(10, start, 200))
    require((before.cf, before.pf, after.cf, after.pf) == (0, 1, 1, 1), "fee boundary")
    case("unfunded", instruction(6, start, 200), False)
    case("prepaid", instruction(6, start._replace(balance=rent + 200), 200))
    case("minimum exact", instruction(10, start, 200, after.held))
    case("minimum missed", instruction(10, start, 200, after.held + 1), False)
    case("position overflow", instruction(10, start._replace(held=U), 200), False)
    case("prepayment overflow", instruction(10, start._replace(balance=U), 1), False)
    case("debt overflow", instruction(6, start._replace(pf=U, balance=U), 200), False)
    case("sum overflow", instruction(8, after._replace(cf=U)), False)
    case("sell above position", instruction(7, after._replace(held=0), after.held), False)
    case("seller overflow", instruction(7, after._replace(seller=U), after.held), False)
    case("sell first", instruction(7, start, 1), False)
    case("sell all", instruction(7, after, after.held))
    base = case("fund sell", instruction(10, start, 1_000_000))
    for gross in (199, 200):
        # Smallest sale reaching this gross quote after a small funded buy.
        divisor = replay.VS + base.sol - gross
        amount = (gross * (replay.VT + base.coins) + divisor - 1) // divisor
        require(src.evaluate((2, base.sol, base.coins, amount)) == (gross,), "sell boundary")
        payout = gross - gross // 100
        sold = case(f"sell {gross}", instruction(7, base, amount, payout))
        require((sold.cf - base.cf, sold.pf - base.pf) == (gross // 200, 1), "sell split")
        case(f"sell {gross} too little", instruction(7, base, amount, payout + 1), False)
    case("second send fails", instruction(8, after._replace(treasury=U)), False)
    case("rent floor", instruction(8, after._replace(balance=rent + 1)), False)
    case("one-sided claim", instruction(8, before))
    case("other side", instruction(8, before._replace(pf=0, cf=1)))
    paid = case("claim", instruction(8, after))
    case("double claim", instruction(8, paid), False)
    case("unready crossing", instruction(10, start, 110_000_000_000), False)
    case("below threshold", instruction(10, start._replace(target=1), 200), False)
    full = case("full", instruction(10, start, 86_000_000_000))
    require(full.stage == 1, "missing full stage")
    case("closed buy", instruction(10, full, 200), False)
    case("closed sell", instruction(7, full, full.held), False)
    case("early graduation", instruction(9, after), False)
    case("pool floor", instruction(9, full._replace(pool_balance=pool - 1)), False)
    case("vault short", instruction(9, full._replace(vault=0)), False)
    for field in ("pool_vault", "pool_balance", "treasury", "crank"):
        case(field + " overflow", instruction(9, full._replace(**{field: U})), False)
    closed = case("graduate", instruction(9, full))
    case("graduate again", instruction(9, closed), False)
    last = case("claim after graduation", instruction(8, closed))
    early = case("claim while full", instruction(8, full))
    require(case("graduate after claim", instruction(9, early)) == last, "ordering mismatch")
    # Both instructions alone fit, but the treasury lacks one unit for the pair.
    cut = replay.MIGRATION - replay.REWARD
    tight = full._replace(treasury=U - cut - full.pf + 1)
    moved = case("move alone", instruction(9, tight))
    claimed = case("claim alone", instruction(8, tight))
    case("claim lacks one", instruction(8, moved), False)
    case("move lacks one", instruction(9, claimed), False)
    exact = tight._replace(treasury=tight.treasury - 1)
    moved = case("move first", instruction(9, exact))
    claimed = case("claim first", instruction(8, exact))
    end = case("claim last", instruction(8, moved))
    require(case("move last", instruction(9, claimed)) == end and end.treasury == U,
            "combined treasury limit")
    for op, state, amount in ((10, start, 200), (7, after, after.held), (8, after, 0), (9, full, 0)):
        for x, y in ((1, 0), (0, 1)):
            case(f"bad keys {op} {x} {y}", instruction(op, state, amount, x=x, y=y), False)

    # Reuse exactly the repo's draw sequence. The replay harness prepays buys.
    rng = random.Random(parity["seed"])
    first = len(rows)
    for _ in range(parity["cases"]):
        s = replay.draw_state(rng)
        op, amount, minimum = replay.draw_trade(rng, s)
        bal = rent + s["sol"] + s["creator_fees"] + s["protocol_fees"]
        st = start._replace(sol=s["sol"], coins=s["tokens"], held=s["held"], balance=bal,
                            cf=s["creator_fees"], pf=s["protocol_fees"])
        rows.append(instruction(10 if op == "buy" else 7, st, amount, minimum))
        rows.append(instruction(8, st))
    trades = range(first, len(rows), 2)

    # Word and near-boundary probes. Draws are deterministic, not a proof by sampling.
    edges = (0, 1, 99, 100, 199, 200, U, U - 1, U - replay.VS, U - replay.VT,
             replay.MIGRATION - 1, replay.MIGRATION, replay.MIGRATION + replay.LEAST,
             TARGET, SUPPLY, SUPPLY + 1)
    for _ in range(512):
        r, c, a = (rng.choice((*edges, rng.getrandbits(64))) for _ in range(3))
        rows.extend([(0, r, c, a), (1, r, c, a), (2, r, c, a), (3, r, c), (4, r, c), (5, a)])
        for op, base in ((6, start), (7, after), (8, after), (9, full)):
            state = base._replace(**{rng.choice(State._fields): r})
            rows.append(instruction(op, state, a))
    return rows, named, trades


def compare_receipt(rows, lean, trades, parity):
    """Only aggregate counts are available in the repository's VM receipt."""
    counts = Counter()
    filled = 0
    for idx in trades:
        result = lean[idx]
        op = INS[rows[idx][0] - 6]
        counts[op, "accepted" if result else "refused"] += 1
        if result:
            filled += State(*result).stage == 1
    for op in ("buy", "sell"):
        got = {key: counts[op, key] for key in ("accepted", "refused")}
        require(got == parity[op], f"{op} counts {got} differ from {parity[op]}")
        print("receipt", op, got)
    require(filled == parity["filled_the_curve"], f"unexpected fill count {filled}")
    print("receipt", len(trades), "trades,", filled, "fills (aggregate only)")


def mutation_checks(source, rows, named, lean):
    # Modify only a private string in memory, then parse/type-check it anew.
    # The first change preserves total fees while reallocating one unit.
    changes = [
        ("199", "amount / 200", "(amount + 1) / 200"),
        ("minimum exact", "out >= minimum", "out > minimum"),
        ("sell 200", "pays >= minimum", "pays > minimum"),
        ("unfunded", "curve.protocol_fees + paid;", "curve.protocol_fees;"),
        ("claim", "send creator_due from curve to fee_wallet;", "send creator_due from curve to protocol;"),
        ("double claim", "creator_due + protocol_due > 0", "creator_due + protocol_due >= 0"),
        ("unready crossing", "require can_graduate(curve.sol, curve.coins);", "require true;"),
        ("graduate", "send crank_reward() from curve to crank;", "send crank_reward() from curve to protocol;"),
    ]
    for name, old, new in changes:
        require(old in source, f"missing mutation site: {name}")
        idx = named[name]
        mutant = Source(source.replace(old, new, 1)).evaluate(rows[idx])
        normal = lean[idx]
        if name == "199":
            a, b = State(*normal), State(*mutant)
            require(a.cf + a.pf == b.cf + b.pf and a.cf + 1 == b.cf, "not a one-unit shift")
        require(normal != mutant, f"undetected mutation: {name}")
        print("caught:", name)


def audit(model, output):
    names = re.findall(r"^theorem ([\w.]+)", model, re.M)
    printed = re.findall(r"^#print axioms ([\w.]+)$", model, re.M)
    require(names and names == printed and len(set(names)) == len(names), "audit coverage")
    require(not re.search(r"\b(sorry|admit|native_decide|axiom)\b", model), "disallowed declaration")
    lines = output.splitlines()
    require(len(lines) == len(names), "unexpected Lean output:\n" + output)
    allowed = {"propext", "Quot.sound", "Classical.choice"}
    for name, line in zip(names, lines, strict=True):
        prefix = f"'Crust.Launchpad.{name}' "
        require(line.startswith(prefix), line)
        report = line[len(prefix):]
        if report == "does not depend on any axioms":
            continue
        match = re.fullmatch(r"depends on axioms: \[([^\]]+)\]", report)
        require(match and set(match[1].split(", ")) <= allowed, line)
    print(f"{len(names)} declarations checked")


def invoke(args, **kwargs):
    result = subprocess.run(["lean", *args], cwd=ROOT, text=True, encoding="utf-8",
                            capture_output=True, timeout=240, **kwargs)
    require(result.returncode == 0, result.stdout + result.stderr)
    require(not result.stderr.strip(), result.stderr)
    return result.stdout


def run_lean(rows):
    pin = (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip()
    version = invoke(["--version"]).strip()
    require(pin == "leanprover/lean4:v4.36.0" and "version 4.36.0," in version, version)
    print(version)
    payload = "".join(" ".join(map(str, row)) + "\n" for row in rows)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "native/Launchpad.olean"
        target.parent.mkdir()
        env = dict(os.environ, LEAN_PATH=tmp)
        report = invoke(["-o", str(target), "native/Launchpad.lean"], env=env)
        print(report, end="")
        audit(MODEL.read_text(encoding="utf-8"), report)
        output = invoke(["--run", "native/LaunchpadReplay.lean"], env=env, input=payload)
    print("fixture SHA-256", sha(payload.encode()))
    print("output SHA-256 ", sha(output.encode()))
    return [None if line == "trap" else tuple(map(int, line.split())) for line in output.splitlines()]


def main():
    print("Source baseline", BASE, "(LF-normalized UTF-8)")
    for rel, digest in PINS.items():
        actual = sha((ROOT / rel).read_text(encoding="utf-8").encode())
        require(actual == digest, f"source drift: {rel}: {actual}")
        print(actual, rel)
    source = replay.SOURCE.read_text(encoding="utf-8")
    src = Source(source)
    receipt = json.loads((ROOT / RECEIPT).read_text(encoding="utf-8"))
    require(receipt["source_sha256"] == sha(source.encode()), "receipt/source mismatch")
    parity = receipt["parity"]
    rows, named, trades = fixtures(src, parity)
    lean = run_lean(rows)
    require(len(lean) == len(rows), f"expected {len(rows)} rows, received {len(lean)}")
    stats = Counter()
    for i, (row, actual) in enumerate(zip(rows, lean, strict=True)):
        expected = src.evaluate(row)
        require(actual == expected, f"row {i} {row}: Lean {actual}, source {expected}")
        op = row[0]
        stats[op, actual is not None] += 1
    for op, label in enumerate((*FN, *INS[:-1], "fund+buy")):
        yes, no = stats[op, True], stats[op, False]
        require(yes and (no or op == 5), f"missing coverage {label}")
        print(f"{label:16} {yes:5} ok {no:5} rejected")
    print(len(rows), "comparisons,", len(named), "named cases, 0 mismatches")
    compare_receipt(rows, lean, trades, parity)
    mutation_checks(source, rows, named, lean)


if __name__ == "__main__":
    main()
