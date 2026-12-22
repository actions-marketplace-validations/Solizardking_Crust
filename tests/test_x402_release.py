"""The x402 release program: rules, lowering, byte proof, and its limits."""
import hashlib
import json
import struct
import unittest
from pathlib import Path

from compiler.codegen_lean import translate_fn
from compiler.errors import CompileError
from compiler.sbpf_x402_release import compile_x402_release
from compiler.spec import check_spec, parse_spec_source

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chains/demos/x402_release.crust").read_text(encoding="utf-8")
RECEIPT = json.loads((ROOT / "native/receipts/x402-release.json").read_text(encoding="utf-8"))

try:
    import z3  # noqa: F401
    HAVE_Z3 = True
except ImportError:
    HAVE_Z3 = False


class SourceTests(unittest.TestCase):
    def test_binary_and_source_match_the_committed_receipt(self):
        image = compile_x402_release(SOURCE)
        self.assertEqual(hashlib.sha256(image).hexdigest(), RECEIPT["binary"]["sha256"])
        self.assertEqual(hashlib.sha256(SOURCE.encode()).hexdigest(), RECEIPT["source"]["sha256"])
        self.assertEqual(RECEIPT["binary_proof"]["elf_sha256"], RECEIPT["binary"]["sha256"])
        self.assertEqual(RECEIPT["binary_proof"]["source_sha256"], RECEIPT["source"]["sha256"])

    def test_lean_link_contains_the_compiled_rules(self):
        helpers = check_spec(parse_spec_source(SOURCE)).helpers
        lean = (ROOT / "native/X402Release.lean").read_text(encoding="utf-8")
        block = lean.split("-- BEGIN GENERATED\n")[1].split("\n-- END GENERATED")[0]
        self.assertEqual(block, "\n\n".join(translate_fn(fn) for fn in helpers))

    def test_changed_signature_is_rejected(self):
        with self.assertRaises(CompileError):
            compile_x402_release(SOURCE.replace("fn recipientOf(amount: u64, fee: u64)",
                                                "fn recipientOf(amount: u64, cost: u64)"))


@unittest.skipUnless(HAVE_Z3, "z3-solver not installed")
class ByteProofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = compile_x402_release(SOURCE)

    def prove(self, image, source=SOURCE):
        from verify.x402_release import prove
        return prove(image, source, timeout_ms=10_000)

    def test_shipped_bytes_are_proved(self):
        result = self.prove(self.image)
        self.assertEqual(result["status"], "proved", result.get("reason"))
        self.assertGreaterEqual(result["accepting"], 1)
        self.assertEqual(set(result["exit_codes"]),
                         {"0", "1", "6000", "6001", "6002", "6003", "6007", "6009", "6010", "6011"})

    def test_changed_rules_are_not_proved_for_the_same_bytes(self):
        for old, new in (("if nonceUsed { 6003 }", "if nonceUsed { 6000 }"),
                         ("now >= expiresAt", "now > expiresAt"),
                         ("amount * feeBps / 10000", "amount * feeBps / 1000"),
                         ("callerIsSender || callerIsArbiter", "callerIsSender")):
            self.assertIn(old, SOURCE)
            with self.subTest(change=new):
                self.assertEqual(self.prove(self.image, SOURCE.replace(old, new))["status"], "counterexample")

    def test_compiled_changes_are_caught(self):
        """Programs built from weaker rules fail against the real rules."""
        for old, new in (("if nonceUsed { 6003 }", "if false { 6003 }"),
                         ("if !recipientOwnerOk { 6002 }", "if false { 6002 }"),
                         ("amount - fee", "amount")):
            with self.subTest(change=new):
                self.assertNotEqual(self.prove(compile_x402_release(SOURCE.replace(old, new)))["status"], "proved")

    def test_patched_bytes_are_caught(self):
        rows = [struct.unpack_from("<BBhi", self.image, 120 + 8 * k) for k in range((len(self.image) - 120) // 8)]
        released = next(k for k, r in enumerate(rows) if r[0] == 0x72 and r[1] == 6 and r[3] == 1)
        used = next(k for k, r in enumerate(rows) if r[0] == 0x72 and r[1] == 7 and r[3] == 1)
        transfer = next(k for k, r in enumerate(rows) if r[0] == 0x72 and r[1] == 10 and r[3] == 3)
        for name, k, value in (("status", released, 0), ("nonce", used, 0), ("token opcode", transfer, 4)):
            image = bytearray(self.image)
            struct.pack_into("<i", image, 120 + 8 * k + 4, value)
            with self.subTest(patch=name):
                self.assertNotEqual(self.prove(bytes(image))["status"], "proved")

    def test_changed_elf_header_is_refused(self):
        """Same instructions, but the runtime would load or enter them differently."""
        for name, offset, value in (("entry point", 24, (1 << 32) + 8),
                                    ("segment address", 64 + 16, (1 << 32) + 4096),
                                    ("segment file offset", 64 + 8, 112)):
            image = bytearray(self.image)
            struct.pack_into("<Q", image, offset, value)
            with self.subTest(header=name):
                result = self.prove(bytes(image))
                self.assertEqual(result["status"], "unknown")
                self.assertIn("ELF", result["reason"])


if __name__ == "__main__":
    unittest.main()
