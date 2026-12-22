import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from alpha.engine import Run, decode, digest, encode, produce, verify_chain, verify_segment, zero


class AlphaTests(unittest.TestCase):
    def setUp(self):
        self.r = Run.from_object({"rate_q10":64,"rows":[[0,1],[1,3],[2,5],[3,7]]})
        self.z = encode(self.r, zero(self.r))

    def test_cross_process_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            src = p / "dataset.json"
            src.write_text(json.dumps({"rate_q10":64,"rows":[[0,1],[1,3],[2,5],[3,7]]}))
            base = [sys.executable, "-m", "alpha", str(src)]
            first, next_, all_ = [p / x for x in ("first","next","all")]
            subprocess.run(base+["train","--steps","30","--out-dir",str(first)], check=True, capture_output=True)
            seg = ["--segment", str(first/"checkpoint.bin"), str(first/"receipt.json")]
            subprocess.run(base+seg+["train","--steps","50","--out-dir",str(next_)], check=True, capture_output=True)
            subprocess.run(base+["train","--steps","80","--out-dir",str(all_)], check=True, capture_output=True)
            self.assertEqual((next_/"checkpoint.bin").read_bytes(), (all_/"checkpoint.bin").read_bytes())
            raw = bytearray((first/"checkpoint.bin").read_bytes())
            raw[-1] ^= 1
            (first/"checkpoint.bin").write_bytes(raw)
            failed = subprocess.run(base+seg+["train","--steps","1","--out-dir",str(p/"bad")], capture_output=True)
            self.assertEqual(failed.returncode, 2)
            self.assertFalse((p/"bad").exists())

    def test_fit_and_round_trip(self):
        raw, report = produce(self.r, self.z, 80)
        n, (slope, bias) = decode(self.r, verify_chain(self.r, [(raw,report)]))
        self.assertEqual(n, 80)
        self.assertEqual(digest(raw), "7e5d6bd44f72cd0237272b09e4b594cc96cfc52c07157d65489b5a5d697033e0")
        self.assertLess(abs(slope-2048), 180)
        self.assertLess(abs(bias-1024), 180)
        self.assertEqual(encode(self.r, decode(self.r, raw)), raw)

    def test_rehashed_checkpoint_and_transcript_still_rejected(self):
        raw, report = produce(self.r, self.z, 20)
        step, ws = decode(self.r, raw)
        forged = encode(self.r, (step, (ws[0]+1,ws[1])))
        report["trace"][-1][0] += 1
        report["result"] = digest(forged)
        with self.assertRaisesRegex(ValueError, "trace mismatch"):
            verify_segment(self.r, self.z, forged, report)

    def test_order_and_parent_are_pinned(self):
        a, ar = produce(self.r, self.z, 3)
        b, br = produce(self.r, a, 4)
        with self.assertRaises(ValueError):
            verify_chain(self.r, [(b,br),(a,ar)])
        bad = Run.from_object({"rate_q10":64,"rows":[[1,3],[0,1],[2,5],[3,7]]})
        with self.assertRaises(ValueError):
            verify_chain(bad, [(a,ar)])
        report = copy.deepcopy(ar)
        report["trace"][0][0] = False
        with self.assertRaises(ValueError):
            verify_chain(self.r, [(a,report)])

    def test_overflow_rejected(self):
        r = Run.from_object({"rate_q10":1,"rows":[[0,1<<60]]})
        with self.assertRaisesRegex(ValueError, "signed 64"):
            produce(r,encode(r,zero(r)),1)

    def test_all_column_tiles_and_ordered_overflow(self):
        from alpha.engine import ordered_matmul
        left = [[2, -4, 8], [-1, 3, 2]]
        right = [[(i+j)%15-7 for j in range(33)] for i in range(3)]
        expected = [[sum(a*b for a,b in zip(row, col)) for col in zip(*right)] for row in left]
        for lanes in range(1,17):
            self.assertEqual(ordered_matmul(left,right,tile=lanes), expected)
        # Final sum fits, but the prescribed intermediate does not.
        with self.assertRaises(ValueError):
            ordered_matmul([[(1<<63)-1,1,-1]],[[1],[1],[1]])
