"""Unchanged Anchor-client encoding against the draft AMM ELF."""
import unittest

from native.draft_amm_anchor_client import client_discriminators
import native.draft_amm_reference as ref


class ClientTags(unittest.TestCase):
    def test_tags_come_from_anchor_names(self):
        tags = client_discriminators()
        self.assertEqual(tags["init"], ref.INIT)
        self.assertEqual(tags["swap_x_for_y"], ref.SWAP_X_FOR_Y)
        self.assertEqual(tags["swap_y_for_x"], ref.SWAP_Y_FOR_X)
        self.assertEqual(tags["pool_header"], ref.POOL_HEADER)


class Replay(unittest.TestCase):
    def test_unchanged_client_controls_and_100_swaps(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders not installed")
        from native.draft_amm_anchor_client import run_anchor_client_replay
        receipt, failures = run_anchor_client_replay()
        self.assertEqual(failures, [], "; ".join(failures))
        self.assertTrue(receipt["all_pass"])
        self.assertEqual(receipt["controls_pass"], 7)
        self.assertEqual(receipt["swaps_pass"], 100)
        self.assertTrue(receipt["unknown_discriminator_refused"])
        self.assertFalse(receipt["independent_harness"]["rerun_in_this_module"])
        self.assertGreater(receipt["swap_cu"]["mean"], 0)


if __name__ == "__main__":
    unittest.main()
