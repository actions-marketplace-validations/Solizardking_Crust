"""Payments: a SOL escrow. Prove it, pay in, try to rob it, release it.

    crust python sdk/python/examples/payments.py
"""
from pathlib import Path

from crust_sdk import LocalVm, prove

SOURCE = Path(__file__).resolve().parents[3] / "examples/programs/escrow.crust"
SOL = 10**9


def run(say=print):
    escrow = prove(SOURCE)
    say(f"{escrow.name}: {len(escrow.receipt['rules'])} rules proved, {len(escrow.elf)} bytes")
    vm = LocalVm(escrow)
    app, buyer, seller, thief = vm.app, vm.wallet("buyer"), vm.wallet("seller"), vm.wallet("thief")
    friend = vm.wallet("thief's friend")
    deal = vm.address("deal")

    paid = vm.send(app.create("Deal", deal, payer=buyer),
                   app.instruction("open", {"deal": deal, "buyer": buyer}, {"seller": seller, "amount": 2 * SOL}))
    assert paid.ok, paid.error
    say(f"open: the deal holds {vm.read('Deal', deal)['amount'] / SOL} SOL")

    robbed = vm.send(app.instruction("release", {"deal": deal, "buyer": thief, "seller": friend}))
    assert not robbed.ok
    say(f"a thief tries to release it: refused, {robbed.error}")

    before = vm.lamports(seller)
    done = vm.send(app.instruction("release", {"deal": deal, "buyer": buyer, "seller": seller}))
    assert done.ok and vm.lamports(seller) - before == 2 * SOL, done.error
    say(f"release: the seller has 2.0 SOL more, for {done.units} compute units")
    return vm


if __name__ == "__main__":
    run()
