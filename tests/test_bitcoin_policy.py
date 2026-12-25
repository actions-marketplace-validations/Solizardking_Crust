"""Spending policies compiled to Bitcoin scripts: the language, the bytes, the Lean proof and the model.

`python3 -m bitcoin.core_check` compares the model with Bitcoin Core itself. That needs a bitcoind, so it is not run here;
`bitcoin/core-comparison.json` is its last result. The same goes for `bitcoin.wait_check` and `bitcoin/wait-comparison.json`.
"""
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bitcoin import core_check, wait_check
from bitcoin.policy import NETWORKS, _number, address, build, parse, read_key, script, witness
from bitcoin.prove import THEORY, prove
from compiler.errors import CompileError
from prover.engine import find_lean

ROOT = Path(__file__).resolve().parents[1]
VAULT = (ROOT / "examples/bitcoin/vault.crust").read_text(encoding="utf-8")
FAMILY = (ROOT / "examples/bitcoin/family.crust").read_text(encoding="utf-8")
LEAN = find_lean()
A, B = (core_check.public(core_check.secret(n)) for n in ("owner", "backup"))
KEYS = {"owner": A.hex(), "backup": B.hex()}


class Language(unittest.TestCase):
    def refused(self, source, words):
        with self.assertRaises(CompileError) as caught:
            parse("bitcoin policy p; key a; key b; " + source)
        self.assertIn(words, str(caught.exception))

    def test_dangerous_or_wrong_policies_are_refused(self):
        self.refused("", "at least one 'spend'")
        self.refused("spend x { after 5 blocks; }", "anyone could take the coin")
        self.refused("spend x { signed by a; }", "'b' is never used")
        self.refused("spend x { signed by 2 of (a, a); }", "listed twice")
        self.refused("spend x { signed by 3 of (a, b); }", "needs 3 signatures")
        self.refused("spend x { signed by c; }", "no key called 'c'")
        self.refused("spend x { signed by a; after 0 blocks; }", "from 1 to 65535")
        self.refused("spend x { signed by a; after 65536 blocks; }", "from 1 to 65535")
        self.refused("spend x { signed by a; } spend x { signed by b; }", "two ways")
        self.refused("spend x { signed by a; signed by b; }", "given twice")
        self.refused("spend x { signed by a; after 1 block; after 2 blocks; }", "given twice")

    def test_only_public_keys_on_the_curve(self):
        self.assertEqual(read_key("a", A.hex()), A)
        for text, words in (("11" * 32, "private key"), ("K" + "x" * 51, "private key"), ("04" + "11" * 64, "compressed"),
                            ("02" + "ff" * 32, "not a point"), (f"02{5:064x}", "not a point")):
            with self.assertRaises(CompileError) as caught:
                read_key("a", text)
            self.assertIn(words, str(caught.exception))
            self.assertNotIn(text, str(caught.exception))       # never repeat what may be a secret

    def test_keys_and_networks(self):
        for keys, words in (({"owner": A.hex()}, "'backup'"), ({**KEYS, "x": A.hex()}, "no key called 'x'"),
                            ({"owner": A.hex(), "backup": A.hex()}, "same public key")):
            with self.assertRaises(CompileError) as caught:
                build(VAULT, keys, "regtest")
            self.assertIn(words, str(caught.exception))
        self.assertEqual(list(NETWORKS), ["regtest"])
        with self.assertRaises(CompileError):
            build(VAULT, KEYS, "mainnet")


class Bytes(unittest.TestCase):
    def test_the_vault_is_these_bytes(self):
        want = "6321" + A.hex() + "ac67029000b27521" + B.hex() + "ac68"
        _, code, artifact = build(VAULT, KEYS, "regtest")
        self.assertEqual(code.hex(), want)
        self.assertEqual(artifact["script_pubkey"], "0020" + hashlib.sha256(code).hexdigest())

    def test_numbers(self):
        self.assertEqual([_number(n).hex() for n in (1, 16, 17, 127, 128, 255, 256, 32767, 32768, 65535)],
                         ["51", "60", "0111", "017f", "028000", "02ff00", "020001", "02ff7f", "03008000", "03ffff00"])

    def test_address_matches_the_one_core_gave(self):
        recorded = json.loads((ROOT / "bitcoin/core-comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(build(VAULT, KEYS, "regtest")[2]["address"], recorded["vault_address"])

    def test_the_largest_policies_fit_or_are_refused(self):
        names = [f"k{i}" for i in range(15)]
        keys = {n: core_check.public(i + 1) for i, n in enumerate(names)}
        way = f"signed by 15 of ({', '.join(names)}); after 65535 blocks;"
        source = "bitcoin policy big;" + "".join(f"key {n};" for n in names) + "".join(f"spend w{i} {{ {way} }}" for i in range(7))
        with self.assertRaises(CompileError) as caught:
            script(parse(source), keys)
        self.assertIn("too large", str(caught.exception))

    def test_the_core_comparison_is_for_this_theory(self):
        recorded = json.loads((ROOT / "bitcoin/core-comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(recorded["theory_sha256"], hashlib.sha256(THEORY.read_bytes()).hexdigest(),
                         "BitcoinPolicy.lean changed: run python3 -m bitcoin.core_check again")
        self.assertEqual(recorded["mismatches"], 0)


class Waits(unittest.TestCase):
    def test_the_receipt_is_about_these_scripts(self):
        receipt = json.loads((ROOT / "bitcoin/wait-comparison.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["theory_sha256"], hashlib.sha256(THEORY.read_bytes()).hexdigest())
        waits = [int(n) for n in wait_check.WAITS.split(",")]
        self.assertEqual([p["wait"] for p in receipt["policies"]], [*waits, 12960])
        self.assertEqual(receipt["policies"][-1]["source"], FAMILY)
        for policy in receipt["policies"]:
            case, wait = wait_check.Case(policy["name"], policy["source"]), policy["wait"]
            self.assertEqual((case.code.hex(), case.wait), (policy["witness_script"], wait))
            early = [("one block early", wait - 1, 2, wait)] * (wait > 1)      # at age 0 the coin is not in the chain yet
            self.assertEqual([(s["name"], s["age"], s["version"], s["sequence"]) for s in policy["spends"]],
                             early + [(name, wait, version, sequence) for name, version, sequence, _ in wait_check.shapes(wait)])
            self.assertEqual([s["name"] for s in policy["spends"] if s["core"] == "accepted"], ["on time"])


@unittest.skipUnless(LEAN, "Lean is not installed")
class Proof(unittest.TestCase):
    def test_both_examples_are_proved(self):
        for source in (VAULT, FAMILY):
            keys = {k: core_check.public(core_check.secret(k)).hex() for k in parse(source).keys}
            _, receipt = prove(source, keys, "regtest", LEAN)
            self.assertEqual((receipt["status"], receipt["reason"]), ("proved", None))
            self.assertEqual(len(receipt["theorems"]), 4)

    def test_wrong_bytes_are_not_proved(self):
        code = build(VAULT, KEYS, "regtest")[1]
        wait = b"\x02\x90\x00\xb2\x75"
        for name, bad in (("no wait", code.replace(wait, b"")), ("a shorter wait", code.replace(wait, b"\x02\x8f\x00\xb2\x75")),
                          ("keys swapped", code.replace(A, b"?" * 33).replace(B, A).replace(b"?" * 33, B)),
                          ("cut short", code[:-1])):
            self.assertNotEqual(bad, code, name)
            self.assertEqual(prove(VAULT, KEYS, "regtest", LEAN, bad)[1]["status"], "not proved", name)

    def test_the_model_takes_good_witnesses_and_no_others(self):
        built, _, _ = core_check.prepare(FAMILY)
        policy, code, secrets = built
        coin, out = bytes(36), core_check.output(1, b"\x51")

        def case(way, who, version=2, sequence=0xFFFFFFFD):
            z = core_check.digest(coin, code, version, sequence, out)
            sigs = {k: core_check.sign(d, z) for k, d in secrets.items()}
            items = witness(policy, way, [sigs[k] for k in who], code)[:-1]
            return {"script": code.hex(), "witness": [i.hex() for i in reversed(items)], "version": version, "sequence": sequence,
                    "valid": [[s.hex(), core_check.public_of[k].hex()] for k, s in sigs.items()]}
        rows = [(case("together", ["ana", "ben"]), True), (case("together", ["ana", "cal"]), True),
                (case("together", ["cal", "ana"]), False),                      # out of order
                (case("together", ["ana", "ana"]), False), (case("together", ["ana", "safe_deposit"]), False),
                (case("recover", ["safe_deposit"], sequence=12960), True), (case("recover", ["safe_deposit"], sequence=12959), False),
                (case("recover", ["safe_deposit"], 1, 12960), False), (case("recover", ["ana"], sequence=12960), False)]
        self.assertEqual(core_check.model(LEAN, [r for r, _ in rows]), [want for _, want in rows])

    def test_random_policies_are_proved(self):
        rng = random.Random(7)
        for number in range(3):
            source = core_check.random_policy(rng, number)
            _, keys, _ = core_check.prepare(source)
            self.assertEqual(prove(source, keys, "regtest", LEAN)[1]["status"], "proved", source)

    def test_command_line(self):
        command = [sys.executable, "-m", "crustcli", "bitcoin", "examples/bitcoin/vault.crust", "--key", f"owner={A.hex()}"]
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([*command, "--key", f"backup={B.hex()}", "--network", "regtest", "--out-dir", tmp],
                                  cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("PROVED", done.stdout)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["vault.bitcoin.json", "vault.proof.json"])
        self.assertEqual(subprocess.run([*command, "--network", "regtest"], cwd=ROOT, capture_output=True).returncode, 2)
        self.assertEqual(subprocess.run([*command, "--network", "mainnet"], cwd=ROOT, capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
