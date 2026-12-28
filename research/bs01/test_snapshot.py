import json
import random
import unittest
from dataclasses import replace
from pathlib import Path

from compiler.interp import CrustTrap
from .decoder import check_fixture, decode, native
from .replay import A, B, CASES, MAX, compiled, encode, report


class SnapshotTests(unittest.TestCase):
    def test_receipt(self):
        expected = Path(__file__).with_name("receipt.json").read_text(encoding="utf-8")
        self.assertEqual(report(), json.loads(expected))

    def test_literal_layout(self):
        # Independent of struct.pack. Distinct raw indices expose swapped fields.
        raw = bytes.fromhex(
            "0807060504030201 2b00000000000000 0200 0102 0304 0506 "
            "1e00000000000000 0d00000000000000"
        ) + B + A + bytes(3)
        for run in (native, compiled()):
            x = decode(raw, run)
            self.assertEqual(x.epoch, 0x0102030405060708)
            self.assertEqual(x.total_stake, 43)
            self.assertEqual((x.supermajority_index, x.ag_slow_index, x.ag_fast_index),
                             (0x201, 0x403, 0x605))
            self.assertEqual((x.stakes, x.addresses, x.padding), ((30, 13), (B, A), 3))
            self.assertEqual(encode(x), raw)

    def test_short_buffers(self):
        raw = encode(CASES["descending"])
        for size in range(len(raw)):
            with self.assertRaisesRegex(ValueError, "short"):
                decode(raw[:size])
        with self.assertRaisesRegex(ValueError, "short array"):
            decode(raw[:16] + b"\xff\xff" + raw[18:])

    def test_padding(self):
        raw = encode(CASES["padded"])
        for i in range(1, 20):
            with self.assertRaisesRegex(ValueError, "padding"):
                decode(raw[:len(raw)-i] + b"\x01" + bytes(i-1))

    def test_semantics_are_separate(self):
        x = CASES["padded"]
        for change in [dict(stakes=(20, 80)), dict(stakes=(50, 50)),
                       dict(addresses=(A, A)), dict(total_stake=99), dict(stakes=(100, 0))]:
            parsed = decode(encode(replace(x, **change)))
            with self.assertRaises(ValueError):
                check_fixture(parsed)
        with self.assertRaises(ValueError):
            check_fixture(decode(encode(replace(CASES["skipped"], epoch=1))))

    def test_boundaries(self):
        self.assertEqual(native("used_bytes", 65535), 2621424)
        self.assertEqual(native("address_offset", 65535, 65534), 2621392)
        for fn, args in [("le16", (256, 1)), ("used_bytes", (65536,)),
                         ("address_offset", (1, 1)), ("stake_offset", (0, 0))]:
            with self.assertRaises(CrustTrap):
                native(fn, *args)
        with self.assertRaises(TypeError):
            decode(bytearray(24))

    def test_max_count_compiled(self):
        n = 65535
        raw = bytes(16) + b"\xff\xff" + bytes(6) + random.Random(1).randbytes(40*n)
        x = decode(raw, compiled())
        self.assertEqual(len(x.stakes), n)
        self.assertEqual(x.addresses[-1], raw[-32:])
        self.assertEqual(encode(x), raw)

    def test_differential(self):
        rng = random.Random(949)
        backend = compiled()
        for value in [0, 1, MAX] + [rng.getrandbits(64) for _ in range(128)]:
            raw = value.to_bytes(8, "little")
            for run in (native, backend):
                self.assertEqual(run("le64", *raw), value)
        for n in (0, 1, 7, 255, 256, 257):
            raw = bytes(16) + n.to_bytes(2, "little") + bytes(6) + rng.randbytes(40*n)
            self.assertEqual(encode(decode(raw)), raw)
            self.assertEqual(decode(raw), decode(raw, backend))
