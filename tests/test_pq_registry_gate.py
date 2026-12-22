"""svm-000003: the gate that reads the registry's own records. Source, bytes and local runs agree."""
import gzip
import hashlib
import json
import os
import unittest
from importlib.util import find_spec
from pathlib import Path

import pq_registry as R
from compiler import sbpf_pq_registry_gate as G
from compiler.errors import CompileError

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/pq-registry-gate"
SOURCE = (HERE / "program.crust").read_text(encoding="utf-8")
RUN = json.loads((HERE / "results/litesvm.json").read_text())
PROOF = json.loads((HERE / "results/bytecode-proof.json").read_text())
VERIFIER = os.environ.get("CRUST_PQ_VERIFIER")        # path of the built verifier program
sha = lambda raw: hashlib.sha256(raw).hexdigest()


class Source(unittest.TestCase):
    def test_the_rule_is_svm_000001_verbatim(self):
        old = (ROOT / "examples/crypto-notes/svm-hybrid-pq-authorization/program.crust").read_text(encoding="utf-8")
        rule = old[old.index("  fn authorize("):old.index("  // 0 means authorized")]
        self.assertIn(rule, SOURCE)

    def test_layout_is_the_registrys(self):
        self.assertEqual((G.RECORD_LEN, G.RECORD_TAG), (R.RECORD_LEN, R.DISCRIMINATOR))
        for case in json.loads((ROOT / "fixtures/pq-key-registry-v1.json").read_text())["cases"]:
            raw = bytes.fromhex(case["record"]["bytes_hex"])
            self.assertEqual(raw[G.R_VERSION], G.RECORD_VERSION)
            self.assertEqual(raw[G.R_AUTHORITY:][:32].hex(), case["authority_hex"])
            self.assertEqual(raw[G.R_COMMITMENT:][:32].hex(), case["commitment_hex"])
            self.assertEqual(int.from_bytes(raw[G.R_UPDATED:][:8], "little"), case["record"]["updated_slot"])

    def test_cutover_is_in_the_bytes(self):
        self.assertNotEqual(G.compile_pq_registry_gate(SOURCE, 5), G.compile_pq_registry_gate(SOURCE, 6))
        for bad in (0, 1 << 64):
            with self.assertRaises(CompileError):
                G.compile_pq_registry_gate(SOURCE, bad)


class Saved(unittest.TestCase):
    def test_results_are_for_these_files(self):
        gate = sha(G.compile_pq_registry_gate(SOURCE))
        self.assertEqual(RUN["programs"]["gate"]["sha256"], gate)
        self.assertEqual(PROOF["elf_sha256"], gate)
        self.assertEqual(RUN["source_sha256"], sha(SOURCE.encode()))
        self.assertEqual(RUN["programs"]["verifier"]["sha256"], (HERE / "verifier/program.so.sha256").read_text().split()[0])
        registry = gzip.decompress((HERE / "registry/devnet-registry.so.gz").read_bytes())
        self.assertEqual(RUN["programs"]["registry"]["sha256"], sha(registry))
        self.assertTrue(all(c["exit"] == c["expected"] for c in RUN["cases"]))
        self.assertEqual({c["exit"] for c in RUN["cases"] if c["program"] == "gate"},
                         {0, 1, 6100, 6101, 6102, 6103, 6104, 6105})


@unittest.skipUnless(find_spec("z3"), "z3-solver is not installed")
class Symbolic(unittest.TestCase):
    def test_bytes_match_source_and_hand_written_rule(self):
        from verify import pq_registry_gate as V
        got = V.prove(SOURCE, G.compile_pq_registry_gate(SOURCE))
        self.assertEqual({**got, "result": {**got["result"], "seconds": 0}}["result"]["paths_by_exit_code"],
                         PROOF["result"]["paths_by_exit_code"])

    def test_changed_rules_are_caught(self):
        from verify import pq_registry_gate as V
        for old, new in (("slot > lastSlot", "slot >= lastSlot"), ("updated >= cutover", "updated > cutover"),
                         ("slot >= cutover || edValid", "slot > cutover || edValid"), ("if !keyBound", "if keyBound")):
            self.assertIn(old, SOURCE)
            changed = SOURCE.replace(old, new)
            with self.assertRaises(V.Unproved, msg=new):
                V.prove(changed, G.compile_pq_registry_gate(changed))
        with self.assertRaises(V.Unproved):
            V.prove(SOURCE, G.compile_pq_registry_gate(SOURCE, G.CUTOVER_SLOT + 1))


@unittest.skipUnless(VERIFIER and find_spec("solders"), "needs CRUST_PQ_VERIFIER and solders")
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = Path(VERIFIER).read_bytes()

    def test_every_scenario(self):
        from native import pq_registry_gate as N
        self.assertEqual(sha(self.elf), N.VERIFIER_SHA256)
        got = N.run(self.elf)
        # Signing is randomized, so the verifier's cost moves by a few hundred CU between runs.
        self.assertLess(got["verifier_cu_max"], 1_360_000)
        self.assertEqual(self.exact(got), self.exact(RUN))

    @staticmethod
    def exact(run):
        rows = [{k: v for k, v in r.items() if k != "compute_units" or r["program"] == "gate"} for r in run["cases"]]
        return {**run, "cases": rows, "verifier_cu_max": None}

    def test_without_the_freeze_the_ed25519_forger_wins(self):
        """The control: the 6105 rule, and nothing else, stops the key swap after the cutover."""
        from native import pq_registry_gate as N
        weak = SOURCE.replace("else if updated >= cutover { 6105 }", "")
        self.assertNotEqual(weak, SOURCE)
        for source, want in ((SOURCE, 6105), (weak, 0)):
            w = N.World(self.elf, G.compile_pq_registry_gate(source))
            owner = w.wallet("owner")
            pq, keys = N.attacker_keys()
            w.slot(N.CUTOVER)
            w.must(w.registry(owner, 0, keys))
            code, _, verdict, digest = w.verify(owner, pq, keys)
            self.assertEqual(code, 0)
            self.assertEqual(w.gate(owner, verdict, digest, True)[0], want)


if __name__ == "__main__":
    unittest.main()
