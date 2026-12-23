"""Tests for the compile-time network target (--network devnet|mainnet|both).

The System Program account holds 14 bytes of data on devnet and 21 on
mainnet, so an instruction where a wallet sends SOL is compiled once per
size. The target selects which of those layouts a build emits: "both"
(the default) is byte-identical to the pre-target compiler; a single
network reclaims the other layout's bytes and runs only on that network.
"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from compiler.errors import CompileError
from compiler.program import NETWORK_SIZES, SYSTEM_SIZES, idl, layouts, network_sizes, parse_program
from compiler.program_sbpf import compile_program, compile_program_elf
from crustcli.main import main

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = (ROOT / "examples/programs/launch_curve.crust").read_text(encoding="utf-8")
ESCROW = (ROOT / "examples/programs/escrow.crust").read_text(encoding="utf-8")
SOL = (ROOT / "fixtures/programs/sol.crust").read_text(encoding="utf-8")
EXAMPLES = sorted((ROOT / "examples/programs").glob("*.crust"))
HAS_Z3 = bool(find_spec("z3"))

# The launchpad's ELF before dual-size support (commit 06acda3, size 14 only)
# and with both layouts (17,048 bytes). A devnet-only build must reproduce
# the first byte for byte: the whole +32% growth is the second layout.
PRE_DUAL_SHA256 = "94d29c65109274120ffc4b507047dbaeb2e715e8ed30093831d4b925ae978099"
DUAL_SHA256 = "1ed8c0f72946df2f5ccd2a260b47e4f81ead73adb482b070ac0dca237398ab05"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class NetworkSizesTest(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(network_sizes("devnet"), (14,))
        self.assertEqual(network_sizes("mainnet"), (21,))
        self.assertEqual(network_sizes("both"), SYSTEM_SIZES)
        self.assertEqual(set(NETWORK_SIZES), {"devnet", "mainnet", "both"})

    def test_unknown_network_is_a_compile_error(self):
        with self.assertRaises(CompileError) as caught:
            compile_program(LAUNCH, "testnet")
        self.assertIn("unknown network 'testnet'", caught.exception.message)
        with self.assertRaises(CompileError):
            network_sizes("localnet")

    def test_layouts_follow_the_target(self):
        program = parse_program(LAUNCH)
        with_system = [i for i in program.instructions
                       if any(k == "system" for _, k, _ in i.accounts)]
        self.assertTrue(with_system)
        for ins in with_system:
            self.assertEqual([l.system_size for l in layouts(ins)], [14, 21])
            self.assertEqual([l.system_size for l in layouts(ins, network_sizes("devnet"))], [14])
            self.assertEqual([l.system_size for l in layouts(ins, network_sizes("mainnet"))], [21])
        without = [i for i in program.instructions
                   if not any(k == "system" for _, k, _ in i.accounts)]
        for ins in without:  # no System Program account: the target changes nothing
            self.assertEqual(layouts(ins, network_sizes("devnet")), [ins])


class SizesTest(unittest.TestCase):
    def test_launchpad_reclaims_the_dual_size_growth(self):
        both = compile_program(LAUNCH, "both")
        devnet = compile_program(LAUNCH, "devnet")
        mainnet = compile_program(LAUNCH, "mainnet")
        self.assertEqual(len(both.elf), 17048)
        self.assertEqual(hashlib.sha256(both.elf).hexdigest(), DUAL_SHA256)
        self.assertEqual(len(devnet.elf), 12872)
        self.assertEqual(len(mainnet.elf), 12872)
        # The devnet build is the pre-dual-size compiler's output, byte for byte.
        self.assertEqual(hashlib.sha256(devnet.elf).hexdigest(), PRE_DUAL_SHA256)
        # Each single-network build leaves the other network's layout out.
        self.assertNotEqual(devnet.elf, mainnet.elf)
        self.assertNotEqual(devnet.elf, both.elf)

    def test_escrow_shrinks_too_and_unaffected_programs_do_not_change(self):
        self.assertEqual(len(compile_program(ESCROW, "both").elf), 4656)
        self.assertEqual(len(compile_program(ESCROW, "devnet").elf), 3248)
        pool = (ROOT / "examples/programs/swap_pool.crust").read_text(encoding="utf-8")
        self.assertEqual(compile_program(pool, "devnet").elf, compile_program(pool, "both").elf)

    def test_default_is_both_byte_for_byte(self):
        for path in EXAMPLES:
            source = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertEqual(compile_program(source).elf,
                                 compile_program(source, "both").elf)
                self.assertEqual(compile_program_elf(source),
                                 compile_program_elf(source, "both"))

    def test_idl_does_not_depend_on_the_target(self):
        want = json.dumps(idl(parse_program(LAUNCH)), sort_keys=True)
        for network in NETWORK_SIZES:
            build = compile_program(LAUNCH, network)
            self.assertEqual(json.dumps(idl(build.program), sort_keys=True), want)


@unittest.skipUnless(HAS_Z3, "needs z3-solver")
class ProofTest(unittest.TestCase):
    def test_rules_prove_under_each_target_with_the_same_statements(self):
        from verify.program import prove_program
        rows = {}
        for network in ("devnet", "mainnet", "both"):
            build = compile_program(SOL, network)
            rows[network] = prove_program(SOL, build, network)
        for network, row in rows.items():
            self.assertEqual(row["status"], "proved", row)
            self.assertEqual(row["network"], network)
        # Same source, same rules: only the layout set (and so the ELF) differs.
        self.assertEqual(rows["devnet"]["source_sha256"], rows["both"]["source_sha256"])
        labels = {n: [(r["instruction"], r["rule"]) for r in row["rules"]]
                  for n, row in rows.items()}
        self.assertEqual(labels["devnet"], labels["both"])
        self.assertEqual(labels["mainnet"], labels["both"])
        self.assertLess(rows["devnet"]["elf_bytes"], rows["both"]["elf_bytes"])


class CliTest(unittest.TestCase):
    def test_program_no_proof_writes_the_single_network_elf(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "build"
            code, _, err = run_cli(["program", str(ROOT / "examples/programs/launch_curve.crust"),
                                    "--no-proof", "--network", "devnet", "--out-dir", str(out)])
            self.assertEqual(code, 0, err)
            self.assertEqual(len((out / "launch_curve.so").read_bytes()), 12872)

    def test_compile_target_sbpf_program_honours_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "launch.so"
            code, stdout, err = run_cli(["compile", str(ROOT / "examples/programs/launch_curve.crust"),
                                         "--target", "sbpf-program", "--network", "mainnet",
                                         "--out", str(out)])
            self.assertEqual(code, 0, err)
            self.assertIn("12872 bytes", stdout)
            self.assertEqual(len(out.read_bytes()), 12872)

    def test_unknown_network_is_refused_by_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "p.crust"
            src.write_text(SOL, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    main(["program", str(src), "--no-proof", "--network", "testnet"])
            self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
