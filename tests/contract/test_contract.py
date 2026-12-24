"""Contract layer tests: checker and reference interpreter."""
import pathlib
import unittest

from compiler.contract import load_contract
from compiler.contract_interp import Machine
from compiler.errors import CompileError

HERE = pathlib.Path(__file__).parent
ARB, PAYER, PAYEE, OTHER, A, B, WA, WB, KEY = 1, 2, 4, 5, 20, 30, 21, 31, 3


def load(name, init):
    return Machine(load_contract((HERE / name).read_text(encoding="utf-8")), init)


def n1():
    m = load("escrow_n1.crust", {"arbiter_id": ARB})
    assert m.call("fund", {"amount": 1000}, PAYER) is None
    return m


def open_deal(m, deal=10, amount=100, deadline=600, caller=PAYER):
    return m.call("open_deal", {"deal_id": deal, "payee": PAYEE, "amount": amount,
                           "deadline": deadline}, caller)


ATT = {"deal_id": 10, "att_deal_id": 10, "att_chain_id": 7, "att_contract": 99,
       "att_signer": ARB, "att_signature_valid": True}


def approve(m, **kw):
    return m.call("approve", {**ATT, **kw}, OTHER)


class N1(unittest.TestCase):
    def test_happy_path_conserves_funds(self):
        m = n1()
        self.assertIsNone(open_deal(m))
        self.assertEqual(m.state["total_escrowed"], 100)
        self.assertIsNone(approve(m))
        self.assertEqual(m.call("release", {"deal_id": 10, "to": OTHER}, OTHER), "ERR_WRONG_PAYEE")
        self.assertIsNone(m.call("release", {"deal_id": 10, "to": PAYEE}, OTHER))
        self.assertEqual(m.read("balances", PAYEE), 100)
        self.assertEqual(m.read("balances", PAYER), 900)
        self.assertEqual(m.state["total_escrowed"], 0)
        self.assertEqual(m.call("release", {"deal_id": 10, "to": PAYEE}, OTHER), "ERR_INVALID_STATUS")
        self.assertEqual(m.last_keys, {"deals": 10})

    def test_rejections(self):
        m = n1()
        before = m.snapshot()
        self.assertEqual(open_deal(m, amount=5000), "ERR_INSUFFICIENT_BALANCE")
        self.assertEqual(open_deal(m, deal=0), "ERR_ZERO_ID")
        self.assertEqual(m.snapshot(), before)
        open_deal(m)
        self.assertEqual(open_deal(m), "ERR_DEAL_EXISTS")
        self.assertEqual(approve(m, att_signer=OTHER), "ERR_UNAUTHORIZED_ARBITER")
        self.assertEqual(approve(m, att_signature_valid=False), "ERR_INVALID_SIGNATURE")
        self.assertEqual(approve(m, deal_id=11), "ERR_DEAL_NOT_FOUND")

    def test_reclaim_only_after_deadline_and_only_payer(self):
        m = n1()
        open_deal(m)
        self.assertEqual(m.call("reclaim", {"deal_id": 10}, PAYER), "ERR_DEADLINE_NOT_REACHED")
        self.assertIsNone(m.call("advance_time", {"secs": 601}, OTHER))
        self.assertEqual(approve(m), "ERR_DEADLINE_PASSED")
        self.assertEqual(m.call("reclaim", {"deal_id": 10}, OTHER), "ERR_UNAUTHORIZED_CALLER")
        self.assertIsNone(m.call("reclaim", {"deal_id": 10}, PAYER))
        self.assertEqual(m.read("balances", PAYER), 1000)

    def test_arithmetic_and_time(self):
        m = n1()
        self.assertEqual(m.call("fund", {"amount": 2 ** 64 - 1}, PAYER), "ERR_ARITHMETIC")
        self.assertEqual(m.call("advance_time", {"secs": 0}, OTHER), "ERR_INVALID_TIME")
        self.assertIsNone(m.call("advance_time", {"secs": 2 ** 64 - 1}, OTHER))
        self.assertEqual(m.call("advance_time", {"secs": 1}, OTHER), "ERR_ARITHMETIC")


class N2(unittest.TestCase):
    def setUp(self):
        m = self.m = load("gate_n2.crust", {"arbiter_id": ARB})
        assert m.call("fund", {"amount": 1000}, PAYER) is None
        assert m.call("register", {"key": KEY}, A) is None
        assert m.call("set_payee_key", {"key": KEY, "payee": WA}, A) is None

    def open(self):
        return self.m.call("open_deal", {"deal_id": 10, "key": KEY, "amount": 100, "deadline": 600}, PAYER)

    def test_registry_rules(self):
        m = self.m
        self.assertEqual(m.call("register", {"key": KEY}, B), "ERR_ALREADY_REGISTERED")
        self.assertEqual(m.call("set_owner", {"key": 77, "new_owner": B}, A), "ERR_NOT_REGISTERED")
        self.assertEqual(m.call("set_owner", {"key": KEY, "new_owner": B}, OTHER), "ERR_UNAUTHORIZED_CALLER")
        self.assertEqual(m.call("set_owner", {"key": KEY, "new_owner": 0}, A), "ERR_ZERO_ID")
        self.assertEqual(m.call("open_deal", {"deal_id": 10, "key": 77, "amount": 1, "deadline": 9}, PAYER),
                         "ERR_NOT_REGISTERED")

    def test_payee_fixed_at_open(self):
        m = self.m
        self.assertIsNone(self.open())
        self.assertIsNone(m.call("set_owner", {"key": KEY, "new_owner": B}, A))
        self.assertIsNone(m.call("set_controller", {"key": KEY, "new_controller": B}, B))
        self.assertIsNone(m.call("set_payee_key", {"key": KEY, "payee": WB}, B))
        self.assertIsNone(approve(m))
        self.assertEqual(m.call("release", {"deal_id": 10, "to": WB}, OTHER), "ERR_WRONG_PAYEE")
        self.assertIsNone(m.call("release", {"deal_id": 10, "to": WA}, OTHER))

    def test_mismatch_blocks_open(self):
        m = self.m
        self.assertIsNone(m.call("set_owner", {"key": KEY, "new_owner": B}, A))
        self.assertEqual(self.open(), "ERR_ROLE_MISMATCH")
        self.assertEqual(m.call("set_payee_key", {"key": KEY, "payee": WB}, B), "ERR_ROLE_MISMATCH")
        self.assertIsNone(m.call("set_controller", {"key": KEY, "new_controller": B}, B))
        self.assertIsNone(self.open())
        self.assertEqual(m.read("deals", 10)["payee"], WA)
        m.call("register", {"key": 8}, A)
        self.assertEqual(m.call("open_deal", {"deal_id": 11, "key": 8, "amount": 1, "deadline": 9}, PAYER),
                         "ERR_UNSET_PAYEE")


class N3(unittest.TestCase):
    def test_binding_and_replay(self):
        m = load("attest_n3.crust", {"arbiter_id": ARB, "chain_id": 7, "contract_id": 99})
        m.call("fund", {"amount": 1000}, PAYER)
        open_deal(m)
        for field, bad, err in (("att_deal_id", 11, "ERR_DEAL_MISMATCH"),
                                ("att_chain_id", 8, "ERR_CHAIN_MISMATCH"),
                                ("att_contract", 98, "ERR_CONTRACT_MISMATCH")):
            self.assertEqual(approve(m, **{field: bad}), err)
        self.assertIsNone(approve(m))
        self.assertTrue(m.read("used", 10))
        self.assertEqual(approve(m), "ERR_ATTESTATION_REPLAYED")


BAD = {
    "two different key": "map b: id -> u64; action act(x: id, y: id) { b[x] = b[y]; }",
    "assigns earlier": "record R { f: id } map m: id -> R; map b: id -> u64; "
                       "action act(x: id) { m[x].f = caller; b[m[x].f] = 1; }",
    "through one of its fields": "record R { f: u64 } map m: id -> R; map n: id -> R; "
                                 "action act(x: id) { n[x] = m[x]; }",
    "reserved by a code generation target": "state seconds: u64; action act() { seconds = 1; }",
    "'open' is reserved by a code generation": "state s: u64; action open() { s = 1; }",
    "type mismatch": "state s: u64; action act() { s = true; }",
    "undeclared error": "state s: u64; action act() { require s == 0 else NOPE; }",
    "every field exactly": "record R { f: u64, g: u64 } map m: id -> R; "
                           "action act(x: id) { m[x] = R { f: 1 }; }",
    "caller is not available in init": "state o: id; init() { o = caller; } "
                                       "action act() { o = ZERO_ID; }",
}


class Checker(unittest.TestCase):
    def test_rejects(self):
        for reason, body in BAD.items():
            with self.subTest(reason), self.assertRaisesRegex(CompileError, reason):
                load_contract("contract T { error E; " + body + " }")

    def test_minimal_ok(self):
        load_contract("contract T { error E; state s: u64; action act() { s = s + 1; } }")


class CliTests(unittest.TestCase):
    def test_contract_ir_target(self):
        import json
        import subprocess
        import sys
        import tempfile
        root = pathlib.Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "n1.json"
            src = root / "tests" / "contract" / "escrow_n1.crust"
            p = subprocess.run([sys.executable, "-B", "-m", "compiler", "compile", str(src),
                                "--target", "contract-ir", "--out", str(out)],
                               cwd=root, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["schema"], "crust/contract-ir/v1")


if __name__ == "__main__":
    unittest.main()
