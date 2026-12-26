# SPDX-License-Identifier: Apache-2.0
"""Reproduce everything with one command:

    python3 -m unittest -v test_piggy_decoder

Standard library only, offline, synthetic data only.
"""
import hashlib
import json
import unittest
from pathlib import Path

from piggy_decoder import (
    ACCOUNT_SIZE, DISCRIMINATOR, U64_MAX, InvariantViolation, PiggyAccount,
    PiggyDecodeError, WrongDiscriminator, WrongLength, decode, decode_hex,
    encode,
)

FIXTURES = json.loads(
    (Path(__file__).parent / "fixtures.json").read_text(encoding="utf-8"))
ERRORS = {"WrongLength": WrongLength,
          "WrongDiscriminator": WrongDiscriminator,
          "InvariantViolation": InvariantViolation}


class LayoutTest(unittest.TestCase):
    def test_discriminator_is_anchor_style_account_tag(self):
        self.assertEqual(
            DISCRIMINATOR,
            hashlib.sha256(b"account:Piggy").digest()[:8])
        self.assertEqual(DISCRIMINATOR.hex(), "b8a4f829f21a2897")
        self.assertEqual(ACCOUNT_SIZE, 24)


class FixtureTest(unittest.TestCase):
    def test_valid_fixtures_decode_and_round_trip(self):
        for fx in FIXTURES["valid"]:
            with self.subTest(fixture=fx["name"]):
                raw = bytes.fromhex(fx["hex"])
                self.assertEqual(len(raw), 24)
                self.assertEqual(hashlib.sha256(raw).hexdigest(), fx["sha256"])
                account = decode(raw)
                self.assertEqual(account,
                                 PiggyAccount(cap=fx["cap"], saved=fx["saved"]))
                self.assertEqual(encode(fx["cap"], fx["saved"]), raw)
                self.assertEqual(decode_hex(fx["hex"]), account)
                self.assertEqual(decode_hex("0x" + fx["hex"].upper()), account)

    def test_known_good_fixtures_match_sdk_receipt_hashes(self):
        # The byte strings below are not trusted from this package: their
        # SHA-256 must equal the data_sha256 the SDK/LiteSVM run recorded
        # in PR #556 receipt.json for its live account bytes.
        checked = 0
        for fx in FIXTURES["valid"]:
            if "receipt_data_sha256" in fx:
                checked += 1
                self.assertEqual(
                    hashlib.sha256(bytes.fromhex(fx["hex"])).hexdigest(),
                    fx["receipt_data_sha256"], fx["name"])
        self.assertEqual(checked, 2)

    def test_invalid_fixtures_refused_with_typed_errors(self):
        for fx in FIXTURES["invalid"]:
            with self.subTest(fixture=fx["name"]):
                with self.assertRaises(ERRORS[fx["error"]]):
                    decode(bytes.fromhex(fx["hex"]))


class RefusalTest(unittest.TestCase):
    def test_non_bytes_refused(self):
        for bad in ("b8a4", 24, None, [0] * 24, {"cap": 1}):
            with self.assertRaises(PiggyDecodeError):
                decode(bad)  # type: ignore[arg-type]

    def test_bytearray_and_memoryview_accepted(self):
        raw = encode(100, 60)
        self.assertEqual(decode(bytearray(raw)), PiggyAccount(100, 60))
        self.assertEqual(decode(memoryview(raw)), PiggyAccount(100, 60))

    def test_invariant_check_can_match_sdk_behaviour(self):
        raw = DISCRIMINATOR + (100).to_bytes(8, "little") \
            + (101).to_bytes(8, "little")
        with self.assertRaises(InvariantViolation):
            decode(raw)
        # The existing SDK decoder returns these fields unchecked.
        self.assertEqual(decode(raw, check_invariant=False),
                         PiggyAccount(cap=100, saved=101))

    def test_hex_refusals(self):
        for bad in ("", "zz" * 24, "b8 a4" + "00" * 22, "ab" * 23, "ab" * 25):
            with self.assertRaises(PiggyDecodeError):
                decode_hex(bad)

    def test_encode_refusals(self):
        for cap, saved in ((-1, 0), (U64_MAX + 1, 0), (100, 101),
                           (True, 0), (100, False), (1.5, 0), ("100", 0)):
            with self.assertRaises(PiggyDecodeError):
                encode(cap, saved)  # type: ignore[arg-type]


class DerivedFieldTest(unittest.TestCase):
    def test_remaining_and_is_full(self):
        self.assertEqual(PiggyAccount(100, 60).remaining, 40)
        self.assertFalse(PiggyAccount(100, 60).is_full)
        self.assertTrue(PiggyAccount(100, 100).is_full)
        self.assertTrue(PiggyAccount(0, 0).is_full)


if __name__ == "__main__":
    unittest.main()
