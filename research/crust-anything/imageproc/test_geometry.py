"""Do not allow fixed, name-based rotations or unmodeled effects to pass."""
import unittest

import abi
import geometry
from compiler.interp import call, load_module, CrustTrap

COPY = """pub fn project<P>(image: &Image<P>) -> Image<P> where P: Pixel, {
    let (width, height) = image.dimensions();
    let mut out = Image::new(width, height);
    for y in 0..height {
        for x in 0..width { out.put_pixel(x, y, *image.get_pixel(x, y)); }
    }
    out
}"""


class GeometryTests(unittest.TestCase):
    def compile(self, src):
        return load_module(abi.prelude() + "\n" + geometry.translate(src, "project"))

    def test_coordinates_drive_result(self):
        src = COPY.replace("put_pixel(x,", "put_pixel(width - x - 1,")
        image = 0x060504030201
        self.assertEqual(call(self.compile(COPY), "project", image, 3, 2), image)
        self.assertEqual(call(self.compile(src), "project", image, 3, 2), 0x040506010203)
        transposed = COPY.replace("new(width, height)", "new(height, width)").replace(
            "put_pixel(x, y", "put_pixel(y, x")
        m = self.compile(transposed)
        self.assertEqual(call(m, "project_shape", 3, 2), 2 * 16 + 3)
        self.assertEqual(call(m, "project", image, 3, 2), 0x060305020401)

    def test_reject_bad_writes(self):
        for change in ("put_pixel(0,", "put_pixel(width - x,", "put_pixel(x - 1,",
                       "put_pixel(x / 0,", "observe(); out.put_pixel(x,"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compile(COPY.replace("put_pixel(x,", change))

    def test_empty_and_invalid(self):
        m = self.compile(COPY)
        self.assertEqual(call(m, "project", 0, 0, 8), 0)
        with self.assertRaises(CrustTrap):
            call(m, "project", 0, 3, 3)


if __name__ == "__main__":
    unittest.main()
