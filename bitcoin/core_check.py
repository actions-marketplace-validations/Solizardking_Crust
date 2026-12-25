"""Send good and bad spends to a private Bitcoin Core node, and compare its verdicts with the Lean model.

    python3 -m bitcoin.core_check --bitcoind PATH [--policies 40] [--cases 60] [--out receipt.json]

It starts its own regtest node in a temporary folder, with no connections to other nodes, and stops it at the
end. The coins are worthless and the keys are made from a fixed text, so never use them for anything else.
"""
import argparse
import base64
import collections
import hashlib
import http.client
import json
import os
import random
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from . import policy as compiler
from .prove import THEORY, prove

START = 1700000000                          # a fixed clock, so that a second run gives the same coins
VALUE, FEE = 100_000, 1_000
ANYONE = bytes([0x51])                      # the test coins start in a script that anyone can spend

# ---------------------------------------------------------------- test signatures (secp256k1, not for real use)

P, N = compiler._P, 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _add(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0] and (a[1] + b[1]) % P == 0:
        return None
    m = (3 * a[0] * a[0] * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)) % P
    x = (m * m - a[0] - b[0]) % P
    return x, (m * (a[0] - x) - a[1]) % P


def _times(k, point=G):
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point, k = _add(point, point), k >> 1
    return out


def secret(label):
    return int.from_bytes(hashlib.sha256(b"crust regtest key, worthless: " + label.encode()).digest(), "big") % (N - 1) + 1


def public(d):
    x, y = _times(d)
    return bytes([2 + y % 2]) + x.to_bytes(32, "big")


def sign(d, digest, high=False):
    z = int.from_bytes(digest, "big")
    k = int.from_bytes(hashlib.sha256(d.to_bytes(32, "big") + digest).digest(), "big") % (N - 1) + 1
    r = _times(k)[0] % N
    s = pow(k, -1, N) * (z + r * d) % N
    if (s > N // 2) != high:
        s = N - s

    def part(v):
        raw = v.to_bytes(v.bit_length() // 8 + 1, "big")
        return b"\x02" + bytes([len(raw)]) + raw
    body = part(r) + part(s)
    return b"\x30" + bytes([len(body)]) + body + b"\x01"        # SIGHASH_ALL


# ---------------------------------------------------------------- transactions

def twice(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def size(n):
    return bytes([n]) if n < 253 else b"\xfd" + n.to_bytes(2, "little")


def sized(data):
    return size(len(data)) + data


def le(n, width):
    return n.to_bytes(width, "little")


def output(value, script):
    return le(value, 8) + sized(script)


def digest(coin, code, version, sequence, out):
    """BIP 143, for one input and SIGHASH_ALL."""
    return twice(le(version, 4) + twice(coin) + twice(le(sequence, 4)) + coin + sized(code) + le(VALUE, 8)
                 + le(sequence, 4) + twice(out) + le(0, 4) + le(1, 4))


def spend(coin, version, sequence, out, items):
    return (le(version, 4) + b"\0\1\1" + coin + b"\0" + le(sequence, 4) + b"\1" + out
            + size(len(items)) + b"".join(map(sized, items)) + le(0, 4))


class Core:
    def __init__(self, binary, *options):
        self.dir = Path(tempfile.mkdtemp(prefix="crust-regtest-"))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.process = subprocess.Popen(
            [binary, "-regtest", f"-datadir={self.dir}", f"-rpcport={self.port}", "-server", "-listen=0", "-connect=0",
             "-dnsseed=0", "-fixedseeds=0", "-disablewallet", "-printtoconsole=0", f"-mocktime={START}", *options],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        cookie, end = self.dir / "regtest" / ".cookie", time.time() + 40
        while True:
            try:
                self.auth = base64.b64encode(cookie.read_bytes()).decode()
                self.version = self("getnetworkinfo")["subversion"]
                return
            except (OSError, RuntimeError):
                if self.process.poll() is not None or time.time() > end:
                    error = self.process.stderr.read().decode() if self.process.poll() is not None else "no answer"
                    self.close()
                    raise SystemExit(f"Bitcoin Core did not start: {error}") from None
                time.sleep(0.2)

    def __call__(self, method, *params):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        link.request("POST", "/", json.dumps({"method": method, "params": params, "id": 1}),
                     {"Authorization": f"Basic {self.auth}"})
        body = link.getresponse().read()
        link.close()
        reply = json.loads(body or b'{"error": {"message": "empty reply"}}')
        if reply["error"]:
            raise RuntimeError(reply["error"]["message"])
        return reply["result"]

    def mine(self, blocks, script=ANYONE):
        out = []
        while blocks > 0:
            out += self("generatetodescriptor", min(blocks, 500), f"raw({script.hex()})")
            blocks -= 500
        return out

    def verdict(self, tx):
        """Is this transaction valid in the next block? By consensus rules alone, and without adding the block."""
        try:
            self("generateblock", f"raw({ANYONE.hex()})", [tx.hex()], False)
            return "accepted"
        except RuntimeError as error:
            return str(error)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(30)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stderr.close()
        shutil.rmtree(self.dir, ignore_errors=True)


def fund(core, scripts):
    """One coin for each witness script, all in one block. Returns their outpoints."""
    block = core("getblock", core("getblockhash", core.next), 2)
    core.next += 1
    coinbase = block["tx"][0]
    total = round(coinbase["vout"][0]["value"] * 10**8)
    outs = [output(VALUE, b"\0\x20" + hashlib.sha256(s).digest()) for s in scripts]
    outs.append(output(total - VALUE * len(scripts) - 100_000, ANYONE))
    tx = (le(2, 4) + b"\1" + bytes.fromhex(coinbase["txid"])[::-1] + le(0, 4) + b"\0" + b"\xff" * 4
          + size(len(outs)) + b"".join(outs) + le(0, 4))
    core("generateblock", f"raw({ANYONE.hex()})", [tx.hex()])
    return [twice(tx) + le(i, 4) for i in range(len(scripts))]


# ---------------------------------------------------------------- cases

def random_policy(rng, number):
    names = [f"k{i}" for i in range(rng.randint(1, 6))]
    ways, used = [], set()
    for w in range(rng.randint(1, 4)):
        some = rng.sample(names, rng.randint(1, len(names)))
        used.update(some)
        wait = rng.choice([0, 0, 1, 2, 16, 17, 127, 128, 144, 200, 255, 256])
        ways.append(f"spend w{w} {{ signed by {rng.randint(1, len(some))} of ({', '.join(some)}); "
                    + (f"after {wait} blocks; " if wait else "") + "}")
    return f"bitcoin policy random{number};\n" + "".join(f"key {n};\n" for n in names if n in used) + "\n".join(ways) + "\n"


def cases(rng, built, coin, count):
    """Spends that should work, and changed ones that mostly should not. Yields the pieces of each."""
    policy, code, secrets = built
    out = output(VALUE - FEE, ANYONE)
    signed = {}

    def signatures(version, sequence):
        if (version, sequence) not in signed:
            z = digest(coin, code, version, sequence, out)
            other = hashlib.sha256(z).digest()
            signed[version, sequence] = ({k: sign(d, z) for k, d in secrets.items()}, {k: sign(d, other) for k, d in secrets.items()},
                                         {k: sign(d, z, high=True) for k, d in secrets.items()})
        return signed[version, sequence]

    for number in range(count):
        way = policy.ways[number % len(policy.ways)]
        version, sequence = 2, way.blocks or 0xFFFFFFFD
        if number >= len(policy.ways) and rng.random() < 0.35:
            version = rng.choice([1, 2, 2, 3])
            sequence = rng.choice([0, way.blocks, way.blocks + 1, max(way.blocks - 1, 0), way.blocks | 1 << 16, 1 << 22,
                                   1 << 31 | way.blocks, 0xFFFFFFFF])
        good, wrong, high = signatures(version, sequence)
        chosen = rng.sample(way.keys, way.need)
        who = [k for k in way.keys if k in chosen]
        items = compiler.witness(policy, way.name, [good[k] for k in who], code)[:-1]
        if number >= len(policy.ways):
            for _ in range(rng.choice([0, 1, 1, 1, 2])):
                other = rng.choice([good, good, wrong, high])[rng.choice(list(secrets))]
                junk = rng.choice([b"", b"\1", b"\2", b"\x80", b"\0", b"\0\0", b"\0\x80", b"\x80\0", b"\xff" * 9, other, other, other])
                at = rng.randrange(len(items) + 1)
                action = rng.choice(["replace", "replace", "replace", "insert", "remove", "swap"])
                if action == "insert":
                    items.insert(at, junk)
                elif items and action == "replace":
                    items[at % len(items)] = junk
                elif items and action == "remove":
                    del items[at % len(items)]
                elif len(items) > 1:
                    i, j = rng.sample(range(len(items)), 2)
                    items[i], items[j] = items[j], items[i]
        # Which signature is good for which key is known from how it was made. Lean is told, not asked.
        valid = [[s.hex(), public_of[k].hex()] for table in (good, high) for k, s in table.items()]
        yield {"tx": spend(coin, version, sequence, out, items + [code]), "version": version, "sequence": sequence,
               "script": code.hex(), "witness": [i.hex() for i in reversed(items)], "valid": valid}


public_of = {}

RUNNER = """import BitcoinPolicy
import Lean.Data.Json
open Lean Crust.BitcoinPolicy

def nibble (c : Char) : Nat := if c.isDigit then c.toNat - 48 else c.toNat - 87
def unhex (s : String) : Bytes := go s.toList where
  go : List Char → Bytes
    | a :: b :: r => (16 * nibble a + nibble b) :: go r
    | _ => []

def verdict (j : Json) : Except String Bool := do
  let valid ← j.getObjValAs? (List (List String)) "valid"
  let pairs := valid.map fun p => p.map unhex
  let t : Spend := { chk := fun s k => pairs.contains [s, k], version := ← j.getObjValAs? Nat "version", sequence := ← j.getObjValAs? Nat "sequence" }
  return acceptsBytes t (unhex (← j.getObjValAs? String "script")) ((← j.getObjValAs? (List String) "witness").map unhex)

def main (args : List String) : IO Unit := do
  let j ← IO.ofExcept (Json.parse (← IO.FS.readFile args[0]!))
  for c in ← IO.ofExcept j.getArr? do
    IO.println (toString (← IO.ofExcept (verdict c)))
"""


def model(lean, rows):
    """What the Lean model says about each case."""
    with tempfile.TemporaryDirectory(prefix="crust-model-") as tmp:
        folder = Path(tmp)
        shutil.copy(THEORY, folder / "BitcoinPolicy.lean")
        (folder / "Run.lean").write_text(RUNNER, encoding="utf-8")
        (folder / "cases.json").write_text(json.dumps([{k: r[k] for k in ("script", "witness", "valid", "version", "sequence")} for r in rows]))
        env = {**os.environ, "LEAN_PATH": tmp}
        subprocess.run([lean, "-o", "BitcoinPolicy.olean", "BitcoinPolicy.lean"], cwd=tmp, env=env, check=True)
        done = subprocess.run([lean, "--run", "Run.lean", "cases.json"], cwd=tmp, env=env, check=True, capture_output=True, text=True)
    said = [line == "true" for line in done.stdout.split()]
    if len(said) != len(rows):
        raise SystemExit("Lean did not answer every case")
    return said


def prepare(source):
    """Compile with test keys."""
    parsed = compiler.parse(source)
    secrets = {k: secret(k) for k in parsed.keys}
    public_of.update({k: public(d) for k, d in secrets.items()})
    keys = {k: public_of[k].hex() for k in parsed.keys}
    _, code, artifact = compiler.build(source, keys, "regtest")
    return (parsed, code, secrets), keys, artifact


def check_vault(core, lean, source):
    """The example, one step at a time. Then the same with a compiler that forgets the wait."""
    built, keys, artifact = prepare(source)
    policy, code, secrets = built
    out = output(VALUE - FEE, b"\0\x20" + hashlib.sha256(ANYONE).digest())    # an ordinary kind of output, so nodes relay it
    row = core("validateaddress", artifact["address"])
    asm = core("decodescript", code.hex())
    need(row["isvalid"] and row["scriptPubKey"] == artifact["script_pubkey"], "Core reads the address as another script")
    need(asm["segwit"]["address"] == artifact["address"], "Core gives the script another address")
    _, receipt = prove(source, keys, "regtest", lean)
    need(receipt["status"] == "proved", f"not proved: {receipt['reason']}")
    broken = code.replace(b"\x02\x90\x00\xb2\x75", b"")
    need(len(broken) == len(code) - 5, "the fault was not planted")
    _, refused = prove(source, keys, "regtest", lean, broken)
    need(refused["status"] == "not proved", "Lean passed a script without the wait")
    coin, weak = fund(core, [code, broken])

    def attempt(who, way, version=2, sequence=0xFFFFFFFD, at=coin, script=code):
        sig = sign(secrets[who], digest(at, script, version, sequence, out))
        return spend(at, version, sequence, out, compiler.witness(policy, way, [sig], script))
    steps = []

    def expect(what, tx, good, reason=""):
        said = core.verdict(tx)
        need((said == "accepted") == good and reason in said, f"{what}: Core says {said}")
        # Good spends must also pass the stricter rules for relaying.
        relay = core("testmempoolaccept", [tx.hex()], 0)[0]
        need(relay["allowed"] == good, f"{what}: relaying says {relay}")
        steps.append({"spend": what, "core": "accepted" if good else "rejected"})
    expect("owner, at once", attempt("owner", "now"), True)
    expect("backup, at once", attempt("backup", "recover", sequence=144), False, "non-BIP68-final")
    expect("backup, at once, without claiming an age", attempt("backup", "recover"), False, "Locktime requirement not satisfied")
    expect("backup, posing as the owner", attempt("backup", "now"), False)
    expect("backup, at once, from the script without the wait", attempt("backup", "recover", at=weak, script=broken), True)
    core.mine(142)
    expect("backup, one block too early", attempt("backup", "recover", sequence=144), False, "non-BIP68-final")
    core.mine(1)
    expect("backup, after 144 blocks", attempt("backup", "recover", sequence=144), True)
    expect("backup, after 144 blocks, with a version 1 transaction", attempt("backup", "recover", 1, 144), False,
           "Locktime requirement not satisfied")
    expect("owner, after 144 blocks", attempt("owner", "now"), True)
    core("sendrawtransaction", attempt("backup", "recover", sequence=144).hex(), 0)
    core.mine(1)
    expect("owner, after the backup took the coin", attempt("owner", "now"), False, "missingorspent")
    return steps, receipt


def reason(said):
    """Core's message without the parts that name this transaction."""
    found = re.search(r"failed: ([\w-]+)(?: \((.+?)\), )?", said)
    return (found[2] or found[1]) if found else said


def need(ok, message):
    if not ok:
        raise SystemExit(f"FAILED: {message}")


def main(argv=None):
    from prover.engine import find_lean, lean_version
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bitcoind", required=True)
    parser.add_argument("--policies", type=int, default=40)
    parser.add_argument("--cases", type=int, default=60, help="spends of each policy")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    lean, rng = find_lean(), random.Random(args.seed)
    need(lean, "Lean was not found")
    examples = Path(__file__).parents[1] / "examples" / "bitcoin"
    sources = [p.read_text(encoding="utf-8") for p in sorted(examples.glob("*.crust"))]
    sources = [s for s in sources if all(w.blocks <= 256 for w in compiler.parse(s).ways)]
    sources += [random_policy(rng, i) for i in range(args.policies)]
    core = Core(args.bitcoind)
    try:
        core.next = 1
        core.mine(110)
        numbers = []
        for wait in (1, 16, 17, 127, 128, 255, 256, 32767, 32768, 65535):
            asm = core("decodescript", compiler._number(wait).hex() + "b2")["asm"]
            need(asm == f"{wait} OP_CHECKSEQUENCEVERIFY", f"Core reads the wait {wait} as {asm}")
            numbers.append(wait)
        steps, receipt = check_vault(core, lean, (examples / "vault.crust").read_text(encoding="utf-8"))
        built = [prepare(s)[0] for s in sources]
        coins = fund(core, [b[1] for b in built])
        core.mine(300)                      # older than any wait here, so BIP 68 never decides and the script does
        rows = [c for b, coin in zip(built, coins) for c in cases(rng, b, coin, args.cases)]
        said = [core.verdict(r["tx"]) for r in rows]
        version = core.version
    finally:
        core.close()
    lean_said = model(lean, rows)
    reasons = collections.Counter(map(reason, said))
    wrong = [i for i, (a, b) in enumerate(zip(said, lean_said)) if (a == "accepted") != b]
    if wrong:
        r = rows[wrong[0]]
        raise SystemExit(f"{len(wrong)} of {len(rows)} differ. First: Core {said[wrong[0]]}, Lean {lean_said[wrong[0]]}, "
                         + json.dumps({k: v for k, v in r.items() if k != "tx"}))
    summary = {
        "schema": "crust/bitcoin-core-comparison/v1", "network": "regtest", "bitcoin_core": version,
        "bitcoind_sha256": hashlib.sha256(Path(args.bitcoind).read_bytes()).hexdigest(), "lean": lean_version(lean),
        "theory_sha256": hashlib.sha256(THEORY.read_bytes()).hexdigest(), "vault": steps,
        "vault_address": receipt["address"], "waits_read_back": numbers,
        "seed": args.seed, "policies": len(sources), "cases": len(rows), "accepted": said.count("accepted"),
        "rejected": len(rows) - said.count("accepted"), "mismatches": 0, "core_reasons": dict(sorted(reasons.items())),
        "cases_sha256": hashlib.sha256(b"".join(r["tx"] + s.encode() for r, s in zip(rows, said))).hexdigest()}
    text = json.dumps(summary, indent=2) + "\n"
    print(text, end="")
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
