"""Does the PQ authorization gate read the records that the deployed registry writes? Not yet.

The gate (compiler/sbpf_pq_gate.py) and the CLAWD PQ Key Registry use different accounts. These
tests run the gate's bytes on a record from the registry's own vectors, so that the gap stays
visible. When an adapter closes it, they fail and evidence/records/pq-stack-link.json must change.
"""
import importlib.util
import json
import unittest
from pathlib import Path

import pq_registry as R
from compiler import sbpf_pq_gate as G
from native import pq_gate as N

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "fixtures/pq-key-registry-v1.json").read_text())["cases"]
RECORDS = [bytes.fromhex(c["record"]["bytes_hex"]) for c in CASES]


class Layout(unittest.TestCase):
    def test_length_tag_and_cutover_differ(self):
        self.assertTrue(RECORDS)
        for raw in RECORDS:
            self.assertEqual((len(raw), raw[:8]), (R.RECORD_LEN, R.DISCRIMINATOR))
        self.assertEqual((G.RECORD_LEN, G.RECORD_TAG), (88, b"crustpqr"))
        # Offset 80 is the gate's cutover slot and the registry's scheme list.
        first = CASES[0]["keys"][0]["scheme_id"]
        self.assertEqual(int.from_bytes(RECORDS[0][G.R_CUTOVER:G.R_CUTOVER + 8], "little"), first)

    def test_a_registry_commitment_is_not_a_key(self):
        # The gate wants the verdict's 32 bytes to equal the record's. A registry commitment also
        # covers the scheme list and may cover several keys, so it needs an opening proof.
        for c in CASES:
            self.assertNotIn(c["commitment_hex"], c["leaf_hashes_hex"])


@unittest.skipUnless(importlib.util.find_spec("solders"), "solders (LiteSVM) is not installed")
class Execution(unittest.TestCase):
    def setUp(self):
        self.lite = N.Lite(G.compile_pq_gate(N.SOURCE.read_text()))

    def test_the_gate_refuses_a_registry_record(self):
        self.assertEqual(self.lite.run(N.case())[0], 0)  # the same request passes with a fixture record
        for raw in RECORDS:
            c = N.case(authority=raw[16:48], signed=False,
                       verdict={"data": N.verdict(root=raw[48:80])}, record={"data": raw})
            self.assertEqual(self.lite.run(c)[0], G.ERR_ACCOUNTS)

    def test_cutting_the_record_to_size_does_not_help(self):
        for raw in RECORDS:
            c = N.case(authority=raw[16:48], signed=False,
                       verdict={"data": N.verdict(root=raw[48:80])}, record={"data": raw[:G.RECORD_LEN]})
            self.assertEqual(self.lite.run(c)[0], 6100)  # not registered: another tag


if __name__ == "__main__":
    unittest.main()
