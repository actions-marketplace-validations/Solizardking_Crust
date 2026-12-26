"""Data dependence and fail-closed checks. Run from a fresh replay directory."""
import unittest
from pathlib import Path

from compiler.interp import call, load_module
from lower import generate
from replay import HERE, expected_inventory


class InventoryTests(unittest.TestCase):
    def test_linux_span(self):
        baseline = (HERE / 'inventory.tsv').read_bytes()
        linux = 'x86_64-unknown-linux-gnu'
        lines = baseline.splitlines(keepends=True)
        row = next(i for i, line in enumerate(lines) if line.startswith(b'image::math::utils::multiply_accumulate\t'))
        lines[row] = lines[row].replace(b'\t21\t', b'\t39\t')
        self.assertEqual(expected_inventory(baseline, linux, []), b''.join(lines))
        self.assertEqual(expected_inventory(baseline, linux, ['target_feature="fma"']), baseline)
        self.assertEqual(expected_inventory(baseline, 'aarch64-apple-darwin', []), baseline)
        with self.assertRaises(ValueError):
            expected_inventory(b''.join(lines), linux, [])
        with self.assertRaises(ValueError):
            expected_inventory(baseline * 2, linux, [])


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flat = Path('image/src/images/flat.rs').read_text()
        cls.rows = []
        for line in Path('inventory.tsv').read_text().splitlines()[1:]:
            key, file, number, *_ = line.split('\t')
            cls.rows.append(dict(id=key, file=file, line=int(number)))
        cls.original = generate(cls.rows, cls.flat)
        cls.base = load_module(cls.original)

    def change(self, old, new):
        self.assertIn(old, self.flat)
        return load_module(generate(self.rows, self.flat.replace(old, new)))

    def test_regeneration(self):
        self.assertEqual(self.original, (HERE / 'layout.crust').read_text())

    def test_changes_reach_execution(self):
        shape = (3, 2, 2, 1, 3, 8)
        vectors = [
            ('len >= min', 'len > min', 'fits', (*shape, 14), True, False),
            ('idx.checked_add(1)', 'idx.checked_add(2)', 'min_length_value', shape, 14, 15),
            ('x < self.width &&', 'x == self.width &&', 'index_some', (*shape, 1, 1, 1), True, False),
            ('x.checked_mul(self.width_stride)', 'x.checked_mul(self.height_stride)',
             'index_value', (*shape, 0, 1, 0), 3, 8),
            ('b.checked_add(idx_y)', 'b.checked_add(idx_c)', 'index_value', (*shape, 1, 0, 1), 9, 2),
            ('self.channel_stride, self.width_stride, self.height_stride',
             'self.height_stride, self.width_stride, self.channel_stride',
             'strides_cwh_lane0', shape, 1, 8),
        ]
        for old, new, name, args, before, after in vectors:
            with self.subTest(old=old):
                self.assertEqual(call(self.base, name, *args), before)
                self.assertEqual(call(self.change(old, new), name, *args), after)

    def test_reject_unhandled_changes(self):
        for old, new in [('len >= min', 'side_effect(); len >= min'),
                         ('idx.checked_add(1)', 'idx.wrapping_add(1)'),
                         ('x as usize, y as usize', 'x as u8, y as usize')]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                self.change(old, new)

    def test_missing_owner(self):
        with self.assertRaises(KeyError):
            generate([], self.flat)


if __name__ == '__main__':
    unittest.main()
