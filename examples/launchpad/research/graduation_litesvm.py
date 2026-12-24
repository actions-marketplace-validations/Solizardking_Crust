# SPDX-License-Identifier: Apache-2.0
"""Replay the launchpad -> synthetic CPMM handoff locally. See GRADUATION-LITESVM.md."""
from __future__ import annotations

import argparse
import json
from math import isqrt
from pathlib import Path
import struct

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr
from examples.launchpad.research import graduation_model as model
from native import raydium_quote as quote
from native.launchpad_replay import MIGRATION, REWARD, SUPPLY, VS, VT, Failed
from native.launchpad_walk import TOKEN, World, mint
from native.wide_expr_bench import VM

RECEIPT = Path(__file__).with_name("graduation_litesvm_receipt.json")
# An odd trading fee distinguishes the two liabilities. The next lamport fills the curve.
BUY = 90_000_000_100
TARGET = 89_100_000_100


def check(label, actual, expected):
    if actual != expected:
        raise Failed(f"{label}: got {actual}, expected {expected}")


def address(pair):
    return bytes(pair.pubkey())


def readback(world, accounts):
    return [world.get(account) for account in accounts]


def graduate(world, curve, coin, vault, protocol, crank, existing, refusal=None):
    # Use a fresh pool even on retry, so an already allocated account cannot mask the stage check.
    pool, create = world.new("Pool")
    key = address(pool)
    world.must(world.send([world.transfer_from(world.payer, world.of(key), 10**6)]))
    destination = world.tokens(coin, world.of(key))
    accounts = dict(curve=curve, pool=key, vault=vault, pool_vault=destination,
                    protocol=protocol, crank=address(crank))
    watched = [*accounts.values(), *existing]
    before = readback(world, watched)
    world.step(refusal or "graduate", [create, world.call("graduate", accounts)],
               [pool, crank], "curve.stage == 1" if refusal else 0)
    if refusal:
        check(refusal + " rollback", readback(world, watched), before)
    return key, destination


def check_split(actual, expected):
    # Run the total first: a beneficiary shift must fail even when this passes.
    check("total", sum(actual.values()), sum(expected.values()))
    for name, value in expected.items():
        check(name, actual[name], value)


def reject_shift(actual, expected, source, destination):
    altered = dict(actual)
    altered[source] -= 1
    altered[destination] += 1
    return expect_mismatch(altered, expected, source)


def expect_mismatch(altered, expected, source):
    try:
        check_split(altered, expected)
    except Failed as exc:
        if not str(exc).startswith(source + ":"):
            raise
        return str(exc)
    raise Failed(f"undetected shift from {source}")


def handoff():
    w = World()
    creator, buyer, crank = (w.wallet(name, 100) for name in ("creator", "buyer", "crank"))
    protocol = address(w.wallet("protocol", 1))
    coin, held = mint(w, creator)
    curve_pair, create = w.new("Curve")
    curve = address(curve_pair)
    w.must(w.send([w.transfer_from(w.payer, w.of(curve), 10**6)]))
    vault = w.tokens(coin, w.of(curve))
    launch = w.call("launch", dict(curve=curve, creator=address(creator), coin=coin,
                                   from_wallet=held, vault=vault), protocol, TARGET)
    w.step("launch", [create, launch], [curve_pair, creator])
    position, create = w.new("Position")
    opening = w.call("open_position", dict(position=address(position), curve=curve), address(buyer))
    w.step("open", [create, opening], [position])

    def buy(amount):
        trade = w.call("buy", dict(curve=curve, position=address(position), buyer=address(buyer)), amount, 0)
        w.step(f"buy {amount}", [w.transfer_from(buyer, curve, amount), trade], [buyer])

    buy(BUY)
    early = w.state("Curve", curve)
    check("one short", (early["sol"], early["stage"]), (TARGET - 1, 0))
    graduate(w, curve, coin, vault, protocol, crank, [], "one lamport short")
    buy(1)
    full = w.state("Curve", curve)
    check("filled", (full["sol"], full["target"], full["stage"]), (TARGET, TARGET, 1))
    check("fee liabilities", (full["creator_fees"], full["protocol_fees"]), (450_000_000, 450_000_001))
    sold = w.state("Position", address(position))["coins"]
    check("inventory", w.balance(vault), SUPPLY)
    check("reserved for redemption", sold + full["coins"], SUPPLY)
    fees = full["creator_fees"] + full["protocol_fees"]
    opening_cash = w.get(curve)[1] - w.types["Curve"].reserve
    check("opening cash", opening_cash, TARGET + fees)
    # Only the floor-rounded seed is eligible inventory in the research model.
    # The remaining unsold inventory and redeemable positions stay in the original vault.
    seed, remainder = divmod((TARGET - MIGRATION) * (VT + full["coins"]), VS + TARGET)
    planned = model.complete(model.open_graduation(seed, opening_cash, fees, model.Terms(MIGRATION)))
    protocol_before, crank_before = w.get(protocol)[1], w.get(address(crank))[1]
    pool, destination = graduate(w, curve, coin, vault, protocol, crank, [])
    p, after = w.state("Pool", pool), w.state("Curve", curve)
    check("pool identity", (p["curve"], p["mint"], p["vault"]), (curve, coin, destination))
    check("curve link", (after["stage"], after["pool"], after["sol"]), (2, pool, 0))
    check("retained fees", (after["creator_fees"], after["protocol_fees"]),
          (full["creator_fees"], full["protocol_fees"]))
    tokens = dict(pool_tokens=w.balance(destination), retained_tokens=w.balance(vault))
    cash = dict(pool_sol=w.get(pool)[1] - w.types["Pool"].reserve,
                retained_sol=w.get(curve)[1] - w.types["Curve"].reserve,
                migration_protocol=w.get(protocol)[1] - protocol_before,
                crank=w.get(address(crank))[1] - crank_before)
    token_plan = dict(pool_tokens=planned.pool_inventory, retained_tokens=SUPPLY - seed)
    cash_plan = dict(pool_sol=planned.pool_cash, retained_sol=planned.residual_cash,
                     migration_protocol=planned.cost - REWARD, crank=REWARD)
    check_split(tokens, token_plan)
    check_split(cash, cash_plan)
    check("pool counters", (p["coins"], p["sol"]), (tokens["pool_tokens"], cash["pool_sol"]))
    check("remaining backing", after["coins"] + sold, tokens["retained_tokens"])
    graduate(w, curve, coin, vault, protocol, crank, [pool, destination], "already graduated")
    controls = [reject_shift(tokens, token_plan, "pool_tokens", "retained_tokens"),
                reject_shift(cash, cash_plan, "pool_sol", "retained_sol"),
                reject_shift(cash, cash_plan, "migration_protocol", "crank")]
    return w, pool, dict(target=TARGET, **cash, **tokens, sold=sold, unsold=after["coins"],
                         creator_due=after["creator_fees"], protocol_due=after["protocol_fees"],
                         token_floor_remainder=remainder, token_floor_divisor=VS + TARGET,
                         rejected_readbacks=controls)


def lp_policy(world, pool, amount, policy):
    # Separate synthetic LP mint per branch, fixed supply, no withdrawal instruction.
    owner = world.trader
    lp, source = mint(world, owner, amount=amount)
    lock = world.tokens(lp, world.of(pool))
    other = world.tokens(lp, address(owner))
    initial_supply = struct.unpack_from("<Q", world.get(lp)[0], 36)[0]
    check("LP opening", (initial_supply, world.balance(source)), (amount, amount))
    if policy == "burn":
        ix = world.ix(TOKEN, struct.pack("<BQ", 8, amount), (source, False, True),
                      (lp, False, True), (owner.pubkey(), True, False))
    elif policy in ("lock", "wrong destination"):
        destination = lock if policy == "lock" else other
        ix = world.ix(TOKEN, struct.pack("<BQ", 3, amount), (source, False, True),
                      (destination, False, True), (owner.pubkey(), True, False))
    else:
        raise ValueError(policy)
    world.step("LP " + policy, [ix], [owner])
    supply = struct.unpack_from("<Q", world.get(lp)[0], 36)[0]
    expected = 0 if policy == "burn" else amount
    check("LP supply", supply, expected)
    check("LP destination authority", world.get(lock)[0][32:64], world.of(pool))
    balances = dict(locked=world.balance(lock), holder=world.balance(source), other=world.balance(other))
    plan = dict(locked=expected, holder=0, other=0)
    result = dict(minted=initial_supply, outstanding=supply, **balances)
    if policy == "wrong destination":
        check("misdirected LP", balances["other"], amount)
        result["rejected_readback"] = expect_mismatch(balances, plan, "locked")
    else:
        check_split(balances, plan)
    return result


def quotes(sol, tokens):
    source = quote.QUOTE.read_text(encoding="utf-8")
    module = interp.load_module(source)
    vm = VM()
    pid = vm.deploy(compile_wide_expr(source))
    results = []
    for direction, x, y in (("SOL to token", sol, tokens), ("token to SOL", tokens, sol)):
        for on_input in (0, 1):
            gross = 10_000_001
            case = [x, y, gross, 2500, 500, 0, 0, on_input, 0]
            # Independent floor form: remove an upward-rounded fee by keeping the complement.
            net = gross * (1_000_000 - 2500 - 500 * on_input) // 1_000_000
            swap = net * y // (x + net)
            amount = swap if on_input else swap * 999_500 // 1_000_000
            for minimum, expected in ((0, amount), (amount, amount), (amount + 1, None)):
                case[-1] = minimum
                check("quote interpreter", quote.interpret(module, case), expected)
                check("quote LiteSVM", vm.run(pid, quote.kernel_words(case))[0], expected)
            results.append(dict(direction=direction, creator_on_input=on_input, gross=gross,
                                amount_out=amount, refused_minimum=amount + 1))
    return results


def run():
    w, pool, state = handoff()
    sol, tokens = state["pool_sol"], state["pool_tokens"]
    amount = isqrt(sol * tokens)
    branches = {policy: lp_policy(w, pool, amount, policy)
                for policy in ("burn", "lock", "wrong destination")}
    return dict(schema="crust/graduation-litesvm/v1", runtime=w.runtime,
                scope="Local synthetic Crust pool, SPL LP fixtures and CPMM quotes. No Raydium CPI.",
                handoff=state, lp=branches, quotes=quotes(sol, tokens), steps=w.rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed receipt")
    args = parser.parse_args()
    output = json.dumps(run(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if RECEIPT.read_text(encoding="utf-8") != output:
            raise SystemExit("graduation LiteSVM receipt differs")
        print("graduation LiteSVM receipt matches")
    else:
        print(output, end="")
