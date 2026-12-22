from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from compiler.errors import CompileError
from compiler.sbpf_token import compile_token

SRC = Path("stdlib/token.crust")

class NativeToken(unittest.TestCase):
    def test_uses_canonical_crust_profile(self):
        source = SRC.read_text()
        image = compile_token(source)
        self.assertEqual(len(image),880)
        self.assertEqual(image,compile_token("// comment\n"+source))
        with self.assertRaises(CompileError):
            compile_token(source.replace("nonce + 1", "nonce + 2"))

    def test_cli_emits_same_elf(self):
        with TemporaryDirectory() as path:
            out=Path(path)/"token.so"
            subprocess.run([sys.executable,"-m","crustcli","compile",str(SRC),
                            "--target","sbpf-token","--out",str(out)],
                           check=True,capture_output=True)
            self.assertEqual(out.read_bytes(),compile_token(SRC.read_text()))
