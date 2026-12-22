"""ABI lockstep checks for the CTC1 Rust preview. Does not run LiteSVM."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ABI = json.loads((ROOT / "sdk/ctc1/abi.json").read_text(encoding="utf-8"))
RUST_ABI = (ROOT / "sdk/ctc1-rs/client/src/abi.rs").read_text(encoding="utf-8")


class Ctc1RustAbiTests(unittest.TestCase):
    def test_rust_constants_match_typescript_abi(self):
        self.assertEqual(ABI["accountData"]["bytes"], 96)
        self.assertEqual(ABI["transfer"]["bytes"], 24)
        self.assertIn("CELL_LEN: usize = 96", RUST_ABI)
        self.assertIn("IX_LEN: usize = 24", RUST_ABI)
        self.assertIn('MAGIC: &[u8; 4] = b"CTC1"', RUST_ABI)
        self.assertIn("REJECT_CUSTOM_CODE: u32 = 1", RUST_ABI)
        self.assertEqual(ABI["accountData"]["fields"][2]["offset"], 72)
        self.assertIn("BALANCE_OFFSET: usize = 72", RUST_ABI)
        self.assertEqual(
            [account["name"] for account in ABI["transfer"]["accounts"]],
            ["source", "destination"],
        )


if __name__ == "__main__":
    unittest.main()
