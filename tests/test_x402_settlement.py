"""x402 A2A settlement spec: IDL export, client-gen, Lean, and receipt."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from compiler.abi_manifest import load_manifest
from compiler.anchor_idl import load_idl, parse_idl
from compiler.client_gen import write_clients
from compiler.idl_export import manifest_to_anchor_idl, manifest_to_codama
from compiler.spec import check_spec, parse_spec_source
from prover.engine import find_lean, prove_spec, verify_receipt

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "chains/demos/x402_settlement.crust"
LEAN = ROOT / "native/X402Settlement.lean"
IDL = ROOT / "fixtures/anchor/x402_settlement.idl.json"
ABI = ROOT / "sdk/x402-settlement/abi.json"
ANCHOR = ROOT / "sdk/x402-settlement/x402_settlement.idl.json"
CODAMA = ROOT / "sdk/x402-settlement/x402_settlement.codama.json"
CLIENTS = ROOT / "sdk/x402-settlement/clients"
RECEIPT = ROOT / "chains/demos/receipts/x402_settlement.receipt.json"

INSTRUCTION_NAMES = [
    "initialize",
    "create_escrow",
    "release_escrow",
    "refund_escrow",
    "record_payment",
]


def _cargo_available():
    try:
        subprocess.run(["cargo", "--version"], check=True, capture_output=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


class SpecTests(unittest.TestCase):
    def test_spec_parses_and_names_the_five_invariants(self):
        spec = check_spec(parse_spec_source(SPEC.read_text(encoding="utf-8")))
        self.assertEqual(spec.name, "x402_settlement")
        self.assertEqual(spec.chain, "solana")
        names = {ob.name for ob in spec.obligations}
        for required in (
            "conservation_holds",
            "unauthorized_release_denied",
            "wrong_recipient_owner_denied",
            "replayed_release_denied",
            "refund_before_expiry_denied",
            "refund_not_to_sender_denied",
            "exact_amount_required",
            "wrong_mint_denied",
            "wrong_pay_to_denied",
        ):
            self.assertIn(required, names)
        helpers = {fn.name for fn in spec.helpers}
        self.assertEqual(
            helpers,
            {"conserveSplit", "admitRelease", "admitRefund", "exactBind", "admitCreate"},
        )


class IdlExportTests(unittest.TestCase):
    def test_fixture_idl_exports_anchor_and_codama(self):
        parsed = load_idl(IDL)
        self.assertEqual([ix.rust_name for ix in parsed.instructions], INSTRUCTION_NAMES)
        exported = manifest_to_anchor_idl(parsed.to_manifest())
        self.assertEqual(exported["metadata"]["spec"], "0.1.0")
        self.assertEqual([ix["name"] for ix in exported["instructions"]], INSTRUCTION_NAMES)
        again = parse_idl(exported)
        self.assertEqual(
            [ix.discriminator for ix in parsed.instructions],
            [ix.discriminator for ix in again.instructions],
        )
        root = manifest_to_codama(parsed.to_manifest())
        self.assertEqual(root["kind"], "rootNode")
        self.assertEqual(root["program"]["name"], "x402Settlement")
        names = [ix["name"] for ix in root["program"]["instructions"]]
        self.assertEqual(
            names,
            ["initialize", "createEscrow", "releaseEscrow", "refundEscrow", "recordPayment"],
        )

    def test_committed_exports_match_fixture(self):
        fixture = load_idl(IDL).to_manifest()
        committed = json.loads(ABI.read_text(encoding="utf-8"))
        self.assertEqual(committed["schema"], "crust/anchor-abi/v1")
        self.assertEqual(
            [ix["name"] for ix in committed["instructions"]],
            [ix["name"] for ix in fixture["instructions"]],
        )
        exported = json.loads(ANCHOR.read_text(encoding="utf-8"))
        self.assertEqual(exported["instructions"][1]["name"], "create_escrow")
        root = json.loads(CODAMA.read_text(encoding="utf-8"))
        self.assertEqual(root["standard"], "codama")

    def test_idl_export_cli(self):
        from crustcli.main import main
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            abi = Path(tmp) / "abi.json"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["idl-import", str(IDL), "--json"])
            self.assertEqual(code, 0, err.getvalue())
            abi.write_text(out.getvalue(), encoding="utf-8")
            exported = Path(tmp) / "exported.idl.json"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["idl-export", str(abi), "--format", "anchor",
                             "--out", str(exported)])
            self.assertEqual(code, 0, err.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["idl-import", str(exported), "--check"])
            self.assertEqual(code, 0, err.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["idl-export", str(abi), "--format", "codama"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(json.loads(out.getvalue())["kind"], "rootNode")


class ClientGenTests(unittest.TestCase):
    def test_generated_clients_pack_settlement_instructions(self):
        manifest = load_idl(IDL).to_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            written = write_clients(manifest, Path(tmp) / "clients")
            rust = written["rust_lib"].read_text(encoding="utf-8")
            cpi = written["cpi_lib"].read_text(encoding="utf-8")
            ts = written["ts_client"].read_text(encoding="utf-8")
            self.assertIn("pack_create_escrow", rust)
            self.assertIn("pack_release_escrow", rust)
            self.assertIn("pack_refund_escrow", rust)
            self.assertIn("pack_record_payment", rust)
            self.assertIn("#![no_std]", cpi)
            self.assertIn("createEscrowInstruction", ts)
            self.assertIn("writePubkey", ts)
            if _cargo_available():
                tested = subprocess.run(
                    ["cargo", "test"], cwd=written["rust_manifest"].parent,
                    capture_output=True, text=True)
                self.assertEqual(tested.returncode, 0, tested.stderr)
                checked = subprocess.run(
                    ["cargo", "check"], cwd=written["cpi_manifest"].parent,
                    capture_output=True, text=True)
                self.assertEqual(checked.returncode, 0, checked.stderr)
            node = subprocess.run(
                ["node", "--experimental-strip-types", str(written["ts_test"])],
                capture_output=True, text=True)
            self.assertEqual(node.returncode, 0, node.stderr)
            self.assertIn("client ok", node.stdout)

    def test_committed_clients_match_regeneration(self):
        manifest = load_manifest(ABI)
        with tempfile.TemporaryDirectory() as tmp:
            written = write_clients(manifest, Path(tmp) / "clients")
            pairs = [
                (written["rust_lib"], CLIENTS / "rust/src/lib.rs"),
                (written["cpi_lib"], CLIENTS / "cpi/src/lib.rs"),
                (written["ts_client"], CLIENTS / "ts/client.ts"),
            ]
            for generated, committed in pairs:
                self.assertEqual(
                    generated.read_text(encoding="utf-8"),
                    committed.read_text(encoding="utf-8"),
                    committed,
                )

    def test_client_gen_cli(self):
        from crustcli.main import main
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["client-gen", str(ABI), "--out-dir", tmp])
            self.assertEqual(code, 0, err.getvalue())
            self.assertTrue((Path(tmp) / "ts" / "client.ts").is_file())
            self.assertIn("#![no_std]", (Path(tmp) / "cpi" / "src" / "lib.rs").read_text())


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class LeanAndReceiptTests(unittest.TestCase):
    def test_standalone_lean_model_checks(self):
        done = subprocess.run(
            ["lean", "-DwarningAsError=true", str(LEAN)],
            capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertNotIn("sorry", done.stdout)
        self.assertNotIn("sorryAx", done.stdout)

    def test_crust_prove_and_verify(self):
        receipt = prove_spec(SPEC)
        self.assertTrue(receipt["summary"]["verified"], receipt["summary"])
        self.assertEqual(receipt["summary"]["proved"], receipt["summary"]["total"])
        self.assertEqual(receipt["fidelity"], "model-level")
        code, messages = verify_receipt(receipt)
        self.assertEqual(code, 0, messages)

    def test_committed_receipt_verifies(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        self.assertEqual(receipt["spec"], "x402_settlement")
        self.assertTrue(receipt["summary"]["verified"])
        code, messages = verify_receipt(receipt)
        self.assertEqual(code, 0, messages)


if __name__ == "__main__":
    unittest.main()
