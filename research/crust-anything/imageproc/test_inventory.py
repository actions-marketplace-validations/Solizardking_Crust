"""Regression test for the pinned inventory reader, using only rustc and std."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from inventory import inventory


FIXTURE = """#![allow(unused)]
pub trait T {
    fn req(&self);
    fn provided(&self) {}
}
#[derive(Debug, Clone)]
struct U;
impl T for U {
    fn req(&self) {
        fn nested() {}
        let f = || true;
        nested();
    }
}
fn generic<T>() {}
macro_rules! one { ($s:ty) => { impl T for $s { fn req(&self) {} } } }
one!(u8);
one!(u16);
#[cfg(test)] fn test_only(){}
"""


class InventoryTests(unittest.TestCase):
    def test_owners_and_macro_hygiene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src/lib.rs").write_text(FIXTURE, encoding="utf-8")
            hir = root / "hir.txt"
            for arg, out in (("hir-tree", hir), ("expanded,hygiene", root / "hygiene.txt")):
                with out.open("wb") as stream:
                    subprocess.run(
                        ["rustc", "--edition=2024", "--crate-name=fixture", "--crate-type=lib",
                         "-Zunpretty=" + arg, "src/lib.rs"],
                        cwd=root, env=dict(os.environ, RUSTC_BOOTSTRAP="fixture"),
                        stdout=stream, check=True,
                    )
            rows = inventory(hir)
            self.assertEqual(len(set(row["id"] for row in rows)), 6)
            self.assertCountEqual([row["name"] for row in rows],
                                  ["generic", "nested", "provided", "req", "req", "req"])
            self.assertEqual([row["line"] for row in rows if row.get("macro") == "one"], [16, 16])
            self.assertTrue(all(row["file"] == "src/lib.rs" for row in rows))
            data = hir.read_bytes()
            hir.write_bytes(data + data)
            with self.assertRaisesRegex(ValueError, "duplicate definition"):
                inventory(hir)
            hir.write_bytes(data[:-3])
            with self.assertRaisesRegex(ValueError, "truncated"):
                inventory(hir)


if __name__ == "__main__":
    unittest.main()
