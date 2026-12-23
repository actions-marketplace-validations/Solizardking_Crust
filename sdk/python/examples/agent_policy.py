"""Agent policy: a spending limit an AI agent cannot talk its way past.

The owner sets a limit and the agent records each spend. This program keeps the record. It does not
move money, so your app must refuse to pay when the record is refused.

    crust python sdk/python/examples/agent_policy.py
"""
from pathlib import Path

from crust_sdk import LocalVm, NotProved, prove

SOURCE = Path(__file__).resolve().parents[3] / "examples/programs/agent_budget.crust"
CHECK = "    require amount <= budget.limit - budget.spent;\n"


def run(say=print):
    source = SOURCE.read_text(encoding="utf-8")
    try:
        prove(source.replace(CHECK, ""))
        raise AssertionError("a budget without its limit check must not be proved")
    except NotProved as broken:
        rule = next(r for r in broken.receipt["rules"] if r["status"] == "broken")
        say(f"without the limit check: BROKEN, {rule['rule']}")

    policy = prove(source)
    say(f"{policy.name}: {len(policy.receipt['rules'])} rules proved, {len(policy.elf)} bytes")
    vm = LocalVm(policy)
    app, owner, agent = vm.app, vm.wallet("owner"), vm.wallet("agent")
    budget = vm.address("budget")
    assert vm.send(app.create("Budget", budget, payer=owner),
                   app.instruction("open", {"budget": budget, "owner": owner}, {"agent": agent, "limit": 100})).ok

    def spend(amount):
        return vm.send(app.instruction("spend", {"budget": budget, "agent": agent}, {"amount": amount}))

    assert spend(60).ok
    refused = spend(50)
    assert not refused.ok
    say(f"spend 60: allowed. spend 50 more: refused, {refused.error}")

    raised = vm.send(app.instruction("set_limit", {"budget": budget, "owner": agent}, {"limit": 1_000_000}))
    assert not raised.ok
    say(f"the agent raises its own limit: refused, {raised.error}")
    assert spend(40).ok
    say(f"spend 40: allowed. Spent {vm.read('Budget', budget)['spent']} of {vm.read('Budget', budget)['limit']}")
    return vm


if __name__ == "__main__":
    run()
