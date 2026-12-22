import itertools
import random
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from compiler import interp
from compiler.codegen_py import generate_python
from compiler.typecheck import check_module
import crust_token as ct
import pq_shield

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False

MAX = ct.MAX
REALM, A, B, C, M = (bytes([x])*32 for x in range(1, 6))


class LayoutTests(unittest.TestCase):
    def test_fixed_width(self):
        cell = ct.Cell(M, A, 100, 2, 1, ct.HYBRID)
        raw = cell.encode()
        self.assertEqual(len(raw), 96)
        self.assertEqual(raw[:8], b"CTC1\x01\0\0\0")
        self.assertEqual(ct.Cell.decode(raw), cell)
        req = ct.Transfer(REALM, A, B, M, 30, 2, 1, ct.HYBRID)
        self.assertEqual(len(req.encode()), 160)
        self.assertEqual(ct.Transfer.decode(req.encode()), req)
        self.assertEqual(ct.layout_report()["cell_bytes_saved"], 69)

    def test_noncanonical_frames(self):
        for cls, raw in (
            (ct.Cell, ct.Cell(M, A, 1, 0, 1, ct.CLASSICAL).encode()),
            (ct.Transfer, ct.Transfer(REALM, A, B, M, 1, 0, 1, ct.CLASSICAL).encode()),
        ):
            variants = [raw[:i] for i in range(len(raw))]
            variants.extend((raw+b"\0", b"XX"+raw[2:], raw[:4]+b"\x02"+raw[5:],
                             raw[:5]+b"\x01"+raw[6:], bytearray(raw)))
            for v in variants:
                with self.assertRaises(ValueError):
                    cls.decode(v)

    def test_invalid_numbers(self):
        cell = ct.Cell(M, A, 100, 0, 1, ct.CLASSICAL)
        for change in ({"balance": -1}, {"balance": True}, {"balance": MAX+1},
                       {"nonce": MAX+1}, {"epoch": 0}, {"mode": True},
                       {"mint": b""}, {"authority": bytearray(A)}):
            with self.assertRaises(ValueError):
                replace(cell, **change)

    def test_arithmetic_differential(self):
        src = (Path(__file__).resolve().parents[1]/"stdlib"/"token.crust").read_text()
        mod = interp.load_module(src)
        compiled = {}
        exec(compile(generate_python(mod, check_module(mod)), "<trusted token fixture>", "exec"), compiled)
        edge = [0, 1, 2, 30, 100, MAX-1, MAX]
        cases = list(itertools.product(edge, repeat=4))
        rng = random.Random(2026)
        for _ in range(2000):
            b, r, a, n = (rng.randrange(MAX+1) for _ in range(4))
            cases.append((b, r, a, n))
        for b, r, a, n in cases:
            expected = 0 < a <= b and r+a <= MAX and n < MAX
            self.assertEqual(interp.call(mod, "transfer_allowed", b,r,a,n), expected)
            self.assertEqual(compiled["transfer_allowed"](b,r,a,n), expected)
            if expected:
                x = interp.call(mod, "debit", b,a)
                y = interp.call(mod, "credit", r,a)
                z = interp.call(mod, "next_nonce", n)
                self.assertEqual((x,y,z), (compiled["debit"](b,a),
                                           compiled["credit"](r,a), compiled["next_nonce"](n)))
                self.assertEqual(x+y, b+r)
                self.assertTrue(0 <= y <= MAX and n < z <= MAX)

    def test_no_untrusted_boolean_authorizes(self):
        cell = ct.Cell(M, A, 100, 0, 1, ct.HYBRID)
        req = ct.Transfer(REALM, A, B, M, 30, 0, 1, ct.HYBRID)
        self.assertIsNone(ct.evaluate({A:cell,B:cell}, req, trusted_realm=REALM,
                                     classical_signature=True, pq_signature=True))


@unittest.skipUnless(HAVE_CRYPTO, "optional pinned crypto provider unavailable")
class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.ed = Ed25519PrivateKey.generate()
        self.pq = MLDSA44PrivateKey.generate()
        self.authority = self.ed.public_key().public_bytes_raw()
        self.source = ct.Cell(M, self.authority, 100, 0, 1, ct.HYBRID)
        self.dest = ct.Cell(M, C, 30, 9, 2, ct.CLASSICAL)
        self.cells = {A:self.source, B:self.dest}
        self.req = ct.Transfer(REALM,A,B,M,30,0,1,ct.HYBRID)
        intent = ct.hybrid_intent(self.req, self.source)
        self.enrollment = pq_shield.Enrollment(intent.target, intent.network,
            intent.role, intent.subject, intent.epoch, intent.suite,
            self.pq.public_key().public_bytes_raw(), self.authority)
        msg = pq_shield.signing_bytes(intent)
        self.sig = self.ed.sign(msg)
        self.pq_sig = self.pq.sign(msg)

    def go(self, req=None, cells=None, **overrides):
        kwargs = dict(trusted_realm=REALM, classical_signature=self.sig,
                      pq_signature=self.pq_sig, trusted_enrollment=self.enrollment)
        kwargs.update(overrides)
        return ct.evaluate(self.cells if cells is None else cells,
                           self.req if req is None else req, **kwargs)

    def test_hybrid_transfer_and_replay(self):
        result = self.go()
        self.assertIsNotNone(result)
        self.assertEqual((result.source_after.balance, result.destination_after.balance), (70,60))
        self.assertEqual(result.source_after.nonce, 1)
        self.assertEqual(result.destination_after, replace(self.dest, balance=60))
        self.assertEqual(self.cells, {A:self.source, B:self.dest})
        self.assertIsNone(self.go(cells={A:result.source_after, B:result.destination_after}))
        # Re-running the original snapshot is allowed; there is no durable store.
        self.assertEqual(result, self.go())

    def test_missing_or_wrong_signatures_rejected(self):
        for kw in ({"classical_signature":None}, {"pq_signature":None},
                   {"classical_signature":b"\0"*64}, {"pq_signature":b"\0"*2420},
                   {"trusted_enrollment":None}, {"trusted_enrollment":replace(self.enrollment, epoch=2)},
                   {"trusted_enrollment":replace(self.enrollment, role="administration")},
                   {"trusted_enrollment":replace(self.enrollment, pq_public_key=MLDSA44PrivateKey.generate().public_key().public_bytes_raw())}):
            with self.subTest(fields=list(kw)):
                self.assertIsNone(self.go(**kw))

    def test_changed_intents_rejected(self):
        variants = [
            replace(self.req, amount=31),
            replace(self.req, destination=C),
            replace(self.req, source=B, destination=A),
            replace(self.req, realm=C),
            replace(self.req, mint=C),
            replace(self.req, nonce=1),
            replace(self.req, epoch=2),
            replace(self.req, mode=ct.CLASSICAL),
            replace(self.req, source=B, destination=B),
        ]
        for req in variants:
            with self.subTest(req=req):
                self.assertIsNone(self.go(req, cells={**self.cells, C:self.dest}))
        # Even with consistent altered realm and ledger, prior signature cannot be used.
        self.assertIsNone(self.go(replace(self.req, realm=C), trusted_realm=C))

    def test_boundary_refusals(self):
        for cells, req in (
            ({A:replace(self.source, balance=29),B:self.dest}, self.req),
            ({A:self.source,B:replace(self.dest,balance=MAX)}, self.req),
            ({A:replace(self.source,nonce=MAX),B:self.dest}, replace(self.req,nonce=MAX)),
            ({A:self.source,B:replace(self.dest,mint=C)}, self.req),
            ({A:self.source}, self.req),
            (self.cells, replace(self.req,amount=0)),
        ):
            self.assertIsNone(self.go(req,cells))

    def test_classical_only_explicit(self):
        req = replace(self.req, mode=ct.CLASSICAL)
        sig = self.ed.sign(ct.classical_message(req))
        self.assertIsNone(self.go(req, classical_signature=sig,
                                  pq_signature=None,trusted_enrollment=None))
        cells = {A:replace(self.source,mode=ct.CLASSICAL),B:self.dest}
        self.assertIsNotNone(self.go(req,cells,classical_signature=sig,
                                     pq_signature=None,trusted_enrollment=None))
        self.assertIsNone(self.go(req,cells,classical_signature=sig))
        self.assertIsNone(self.go(req,cells,classical_signature=b"\0"*64,
                                  pq_signature=None,trusted_enrollment=None))

    def test_provider_failure_closed(self):
        with patch("pq_shield.verify_fixture", side_effect=RuntimeError("provider unavailable")):
            self.assertIsNone(self.go())


if __name__ == "__main__":
    unittest.main()
