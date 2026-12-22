import hashlib
import json
from dataclasses import replace
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chains.omni.roundtrip import (OfflineInbox, Message, PARTICIPANTS, NAMES,
                                    SOLANA, ETHEREUM, run_demo)
from compiler.errors import CompileError
from compiler.interp import call
from compiler.omnichain import compile_omni
from compiler.spec import parse_spec_source

SOURCE = Path("chains/omni/message.crust").read_text(encoding="utf-8")


class Omnichain(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)/"bundle"
        self.report = compile_omni(SOURCE, self.out)

    def test_single_source_packages_and_stable_statement_pins(self):
        chains = self.report["targets"]
        self.assertEqual(set(chains), {"solana", "bitcoin", "ethereum", "zcash", "cardano"})
        self.assertNotEqual(chains["ethereum"]["model.lean"], chains["solana"]["model.lean"])
        goal_sets = []
        for chain, files in chains.items():
            for file, expected in files.items():
                self.assertEqual(hashlib.sha256((self.out/chain/file).read_bytes()).hexdigest(), expected)
            spec = parse_spec_source((self.out/chain/"message.crust").read_text())
            self.assertEqual(spec.chain, chain)
            goal_sets.append([o.statement for o in spec.obligations])
        self.assertTrue(all(g == goal_sets[0] for g in goal_sets))
        self.assertEqual(len({f["model.lean"] for f in chains.values()}), 5)
        with self.assertRaises(FileExistsError):
            compile_omni(SOURCE, self.out)

    def test_bad_source_does_not_create_output(self):
        with self.assertRaises(CompileError):
            compile_omni(SOURCE.replace("chain omni;", "chain solana;"), self.out/"bad")
        self.assertFalse((self.out/"bad").exists())

    def test_roundtrip_and_full_truth_table(self):
        demo = run_demo(self.out)
        self.assertEqual(demo["ethereum_to_solana"], [42])
        self.assertEqual((demo["mesh_pairs"], demo["misroutes_refused"], demo["ring_value"]), (20, 80, 11))
        for chain, label in NAMES.items():
            inbox = OfflineInbox(chain, self.out/label/"message.crust")
            for a,b,c,d in product([False,True], repeat=4):
                self.assertEqual(call(inbox.rules,"admit",a,b,c,d),a and b and c and not d)

    def test_routing_malformed_and_replays(self):
        sol = OfflineInbox(SOLANA, self.out/"solana/message.crust")
        eth = OfflineInbox(ETHEREUM, self.out/"ethereum/message.crust")
        msg = Message(SOLANA, ETHEREUM, PARTICIPANTS[SOLANA], PARTICIPANTS[ETHEREUM], 7, 42)
        self.assertEqual(Message.decode(msg.encode()), msg)
        self.assertFalse(sol.receive(msg.encode(), fixture_verdict=True))
        self.assertFalse(eth.receive(replace(msg,emitter=b"Z"*32).encode(), fixture_verdict=True))
        self.assertFalse(eth.receive(replace(msg,receiver=b"Z"*32).encode(), fixture_verdict=True))
        for raw in (msg.encode()[:-1], b"FAIL"+msg.encode()[4:], replace(msg,sequence=0).encode()):
            with self.assertRaises(ValueError):
                eth.receive(raw, fixture_verdict=True)
        self.assertTrue(eth.receive(msg.encode(), fixture_verdict=True))
        self.assertFalse(eth.receive(replace(msg,value=99).encode(), fixture_verdict=True))
        self.assertEqual(eth.inbox,[(SOLANA, 42)])
        self.assertEqual(sol.inbox,[])

    def test_ordinal_receipt_binds_exact_audit_bytes(self):
        from unittest.mock import patch
        from chains.omni.ordinal import prepare
        fixture = {"source_sha256": self.report["source_sha256"],
                   "targets":self.report["targets"],
                   "obligations":{k: [{}] for k in self.report["targets"]}}
        for mode in (False, True):
            out = self.out / str(mode)
            with patch("chains.omni.ordinal.replay", return_value=fixture):
                path = prepare("unused", out, full_report=mode)
            parsed = json.loads(path.read_bytes())
            self.assertEqual(parsed["audit_sha256"],
                             hashlib.sha256((out/"proof-audit.json").read_bytes()).hexdigest())
            self.assertEqual("audit" in parsed, mode)
