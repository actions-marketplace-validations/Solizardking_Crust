"""Check the replay client's commitment handling without a public RPC."""
import unittest
from unittest.mock import Mock, patch

try:
    from solders.hash import Hash
    from native.agave_lifecycle import Loopback
except ModuleNotFoundError as exc:
    if exc.name != "solders": raise
    Loopback = None

@unittest.skipIf(Loopback is None, "requires pinned Solders")
class AgaveLifecycleTest(unittest.TestCase):
    def test_new_blockhash_comes_from_confirmed_bank(self):
        vm = Loopback(18899)
        vm.call = Mock(return_value={"value": {"blockhash": str(Hash.default())}})
        vm.expire_blockhash()
        self.assertEqual(vm.latest_blockhash(), Hash.default())
        vm.call.assert_called_once_with("getLatestBlockhash", {"commitment": "confirmed"})

    @patch("native.agave_lifecycle.time.sleep")
    def test_confirmed_does_not_finish_and_finalized_error_is_preserved(self, _sleep):
        vm = Loopback(18899)
        vm.call = Mock(side_effect=[
            "sig", {"value": [None]},
            {"value": [{"confirmationStatus": "confirmed", "slot": 40, "err": None}]},
            {"value": [{"confirmationStatus": "finalized", "slot": 40,
                        "err": {"InstructionError": [1, {"Custom": 1}]}}]},
        ])
        class Tx:
            signatures = ["sig"]
            def __bytes__(self): return b"local"
        result = vm.send_transaction(Tx())
        self.assertEqual(result["confirmationStatus"], "finalized")
        self.assertEqual(result["err"], {"InstructionError": [1, {"Custom": 1}]})
        self.assertEqual(len(vm.signatures), 1)
        self.assertEqual(vm.call.call_count, 4)
