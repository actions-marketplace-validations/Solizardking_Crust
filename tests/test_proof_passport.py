import json
import unittest
from verify.proof_passport import digest,make_passport

class PassportTest(unittest.TestCase):
    def fixture(self):
        source,elf=b'fictional source',b'fictional artifact'
        row={'schema':'crust/program-proof/v1','source_sha256':digest(source),'elf_sha256':digest(elf),'elf_bytes':len(elf),'bytes':{'status':'proved'},'rules':[{'status':'proved'},{'status':'unknown'}],'toolchain':{'z3':'fictional'},'limits':['fictional example'],'network':'devnet'}
        return source,elf,json.dumps(row).encode()
    def test_metadata_does_not_claim_proof(self):
        args=self.fixture(); v=make_passport(*args)
        self.assertEqual(v['recorded_rule_statuses'],['proved','unknown'])
        self.assertEqual(v['independent_replay'],'not_run')
        self.assertFalse(v['proof_verified_by_passport'])
        self.assertEqual(v,make_passport(*args))
    def test_identity_mismatch(self):
        source,elf,receipt=self.fixture()
        with self.assertRaises(ValueError): make_passport(source,elf+b'x',receipt)
        with self.assertRaises(ValueError): make_passport(source+b'x',elf,receipt)
    def test_missing_receipt(self):
        with self.assertRaises(ValueError): make_passport(b'',b'',b'{}')

if __name__=='__main__':unittest.main()
