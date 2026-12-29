from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import unittest
from crustcli.resource_native import translate
from compiler.errors import CompileError

SOURCE = """fn demo(flag: bool, amount: u64) -> u64 {
    let value = own_u64(amount);
    let result = if flag { read_u64(value) } else { read_u64(value) };
    let final_value = move_u64(value);
    read_u64(final_value)
}"""

class ResourceNative(unittest.TestCase):
    def test_normal_parser_and_inference(self):
        code = translate(SOURCE)
        self.assertIn("Box::new", code)
        self.assertIn("if", code)
        self.assertIn("pub fn crust_resource", code)
        self.assertEqual(translate(SOURCE), code)

    def test_branch_scalar(self):
        code = translate("fn demo(flag: bool) -> u64 { if flag { 3 } else { 7 } }")
        self.assertIn("3u64", code)
        self.assertIn("7u64", code)

    def test_unsupported_form(self):
        with self.assertRaises(CompileError):
            translate("fn demo(x: u64) -> u64 { x + 1 }")

    @unittest.skipUnless(shutil.which("rustc"), "Rust compiler unavailable")
    def test_native(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/"main.rs").write_text(translate(SOURCE) + "fn main() { assert_eq!(crust_resource(true, 42),42); assert_eq!(crust_resource(false, 7),7); }")
            subprocess.run(["rustc",str(p/"main.rs"),"-o",str(p/"test")],check=True,capture_output=True)
            subprocess.run([str(p/"test")],check=True,capture_output=True)
