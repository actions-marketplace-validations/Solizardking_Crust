"""Record what a private Bitcoin Core node does with waits: refused one block early, taken on time.

    python3 -m bitcoin.wait_check --bitcoind PATH [--waits 1,16,...] [--out receipt.json]

These are the G-CSV shapes of docs/bitcoin-script-correspondence.md, run on this prototype. `core_check` ages its random
coins past every wait, so there BIP 68 never decides. Here each coin is spent at its exact age, and the good spend is mined.
The coins are worthless and the keys are made from a fixed text, so never use them for anything else.
"""
import argparse
import hashlib
import json
from pathlib import Path

from . import core_check as cc
from . import policy as compiler
from .prove import THEORY

FAMILY = Path(__file__).parents[1] / "examples" / "bitcoin" / "family.crust"      # its wait is 12,960 blocks
WAITS = "1,2,16,17,127,128,255,256,257,1000,32767,32768,65535"
SOURCE = "bitcoin policy wait;\nkey k;\nspend later {{ signed by k; after {} blocks; }}\n"
EARLY, SCRIPT = "non-BIP68-final", "Locktime requirement not satisfied"


def shapes(wait):
    """The spends made when the coin is old enough: name, version, sequence, and what Core may say."""
    return [
        ("claims one block less", 2, wait - 1, (SCRIPT,)),
        ("disable bit set", 2, 1 << 31 | wait, (SCRIPT,)),
        # Core reads this as a time. If the coin is too young for that, BIP 68 refuses before the script runs.
        ("time unit instead of blocks", 2, 1 << 22 | wait, (SCRIPT, EARLY)),
        ("transaction version 1", 1, wait, (SCRIPT,)),
        ("on time", 2, wait, ("accepted",)),
    ]


class Case:
    def __init__(self, name, source):
        self.name, self.source = name, source
        (self.policy, self.code, self.secrets), _, _ = cc.prepare(source)
        self.way = next(w for w in self.policy.ways if w.blocks)
        self.wait, self.rows, self.coin = self.way.blocks, [], None

    def spend(self, version, sequence):
        out = cc.output(cc.VALUE - cc.FEE, cc.ANYONE)
        z = cc.digest(self.coin, self.code, version, sequence, out)
        sigs = {k: cc.sign(self.secrets[k], z) for k in self.way.keys[:self.way.need]}
        items = compiler.witness(self.policy, self.way.name, list(sigs.values()), self.code)
        # The transaction id leaves out the witness.
        bare = cc.le(version, 4) + b"\1" + self.coin + b"\0" + cc.le(sequence, 4) + b"\1" + out + cc.le(0, 4)
        return {"tx": cc.spend(self.coin, version, sequence, out, items), "txid": cc.twice(bare)[::-1].hex(),
                "script": self.code.hex(), "witness": [i.hex() for i in reversed(items[:-1])], "version": version,
                "sequence": sequence, "valid": [[s.hex(), cc.public_of[k].hex()] for k, s in sigs.items()]}

    def ask(self, core, age, name, version, sequence, expected):
        row = self.spend(version, sequence)
        said = core.verdict(row["tx"])
        found = next((e for e in expected if e in said), None)
        cc.need(found and (said == "accepted") == (found == "accepted"), f"{self.name}, {name}, age {age}: Core says {said}")
        self.rows.append({**row, "name": name, "age": age, "core": found})
        return row


def climb(core, height):
    """Mine up to `height`, ten minutes a block, and move the node's fixed clock along."""
    at = core("getblockcount")
    cc.need(at <= height, f"the chain is already at {at}, past {height}")
    while at < height:
        step = min(height - at, 500)
        core.now += 600 * step
        core("setmocktime", core.now)
        core.mine(step)
        at += step


def record(core, cases):
    core.next, core.now = 1, cc.START
    climb(core, 110)
    for case, coin in zip(cases, cc.fund(core, [c.code for c in cases])):
        case.coin = coin
    born = core("getblockcount")
    # A spend in the block at born + n has a coin of age n. Age 0 would be the coin's own block.
    for age in sorted({a for c in cases for a in (c.wait - 1, c.wait)} - {0}):
        climb(core, born + age - 1)
        for case in cases:
            if case.wait == age + 1:
                case.ask(core, age, "one block early", 2, case.wait, (EARLY,))
        ripe = [case.ask(core, age, *shape) for case in cases if case.wait == age for shape in shapes(age)][4::5]
        if ripe:
            block = core("generateblock", f"raw({cc.ANYONE.hex()})", [r["tx"].hex() for r in ripe])["hash"]
            cc.need(core("getblock", block)["tx"][1:] == [r["txid"] for r in ripe], "the good spends are not in the chain")


def main(argv=None):
    from prover.engine import find_lean, lean_version
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bitcoind", required=True)
    parser.add_argument("--waits", default=WAITS, help="besides the wait in family.crust")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    lean = find_lean()
    cc.need(lean, "Lean was not found")
    cases = [Case(f"wait {n}", SOURCE.format(n)) for n in map(int, args.waits.split(","))]
    cases.append(Case("family.crust", FAMILY.read_text(encoding="utf-8")))
    # The node's own index check walks the whole chain after each block, which is slow on long chains. It is not a rule.
    core = cc.Core(args.bitcoind, "-checkblockindex=0")
    try:
        record(core, cases)
        version, blocks = core.version, core("getblockcount")
    finally:
        core.close()
    rows = [r for c in cases for r in c.rows]
    for row, said in zip(rows, cc.model(lean, rows)):
        # Lean's model has the script but not the coin's age. So it takes the early spend, and only BIP 68 stops that one.
        cc.need(said == (row["name"] in ("on time", "one block early")), f"{row['name']}: Lean says {said}")
        row["lean"] = "accepted" if said else "rejected"
    text = json.dumps({
        "schema": "crust/bitcoin-wait-comparison/v1", "network": "regtest", "bitcoin_core": version,
        "bitcoind_sha256": hashlib.sha256(Path(args.bitcoind).read_bytes()).hexdigest(), "lean": lean_version(lean),
        "theory_sha256": hashlib.sha256(THEORY.read_bytes()).hexdigest(), "blocks": blocks, "spends": len(rows),
        "policies": [{
            "name": c.name, "source": c.source, "wait": c.wait, "witness_script": c.code.hex(),
            "witness_script_sha256": hashlib.sha256(c.code).hexdigest(), "funding_txid": c.coin[:32][::-1].hex(),
            "spends": [{k: r[k] for k in ("name", "age", "version", "sequence", "txid", "core", "lean")} for r in c.rows],
        } for c in cases]}, indent=1) + "\n"
    print(text, end="")
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
