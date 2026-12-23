"""Token accounting: an SPL token escrow. Every token that leaves one account arrives in another.

    crust python sdk/python/examples/token_accounting.py
"""
from pathlib import Path

from crust_sdk import LocalVm, prove

SOURCE = Path(__file__).resolve().parents[3] / "examples/programs/token_escrow.crust"
USDC = 10**6        # USDC has six decimals. The test token here only looks like it.


def run(say=print):
    escrow = prove(SOURCE)
    say(f"{escrow.name}: {len(escrow.receipt['rules'])} rules proved, {len(escrow.elf)} bytes")
    vm = LocalVm(escrow)
    app, buyer, seller, thief = vm.app, vm.wallet("buyer"), vm.wallet("seller"), vm.wallet("thief")
    deal = vm.address("deal")
    # The vault belongs to an address that only the program can sign for.
    books = {"buyer": vm.tokens("buyer tokens", buyer, 1000 * USDC), "vault": vm.tokens("vault", app.authority(deal)),
             "seller": vm.tokens("seller tokens", seller), "thief": vm.tokens("thief tokens", thief)}

    def balances(when):
        held = {who: vm.token_amount(key) for who, key in books.items()}
        assert sum(held.values()) == 1000 * USDC, "tokens appeared or disappeared"
        say(f"{when}: " + ", ".join(f"{who} {amount // USDC}" for who, amount in held.items()))
        return held

    balances("start")
    paid = vm.send(app.create("Deal", deal, payer=buyer),
                   app.instruction("open", {"deal": deal, "buyer": buyer, "pays": books["buyer"], "vault": books["vault"]},
                                   {"seller": seller, "amount": 250 * USDC}))
    assert paid.ok, paid.error
    balances("open")

    accounts = {"deal": deal, "buyer": buyer, "seller": seller, "vault": books["vault"]}
    diverted = vm.send(app.instruction("release", {**accounts, "to": books["thief"]}))
    assert not diverted.ok
    say(f"sending it to a thief's account: refused, {diverted.error}")

    done = vm.send(app.instruction("release", {**accounts, "to": books["seller"]}))
    assert done.ok, done.error
    assert balances("release")["seller"] == 250 * USDC
    return vm


if __name__ == "__main__":
    run()
