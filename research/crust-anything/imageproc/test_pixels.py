"""Synthetic source mutations demonstrate which semantics flow into the target."""
import unittest

from compiler.interp import CrustTrap, call, load_module
from pixels import MODES, translate


FOLD = """pub fn min_shift(v: u8) -> u8 {
    let mut best = v;
    for j in 1..2 { best = cmp::min(best, v.rotate_right(j)); }
    best
}"""
COUNT = "pub fn count_transitions(v: u8) -> u32 { (v ^ v.rotate_right(1)).count_ones() }"
WRAPPER = """pub fn threshold(im: &GrayImage, c: u8, k: ThresholdType) -> GrayImage {
    let mut copy = im.clone();
    threshold_mut(&mut copy, c, k);
    copy
}"""


def pointwise(modes):
    arms = [f"""ThresholdType::{variant} => {{
        for q in im.iter_mut() {{ *q = if *q >= c {{ {i} }} else {{ *q }}; }}
    }}""" for i, variant in enumerate(modes)]
    return ("pub fn threshold_mut(im: &mut GrayImage, c: u8, k: ThresholdType) {"
            "match k {" + "\n".join(arms) + "}}")


class PixelTests(unittest.TestCase):
    def test_fold_operation_bounds_and_direction(self):
        def result(source):
            return call(load_module(translate(source, "min_shift")), "min_shift", 8)

        self.assertEqual(result(FOLD), 4)
        self.assertEqual(result(FOLD.replace("1..2", "2..4")), 1)
        self.assertEqual(result(FOLD.replace("::min", "::max").replace("right", "left")), 16)

    def test_rotation_amount_and_guard(self):
        target = load_module(translate(COUNT.replace("(1)", "(10)"), "count_transitions"))
        self.assertEqual(call(target, "count_transitions", 3), 4)
        with self.assertRaises(CrustTrap):
            call(target, "count_transitions", 256)

    def test_enum_arm_order_is_independent_of_mode_id(self):
        target = translate(pointwise(reversed(MODES)), "threshold_mut")
        self.assertIn("4 => if sample >= cutoff { 0 } else { sample }", target)
        self.assertIn("0 => if sample >= cutoff { 4 } else { sample }", target)
        self.assertIn("threshold_mut(pixels, length, cutoff, mode)", translate(WRAPPER, "threshold"))

    def test_refuse_partial_matches_and_unmodelled_side_effects(self):
        changes = [
            ("min_shift", FOLD.replace("1..2", "1..9")),
            ("min_shift", FOLD.replace("right(j)", "right(3)")),
            ("count_transitions", COUNT.replace("^", "&")),
            ("count_transitions", COUNT + " extra"),
            ("threshold_mut", pointwise(MODES[:-1])),
            ("threshold_mut", pointwise(MODES).replace("BinaryInverted", "Binary")),
            ("threshold_mut", pointwise(MODES).replace("{ 0 }", "{ 256 }")),
            ("threshold_mut", pointwise(MODES).replace("*q =", "observe(); *q =")),
            ("threshold", WRAPPER.replace("&mut copy", "&mut im")),
        ]
        for name, source in changes:
            with self.subTest(name=name, source=source), self.assertRaises(ValueError):
                translate(source, name)


if __name__ == "__main__":
    unittest.main()
