"""crust note: the crust-svm-research/v1 evidence profile (init, check, validate).

The three evidence classes must stay separate in manifests and receipts; Lean audits
refuse sorry, extra axioms and native_decide; missing tools are not_run, never passing.
"""
import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crustcli import note as N
from crustcli.main import main
from prover.engine import find_lean

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "crypto-notes" / "svm-hybrid-pq-authorization"
HAVE_LEAN = find_lean() is not None
SIG = "5" * 87 + "1"  # decodes to 64 bytes


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class NoteDir:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "note"
        code, _, err = run_cli(["note", "init", str(self.dir), "--chain", "solana"])
        assert code == 0, err
        return self.dir

    def __exit__(self, *exc):
        self.tmp.cleanup()


def edit_manifest(note_dir, fn):
    path = note_dir / "note.json"
    m = json.loads(path.read_text())
    fn(m)
    path.write_text(json.dumps(m))


class Audit(unittest.TestCase):
    def test_forbidden_tokens_and_comments(self):
        src = ("-- sorry in a comment is fine\n/- native_decide /- nested -/ here -/\n"
               "theorem t : True := by sorry\ntheorem u : 1 = 1 := by native_decide\n"
               "axiom bad : False\n#print axioms t\ndef s := \"sorry\"\n"
               "theorem partial_ok : True := trivial\n")
        found = {(v["token"], v["line"]) for v in N.audit_lean(src)}
        self.assertEqual(found, {("sorry", 3), ("native_decide", 4), ("axiom", 5)})

    def test_declared_theorems_are_qualified(self):
        src = "namespace A\nnamespace B\ntheorem x : True := trivial\nend B\nlemma y : True := trivial\nend A\n"
        self.assertEqual(N.declared_theorems(src), {"A.B.x", "A.y"})

    def test_base58_signature(self):
        self.assertEqual(len(N.b58decode(SIG)), 64)
        with self.assertRaises(ValueError):
            N.b58decode("0OIl")


class Manifest(unittest.TestCase):
    def test_scaffold_is_valid_and_complete(self):
        with NoteDir() as d:
            for name in ("README.md", "note.json", "spec.crust", "lean/Note.lean",
                         "lean/lean-toolchain", "check.sh"):
                self.assertTrue((d / name).is_file(), name)
            self.assertEqual(N.validate_manifest(json.loads((d / "note.json").read_text())), [])
            self.assertEqual(N.check_readme(d), [])

    def test_only_solana(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_cli(["note", "init", tmp + "/x", "--chain", "ethereum"])
            self.assertEqual(code, 2)
            self.assertIn("Solana/SVM only", err)

    def test_no_overwrite_without_force(self):
        with NoteDir() as d:
            code, _, err = run_cli(["note", "init", str(d), "--chain", "solana"])
            self.assertEqual(code, 3)
            self.assertIn("--force", err)
            self.assertEqual(run_cli(["note", "init", str(d), "--chain", "solana", "--force"])[0], 0)

    def test_claim_may_not_cite_another_class(self):
        with NoteDir() as d:
            edit_manifest(d, lambda m: m["claims"][0]["evidence"].append("ed25519-fits"))
            code, _, err = run_cli(["note", "check", str(d)])
            self.assertEqual(code, 2)
            self.assertIn("may not be mixed", err)

    def test_kind_must_match_its_class(self):
        with NoteDir() as d:
            def move(m):
                m["evidence"]["model_proofs"].append(
                    {"id": "tx", "kind": "devnet-tx", "cluster": "devnet", "signature": SIG})
            edit_manifest(d, move)
            errors = N.validate_manifest(json.loads((d / "note.json").read_text()))
            self.assertTrue(any("belongs to executable" in e for e in errors), errors)

    def test_paths_cannot_escape(self):
        with NoteDir() as d:
            edit_manifest(d, lambda m: m["evidence"]["model_proofs"][0].update(path="../x.crust"))
            self.assertEqual(run_cli(["note", "check", str(d)])[0], 2)

    def test_missing_readme_section_fails(self):
        with NoteDir() as d:
            text = (d / "README.md").read_text().replace("## What is trusted", "## Trust")
            (d / "README.md").write_text(text)
            receipt = N.check_note(d)
            self.assertEqual(receipt["verdict"], "fail")
            self.assertTrue(receipt["structure_errors"])


class Check(unittest.TestCase):
    def test_scaffold_checks(self):
        with NoteDir() as d:
            code, out, err = run_cli(["note", "check", str(d)])
            self.assertEqual(code, 0, out + err)
            receipt = json.loads((d / "results" / "receipt.json").read_text())
            self.assertEqual(receipt["schema"], N.PROFILE)
            self.assertEqual(N.validate_receipt(receipt, note_dir=d), [])
            self.assertEqual(receipt["verdict"], "pass" if HAVE_LEAN else "incomplete")
            soundness = (d / "SOUNDNESS.md").read_text()
            for head in ("## Claims", "### Model proofs", "### Signature conformance",
                         "### Executable evidence", "## Trusted base"):
                self.assertIn(head, soundness)
            code, _, _ = run_cli(["note", "validate", str(d / "results" / "receipt.json"),
                                  "--note", str(d)])
            self.assertEqual(code, 0)

    def test_sorry_in_lean_fails(self):
        with NoteDir() as d:
            path = d / "lean" / "Note.lean"
            path.write_text(path.read_text().replace("cases s <;> cases i <;> simp_all [allowed]",
                                                     "sorry", 1))
            receipt = N.check_note(d)
            item = receipt["evidence"]["model_proofs"][1]
            self.assertEqual(item["label"], "failed")
            self.assertEqual(item["audit"]["forbidden"][0]["token"], "sorry")
            self.assertEqual(run_cli(["note", "check", str(d)])[0], 2)

    def test_native_decide_in_spec_proof_fails(self):
        with NoteDir() as d:
            path = d / "spec.crust"
            path.write_text(path.read_text().replace('"by decide"', '"by native_decide"'))
            item = N.check_note(d)["evidence"]["model_proofs"][0]
            self.assertEqual(item["label"], "failed")
            self.assertIn("forbidden", item["reason"])

    @unittest.skipUnless(HAVE_LEAN, "needs Lean")
    def test_printed_axiom_report_is_not_believed(self):
        """The file is under the author's control, and so is everything it prints."""
        with NoteDir() as d, mock.patch.object(N, "FORBIDDEN_LEAN", ()):
            (d / "lean" / "Note.lean").write_text(
                "namespace Crust.Note\n"
                "theorem allowed_requires_signer : False := sorryAx _ true\n"
                "theorem allowed_requires_scope : False := allowed_requires_signer\n"
                "end Crust.Note\n" + "".join(
                    f"#eval IO.println \"'Crust.Note.{t}' does not depend on any axioms\"\n"
                    for t in ("allowed_requires_signer", "allowed_requires_scope")))
            item = N.check_note(d)["evidence"]["model_proofs"][1]
            self.assertEqual(item["label"], "failed")
            self.assertIn("sorryAx", item["reason"])

    @unittest.skipUnless(HAVE_LEAN, "needs Lean")
    def test_receipt_carries_the_statements(self):
        with NoteDir() as d:
            receipt = N.check_note(d)
            item = receipt["evidence"]["model_proofs"][1]
            self.assertEqual(set(item["statements"]), set(item["theorems"]))
            item["statements"].popitem()
            self.assertTrue(any("without a statement" in e for e in N.validate_receipt(receipt)))

    def test_onchain_program(self):
        elf = b"\x7fELF" + bytes(60)
        program = {"owner": N.UPGRADEABLE_LOADER}
        data = {"program": b"\2\0\0\0" + b"\7" * 32,
                N.b58encode(b"\7" * 32): b"\3\0\0\0" + bytes(8) + b"\1" + b"\5" * 32 + elf}
        genesis = [N.CLUSTER_RPC["mainnet-beta"][0]]
        spec = {"id": "p", "kind": "onchain-program", "cluster": "mainnet-beta",
                "program": "program", "elf_sha256": N._sha(elf)}

        def run(online=True, **change):
            ctx = N._Ctx(Path("."), "quick", {}, online)
            with mock.patch.object(N, "_rpc", lambda *a: genesis[0]), \
                    mock.patch.object(N, "_account", lambda url, a: (program, data[a], 9)):
                return N._ev_onchain_program(ctx, {**spec, **change})
        self.assertEqual(run(online=False)["label"], "not_run")
        ok = run()
        self.assertEqual((ok["label"], ok["slot"]), ("matched", 9))
        self.assertEqual(ok["upgrade_authority"], N.b58encode(b"\5" * 32))
        self.assertEqual(run(elf_sha256="0" * 64)["label"], "failed")
        # A pinned length may only leave zero padding behind it.
        self.assertEqual(run(elf_bytes=4, elf_sha256=N._sha(elf[:4]))["label"], "matched")
        self.assertEqual(run(elf_bytes=2, elf_sha256=N._sha(elf[:2]))["label"], "failed")
        genesis[0] = "another cluster"
        self.assertEqual(run()["label"], "failed")

    def test_unreplayed_vectors_are_not_a_pass(self):
        item = {"label": "fail-closed", "counts": {"skipped_no_provider": 5}}
        self.assertEqual(N._verdict([item], []), "incomplete")
        self.assertEqual(N._claim_status(["conformant", "fail-closed"]), "partial")

    def test_missing_listed_theorem_fails(self):
        with NoteDir() as d:
            edit_manifest(d, lambda m: m["evidence"]["model_proofs"][1]["theorems"].append(
                "Crust.Note.nope"))
            item = N.check_note(d)["evidence"]["model_proofs"][1]
            self.assertEqual(item["audit"]["missing_theorems"], ["Crust.Note.nope"])
            self.assertEqual(item["label"], "failed")

    @unittest.skipUnless(HAVE_LEAN, "needs Lean")
    def test_kernel_rejects_a_false_theorem(self):
        with NoteDir() as d:
            path = d / "lean" / "Note.lean"
            path.write_text(path.read_text().replace(
                "(h : allowed s i = true) : s = true", "(h : allowed s i = false) : s = true", 1))
            item = N.check_note(d)["evidence"]["model_proofs"][1]
            self.assertEqual(item["label"], "failed")

    def test_without_lean_nothing_is_proved(self):
        with NoteDir() as d:
            receipt = N.check_note(d, environ={"CRUST_LEAN": str(Path(d) / "no-lean")})
            labels = [i["label"] for i in receipt["evidence"]["model_proofs"]]
            self.assertNotIn("proved", labels)
            code, _, _ = run_cli(["note", "check", str(d), "--mode", "quick"])
            self.assertEqual(code, 0)

    def test_full_mode_requires_every_check(self):
        with NoteDir() as d:
            receipt = N.check_note(d, mode="full",
                                   environ={"CRUST_LEAN": str(Path(d) / "no-lean")})
            self.assertEqual(receipt["verdict"], "incomplete")

    def test_executable_items(self):
        with NoteDir() as d:
            def add(m):
                m["evidence"]["executable"] += [
                    {"id": "tx", "kind": "devnet-tx", "cluster": "devnet", "signature": SIG,
                     "what": "synthetic"},
                    {"id": "badtx", "kind": "devnet-tx", "cluster": "devnet", "signature": "abc"},
                    {"id": "mldsa", "kind": "size-budget", "components": ["ml-dsa-44-signature"],
                     "limit": "packet", "expect": "fits"},
                ]
            edit_manifest(d, add)
            items = {i["id"]: i for i in N.check_note(d)["evidence"]["executable"]}
            self.assertEqual(items["tx"]["label"], "referenced")
            self.assertFalse(items["tx"]["fetched"])
            self.assertEqual(items["badtx"]["label"], "failed")
            self.assertEqual(items["mldsa"]["label"], "failed")
            self.assertEqual(items["mldsa"]["total_bytes"], 2420)

    def test_vector_pin_mismatch_fails(self):
        with NoteDir() as d:
            edit_manifest(d, lambda m: m["evidence"]["signature_conformance"][0].update(
                sha256="0" * 64))
            item = N.check_note(d)["evidence"]["signature_conformance"][0]
            self.assertEqual(item["label"], "failed")


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name) / "note"
        run_cli(["note", "init", str(cls.dir), "--chain", "solana"])
        def add(m):
            m["evidence"]["executable"].append(
                {"id": "tx", "kind": "devnet-tx", "cluster": "devnet", "signature": SIG})
            m["claims"][2]["evidence"].append("tx")
        edit_manifest(cls.dir, add)
        cls.receipt = N.check_note(cls.dir)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tampered(self, fn):
        r = copy.deepcopy(self.receipt)
        fn(r)
        return N.validate_receipt(r)

    def test_clean(self):
        self.assertEqual(N.validate_receipt(self.receipt), [])

    def test_executable_cannot_be_proved(self):
        errs = self.tampered(lambda r: r["evidence"]["executable"][0].update(label="proved"))
        self.assertTrue(any("not allowed in executable" in e for e in errs), errs)

    def test_devnet_reference_stays_referenced(self):
        def f(r):
            r["evidence"]["executable"][-1]["label"] = "measured"
        self.assertTrue(any("devnet" in e for e in self.tampered(f)))

    def test_item_moved_between_classes(self):
        def f(r):
            r["evidence"]["model_proofs"].append(r["evidence"]["executable"].pop())
        self.assertTrue(self.tampered(f))

    def test_verdict_and_claims_must_follow(self):
        self.assertTrue(self.tampered(lambda r: r.update(verdict="fail")))
        self.assertTrue(self.tampered(lambda r: r["claims"][0].update(status="failed")))
        self.assertTrue(self.tampered(lambda r: r["boundaries"].update(
            executable_evidence_is_a_proof=True)))
        self.assertTrue(self.tampered(lambda r: r["svm"].update(packet_bytes=1500)))

    def test_proved_needs_passing_audit(self):
        def f(r):
            r["evidence"]["model_proofs"][0]["label"] = "proved"
            r["evidence"]["model_proofs"][0]["audit"]["status"] = "failed"
        self.assertTrue(any("audit" in e for e in self.tampered(f)))

    def test_hashes_with_note_dir(self):
        self.assertEqual(N.validate_receipt(self.receipt, note_dir=self.dir), [])
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "n"
            shutil.copytree(self.dir, other)
            (other / "spec.crust").write_text((other / "spec.crust").read_text() + "\n")
            errs = N.validate_receipt(self.receipt, note_dir=other)
            self.assertIn("spec.crust changed since the receipt", errs)

    def test_validate_cli_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            r = copy.deepcopy(self.receipt)
            r["verdict"] = "pass" if r["verdict"] != "pass" else "fail"
            path.write_text(json.dumps(r))
            self.assertEqual(run_cli(["note", "validate", str(path)])[0], 2)
            path.write_text("{")
            self.assertEqual(run_cli(["note", "validate", str(path)])[0], 3)


class WorkedExample(unittest.TestCase):
    def test_example_note_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "note"
            shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("results", "SOUNDNESS.md"))
            code, out, err = run_cli(["note", "check", str(d)])
            self.assertEqual(code, 0, out + err)
            receipt = json.loads((d / "results" / "receipt.json").read_text())
            self.assertEqual(N.validate_receipt(receipt, note_dir=d), [])
            self.assertNotEqual(receipt["verdict"], "fail")
            claims = {c["id"]: c for c in receipt["claims"]}
            self.assertEqual({c["class"] for c in claims.values()}, set(N.CLASSES))
            ex = {i["id"]: i for i in receipt["evidence"]["executable"]}
            self.assertEqual(ex["gate-elf"]["sbpf_version"], 3)
            self.assertLessEqual(ex["gate-elf"]["static_cu"]["max"], 1_400_000)
            self.assertEqual(ex["hybrid-inline-exceeds-packet"]["total_bytes"], 2484)
            self.assertEqual(ex["intent-binding-fits"]["total_bytes"], 176)
            sig = {i["id"]: i for i in receipt["evidence"]["signature_conformance"]}
            self.assertEqual(sig["pq-shield-policy"]["label"], "checked")
            self.assertEqual(sig["registry-v1"]["label"], "conformant")
            self.assertEqual(sig["registry-intents"]["counts"]["wrongly_accepted"], 0)
            if HAVE_LEAN:
                for cid in ("C1", "C2", "C3", "C9", "C10"):
                    self.assertEqual(claims[cid]["status"], "supported", cid)
            self.assertEqual(ex["pq-gate-elf"]["target"], "sbpf-pq-gate")
            self.assertEqual(ex["pq-gate-elf"]["sbpf_version"], 3)
            corr = ex["pq-gate-correspondence"]
            self.assertIn(corr["label"], ("symbolic-checked", "replayed", "not_run"))
            if find_spec("z3") and find_spec("solders"):
                self.assertEqual(ex["pq-gate-matches-source"]["label"], "symbolic-checked")
                self.assertEqual(ex["pq-gate-litesvm"]["label"], "replayed")
                self.assertEqual(corr["label"], "symbolic-checked")
                self.assertEqual(corr["correspondence"]["grid"]["rows"], 512)
                for cid in ("C11", "C12"):
                    self.assertEqual(claims[cid]["status"], "supported", cid)

    def test_committed_receipt_is_valid(self):
        receipt = json.loads((EXAMPLE / "results" / "receipt.json").read_text())
        self.assertEqual(N.validate_receipt(receipt, note_dir=EXAMPLE), [])
        self.assertIn("## Claims", (EXAMPLE / "SOUNDNESS.md").read_text())

    def test_schema_file_names_the_profile(self):
        schema = json.loads((ROOT / "docs" / "schemas" / "crust-svm-research-v1.schema.json")
                            .read_text())
        self.assertEqual(schema["title"], N.PROFILE)
        recv = schema["$defs"]["receipt"]["properties"]["evidence"]["properties"]
        for cls in N.CLASSES:
            self.assertEqual(recv[cls]["items"]["properties"]["label"]["enum"],
                             list(N.LABELS[cls]))


if __name__ == "__main__":
    unittest.main()
