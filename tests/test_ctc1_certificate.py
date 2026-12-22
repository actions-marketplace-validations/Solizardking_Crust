"""Exact-hash recognizer and generated-byte tests; not a Lean replay."""
import re
import struct
import unittest
from pathlib import Path

from compiler.sbpf_token import compile_token
from native.certify_ctc1 import certificate_request, ELF_SHA256, SOURCE_SHA256

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "stdlib/token.crust").read_bytes()
ELF = compile_token(SOURCE.decode())


class Ctc1CertificateTests(unittest.TestCase):
    def test_request_embeds_exact_bytes(self):
        lean, r = certificate_request(SOURCE, ELF)
        self.assertEqual((r["elf_sha256"], r["source_sha256"]), (ELF_SHA256, SOURCE_SHA256))
        self.assertFalse(r["kernel_checked"])
        body = re.search(r"def artifactBytes : List Nat := \[(.*?)\]", lean, re.S).group(1)
        self.assertEqual(bytes(map(int, re.findall(r"\d+", body))), ELF)
        for name in ("exact_bytes", "artifact_spec"):
            self.assertIn(f"theorem {name}", lean)

    def test_every_single_byte_mutation_rejected(self):
        for i in range(len(ELF)):
            altered = bytearray(ELF)
            altered[i] ^= 1
            with self.assertRaises(ValueError):
                certificate_request(SOURCE, bytes(altered))
        for data in (ELF[:-1], ELF + b"\0"):
            with self.assertRaises(ValueError):
                certificate_request(SOURCE, data)
        with self.assertRaises(ValueError):
            certificate_request(SOURCE + b"\n", ELF)

    def test_lean_table_matches_binary(self):
        """Independent of Lean: the table in Ctc1ByteModel.lean decodes the same 95 rows."""
        model = (ROOT / "native/Ctc1ByteModel.lean").read_text()
        arms = re.findall(r"\| (\d+) => some \(\.(\w+)((?: \d+)*)\)", model)
        self.assertEqual([int(pc) for pc, *_ in arms], list(range(95)))
        enc = {"load64": lambda d, o: (0x79, d, 1, o, 0), "load8": lambda d, o: (0x71, d, 1, o, 0),
               "movImm": lambda d, v: (0xb7, d, 0, 0, v), "addImm": lambda d, v: (0x07, d, 0, 0, v),
               "addReg": lambda d, s: (0x0f, d, s, 0, 0), "subReg": lambda d, s: (0x1f, d, s, 0, 0),
               "jneImm": lambda d, i, k: (0x55, d, 0, k, i), "jeqImm": lambda d, i, k: (0x15, d, 0, k, i),
               "jneReg": lambda d, s, k: (0x5d, d, s, k, 0), "jltReg": lambda d, s, k: (0xad, d, s, k, 0),
               "store64": lambda o, s: (0x7b, 1, s, o, 0), "exit": lambda: (0x95, 0, 0, 0, 0)}
        text = b""
        for _, kind, args in arms:
            c, d, s, o, i = enc[kind](*map(int, args.split()))
            text += struct.pack("<BBhi", c, d | (s << 4), o, i)
        self.assertEqual(text, ELF[120:])


if __name__ == "__main__":
    unittest.main()
