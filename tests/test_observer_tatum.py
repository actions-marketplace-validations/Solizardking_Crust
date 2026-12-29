"""Offline ordinary gateway request configuration checks with a fictional key."""
import unittest
from unittest import mock
from io import BytesIO
from research.observer import observer as o

class TatumObserverTest(unittest.TestCase):
    def test_official_devnet_read_request(self):
        rpc=o.Rpc(o.TATUM_DEVNET_RPC, rate=1, tatum_key="fictional-test-key")
        self.assertNotIn("fictional-test-key",rpc.name)
        with mock.patch.object(rpc.opener,"open",return_value=BytesIO(b'{"jsonrpc":"2.0","result":123}')) as send:
            self.assertEqual(rpc("getSlot",{"commitment":"finalized"}),123)
            request=send.call_args.args[0]
            self.assertEqual(request.full_url,o.TATUM_DEVNET_RPC)
            self.assertEqual(request.get_header("X-api-key"),"fictional-test-key")

if __name__=="__main__":
    unittest.main()
