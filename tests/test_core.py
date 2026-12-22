from dataclasses import replace
from pathlib import Path
import unittest
from core import (Amount,Evidence,Policy,PROFILES,Quote,State,Target,
                  evaluate,lower,recheck,step,validate_fixture)

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.p,self.target=lower((Path(__file__).resolve().parents[1] / "unlock.crust").read_text())
        self.q=Quote("request:1","recipient:1")
        self.e=Evidence(self.target,"receipt:1",self.q.request,self.q.recipient,
                        "sol",self.p.amount,"finalized")

    def test_lower_and_determinism(self):
        self.assertEqual(self.p,Policy("unlock",Amount(1_000_000)))
        self.assertEqual(evaluate(self.p,self.target,self.q,self.e),
                         evaluate(self.p,self.target,self.q,self.e))
        state,r=evaluate(self.p,self.target,self.q,self.e)
        self.assertEqual(r["verdict"],"accepted")
        self.assertEqual(r["kernel_proof"],"not_attached")
        self.assertNotEqual(r["pre_state_sha256"],r["post_state_sha256"])
        self.assertEqual(step(self.p,self.target,self.q,self.e,state),(state,"already_consumed"))

    def test_receipt_recheck(self):
        _,r=evaluate(self.p,self.target,self.q,self.e)
        self.assertTrue(recheck(r,self.p,self.target,self.q,self.e))
        self.assertFalse(recheck(dict(r,kernel_proof="accepted"),self.p,self.target,self.q,self.e))
        self.assertFalse(recheck(r,self.p,self.target,self.q,replace(self.e,receipt_id="other")))

    def test_quote_and_finality_rejections(self):
        for e in (replace(self.e,request="request:2"),replace(self.e,recipient="recipient:2"),
                  replace(self.e,amount=Amount(200)),replace(self.e,evidence_kind="pending"),
                  replace(self.e,asset="eth")):
            with self.subTest(e=e):
                state,r=evaluate(self.p,self.target,self.q,e)
                self.assertEqual(state,State())
                self.assertNotEqual(r["verdict"],"accepted")

    def test_four_chain_interface(self):
        for target,profile in PROFILES.items():
            e=replace(self.e,target=target,asset=profile.asset,evidence_kind=profile.evidence)
            self.assertTrue(validate_fixture(target,e))
            other=Target.BTC if target is Target.EDGE else Target.EDGE
            self.assertFalse(validate_fixture(other,e))
            self.assertEqual(step(self.p,target,self.q,e)[1],
                             "accepted" if target is Target.EDGE else "interface_only")
            with self.assertRaises(NotImplementedError):
                step(self.p,target,self.q,e,mode="live")

    def test_amount_types(self):
        for invalid in (True,0,-1,2**64,1.5):
            with self.assertRaises(ValueError): Amount(invalid)

if __name__=="__main__":
    unittest.main()
