import unittest
from studio import toolchain
class FarmPreviewTests(unittest.TestCase):
    def test_catalog_and_scope(self):
        self.assertEqual(toolchain.call_tool("crust_farm_discover",{})["mode"],"documentation_only")
        self.assertEqual(toolchain.call_tool("crust_farm_permissions",{"provider":"raydium"})["onchain_status"],"not_checked")
        self.assertEqual(toolchain.call_tool("crust_farm_evidence",{"provider":"raydium"})["farm_proof"],"not_established")
    def test_synthetic_position(self):
        def run(p,n,o):
            return toolchain.call_tool("crust_farm_simulate",{"position":p,"amount":n,"operation":o})
        self.assertEqual(run("100","30","deposit")["position_after"],"130")
        self.assertEqual(run("100","30","withdraw")["position_after"],"70")
        self.assertEqual(run("100","101","withdraw")["position_after"],"100")
        self.assertEqual(run(str(2**64-1),"1","deposit")["status"],"refused")
        for x in ("-1","01","1.0","18446744073709551616",1):
            with self.assertRaises(ValueError): run("100",x,"deposit")
    def test_unexpected_fields(self):
        with self.assertRaises(ValueError):
            toolchain.call_tool("crust_farm_discover",{"rpc_url":"https://example.com"})
