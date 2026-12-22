"""Exact-hash recognizer and generated-byte tests; not a Lean replay."""
import re
import struct
import unittest
from pathlib import Path
from compiler.sbpf_anton import compile_anton
from native.certify_anton import certificate_request, ELF_SHA256, SOURCE_SHA256

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "native/examples/anton_trade.crust").read_bytes()
ELF = compile_anton(SOURCE.decode())


class AntonCertificateTests(unittest.TestCase):
    def test_request_and_embedded_bytes(self):
        lean, r = certificate_request(SOURCE, ELF)
        self.assertEqual(r["elf_sha256"], ELF_SHA256)
        self.assertEqual(r["source_sha256"], SOURCE_SHA256)
        self.assertFalse(r["kernel_checked"])
        body = re.search(r"def artifactBytes : List Nat := \[(.*?)\]", lean, re.S).group(1)
        self.assertEqual(bytes(map(int, re.findall(r"\d+", body))), ELF)
        self.assertIn("theorem exact_bytes", lean)
        self.assertIn("theorem artifact_accepts_iff", lean)

    def test_every_single_byte_mutation_rejected(self):
        for i in range(len(ELF)):
            altered = bytearray(ELF)
            altered[i] ^= 1
            with self.assertRaises(ValueError):
                certificate_request(SOURCE, bytes(altered))
        for data in (ELF[:-1], ELF+b"\0"):
            with self.assertRaises(ValueError):
                certificate_request(SOURCE, data)
        with self.assertRaises(ValueError):
            certificate_request(SOURCE+b"\n", ELF)

    def test_lean_instruction_table_matches_binary(self):
        model = (ROOT / "native/AntonByteModel.lean").read_text()
        expected = []
        kinds = {"load64": (0x79, 2), "movImm": (0xb7, 2),
                 "jneImm": (0x55, 3), "jeqImm": (0x15, 3),
                 "jneReg": (0x5d, 3), "jltReg": (0xad, 3),
                 "subReg": (0x1f, 2)}
        for line in model.splitlines():
            m = re.match(r"\s*\| (\d+) => some \(\.(\w+) ([\d ]+)\)$", line)
            if m:
                pc, kind, vals = m.groups()
                self.assertEqual(int(pc), len(expected))
                op, count = kinds[kind]
                values = list(map(int, vals.split()))
                self.assertEqual(len(values), count)
                d, second = values[:2]
                rest = values[2:]
                if kind == "load64": src, off, imm = 1, second, 0
                elif kind == "movImm": src, off, imm = 0, 0, second
                elif kind in ("jneImm", "jeqImm"): src, off, imm = 0, rest[0], second
                elif kind in ("jneReg", "jltReg"): src, off, imm = second, rest[0], 0
                else: src, off, imm = second, 0, 0
                expected.append((op, d | (src << 4), off, imm))
            elif re.match(r"\s*\| 32 => some \.exit$", line):
                self.assertEqual(len(expected), 32)
                expected.append((0x95, 0, 0, 0))
        self.assertEqual(len(expected), 33)
        self.assertEqual(expected, list(struct.iter_unpack("<BBhi", ELF[120:])))


if __name__ == "__main__":
    unittest.main()
