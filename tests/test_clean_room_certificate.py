"""Clean Room certificates are rebuilt from receipts. Drift, missing pairs, and extra claims are refused."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verify.artifact import SCOPE, receipt_bytes, verify_artifact
from verify import evidence_set as es
from verify.cu_report import analyze_elf, compare_reports, dumps

ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / "research-snapshot-pins.json").read_text(encoding="utf-8"))
BACKLOG = json.loads((ROOT / "research/clean-room/not-modelled.json").read_text(encoding="utf-8"))


def compile_counter():
    from compiler.sbpf_counter import compile_counter as emit
    return emit((ROOT / "native" / "examples" / "counter.crust").read_text(encoding="utf-8"))


def compile_hello():
    from compiler.sbpf_hello import compile_hello as emit
    return emit((ROOT / "native" / "examples" / "hello.crust").read_text(encoding="utf-8"))


class PinsAndBacklog(unittest.TestCase):
    def test_clean_room_merge_is_pinned(self):
        pin = PIN["snapshots"]["clawd-clean-room"]
        self.assertEqual(pin["repository"], "https://github.com/Solizardking/clawd-clean-room")
        self.assertEqual(pin["commit"], "79debaaaef8d2e4feb952385dcc9650aa77c294b")
        self.assertEqual(pin["full_tree"], "cee88676c765b79a7c9dacb893792bbdfd6802cf")
        self.assertEqual(es.CLEAN_ROOM_PIN["commit"], pin["commit"])
        self.assertEqual(es.CLEAN_ROOM_PIN["tree"], pin["full_tree"])

    def test_not_modelled_backlog_matches_artifact_scope(self):
        self.assertEqual([item["gap"] for item in BACKLOG["items"]], list(SCOPE["not_modelled"]))
        readme = (ROOT / "research/clean-room/README.md").read_text(encoding="utf-8")
        self.assertNotIn("after merge", readme)
        self.assertNotIn("proposal:", readme.lower())
        self.assertIn("79debaaaef8d2e4feb952385dcc9650aa77c294b", readme)
        for gap in SCOPE["not_modelled"]:
            self.assertIn(gap, readme)


class AxiomsAndVerdicts(unittest.TestCase):
    def test_print_axioms_parser(self):
        text = "\n".join([
            "'requires_pq' depends on axioms: [propext]",
            "live_rejected does not depend on any axioms",
            "noise",
        ])
        parsed = es.parse_print_axioms(text)
        self.assertEqual(parsed["requires_pq"], ["propext"])
        self.assertEqual(parsed["live_rejected"], [])
        qualified = es.parse_print_axioms("'Crust.PqShield.requires_pq' does not depend on any axioms\n")
        self.assertEqual(es.lean_obligations(qualified, ["requires_pq"])[0]["verdict"], "proved")
        with self.assertRaises(ValueError):
            es.parse_print_axioms(text + "\n'requires_pq' does not depend on any axioms\n")

    def test_sorry_and_unknown_are_never_proved(self):
        rows = es.lean_obligations({"t": ["propext", "sorryAx"], "u": ["custom"]}, ["t", "u", "missing"])
        self.assertEqual([row["verdict"] for row in rows], ["refuted", "unresolved", "unresolved"])
        receipt = {
            "schema": "crust/verify-artifact/v1",
            "elf_sha256": "a" * 64,
            "replay": {"status": "skipped", "reason": "replay disabled"},
            "symbolic": {"status": "unknown", "reason": "symbolic verification disabled"},
        }
        mapped = {row["id"]: row["verdict"] for row in es.artifact_obligations(receipt)}
        self.assertEqual(mapped["artifact.replay"], "not_run")
        self.assertEqual(mapped["artifact.symbolic"], "not_run")
        receipt["replay"] = {"status": "failed", "reason": "mismatch"}
        receipt["symbolic"] = {"status": "counterexample", "reason": "disagrees"}
        mapped = {row["id"]: row["verdict"] for row in es.artifact_obligations(receipt)}
        self.assertEqual(mapped["artifact.replay"], "refuted")
        self.assertEqual(mapped["artifact.symbolic"], "refuted")

    def test_gate_report_flags_sorry(self):
        report = {"files": [{"file": "PqShield.lean", "ok": False, "sorryAx": True}]}
        self.assertEqual(es.gate_obligation(report, "PqShield.lean")["verdict"], "refuted")
        report = {"files": [{"file": "PqShield.lean", "ok": True, "sorryAx": False}]}
        self.assertEqual(es.gate_obligation(report, "PqShield.lean")["verdict"], "proved")


class CertificateRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "counter.so").write_bytes(compile_counter())
        (self.root / "hello.so").write_bytes(compile_hello())
        (self.root / "axioms.txt").write_text(
            "'requires_pq' depends on axioms: [propext]\n"
            "'live_rejected' does not depend on any axioms\n",
            encoding="utf-8")
        (self.root / "PqShield.lean").write_text("-- fixture stand-in for a pinned Lean path\n", encoding="utf-8")
        receipt = verify_artifact(self.root / "counter.so", "counter", replay=False, symbolic=True, timeout_ms=15_000)
        (self.root / "counter.receipt.json").write_bytes(receipt_bytes(receipt))
        self.receipt = receipt

    def export(self, **more):
        args = dict(subject="counter smoke", elf="counter.so", abi="counter", root=self.root,
                    receipt="counter.receipt.json", replay=False, symbolic=True, timeout_ms=15_000)
        args.update(more)
        return es.export_clean_room(**args)

    def test_export_and_check_rebuild_the_same_rows(self):
        cert = self.export()
        raw = es.canonical_clean_room(cert)
        loaded = es.load_clean_room(raw)
        self.assertEqual(loaded["schema"], es.CLEAN_ROOM_SCHEMA)
        self.assertEqual(loaded["not_modelled"], list(SCOPE["not_modelled"]))
        self.assertEqual({row["kind"] for row in loaded["evidence"]["rows"]}, {"executable"})
        self.assertEqual(es.again_clean_room(loaded, root=self.root), [])
        self.assertIn("There is no overall verdict", es.show_clean_room(loaded))

    def test_tampered_elf_or_receipt_is_detected(self):
        cert = self.export()
        (self.root / "counter.so").write_bytes(compile_hello())
        wrong = es.again_clean_room(cert, root=self.root)
        self.assertTrue(any("elf hash differs" in item or "artifact" in item for item in wrong))

    def test_axioms_text_builds_a_model_row_apart_from_the_bytes(self):
        (self.root / "axioms.txt").write_text(
            "'Crust.PqShield.requires_pq' depends on axioms: [propext]\n"
            "'Crust.PqShield.live_rejected' does not depend on any axioms\n",
            encoding="utf-8")
        cert = self.export(lean="PqShield.lean", theorems=("requires_pq", "live_rejected"),
                           axioms_text="axioms.txt")
        kinds = [row["kind"] for row in cert["evidence"]["rows"]]
        self.assertEqual(sorted(kinds), ["executable", "model"])
        model = next(row for row in cert["evidence"]["rows"] if row["kind"] == "model")
        self.assertEqual([o["verdict"] for o in model["obligations"]], ["proved", "proved"])
        self.assertEqual(es.again_clean_room(cert, root=self.root, lean=False), [])
        (self.root / "axioms.txt").write_text("'requires_pq' depends on axioms: [sorryAx]\n", encoding="utf-8")
        wrong = es.again_clean_room(cert, root=self.root, lean=False)
        self.assertTrue(any("axioms_text hash differs" in item for item in wrong))

    def test_paired_reference_elf_requires_and_rechecks_cu_compare(self):
        compare = compare_reports(
            analyze_elf((self.root / "counter.so").read_bytes(), path="counter.so"),
            analyze_elf((self.root / "hello.so").read_bytes(), path="hello.so"),
        )
        (self.root / "pair.cu-compare.json").write_text(dumps(compare), encoding="utf-8")
        cert = self.export(reference_elf="hello.so", cu_compare="pair.cu-compare.json")
        self.assertEqual(cert["cu_compare"]["path"], "pair.cu-compare.json")
        self.assertEqual(es.again_clean_room(cert, root=self.root), [])
        broken = dict(compare)
        broken["delta"] = dict(compare["delta"], elf_bytes=0)
        (self.root / "pair.cu-compare.json").write_text(dumps(broken), encoding="utf-8")
        cert["cu_compare"] = es.file_pin("pair.cu-compare.json", self.root)[0]
        wrong = es.again_clean_room(cert, root=self.root)
        self.assertTrue(any("cu_compare" in item for item in wrong))

    def test_reference_without_compare_is_refused(self):
        with self.assertRaises(ValueError):
            self.export(reference_elf="hello.so")
        cert = self.export()
        cert["artifact"]["reference_elf"] = es.file_pin("hello.so", self.root)[0]
        self.assertTrue(es.clean_room_problems(cert))

    def test_not_modelled_drift_and_unknown_fields_are_refused(self):
        with self.assertRaises(ValueError):
            self.export(replay=True)
        cert = self.export()
        cert["not_modelled"] = ["compute units"]
        self.assertTrue(any("not_modelled" in item for item in es.clean_room_problems(cert)))
        cert = self.export()
        cert["verified"] = True
        self.assertTrue(es.clean_room_problems(cert))
        raw = es.canonical_clean_room(self.export())
        with self.assertRaises(ValueError):
            es.load_clean_room(raw + b"\n")

    def test_cli_make_and_check(self):
        out = self.root / "certificate.json"
        code = es.main([
            "make", str(out), "--preset", "clean-room", "--root", str(self.root),
            "--subject", "cli counter", "--elf", "counter.so", "--abi", "counter",
            "--receipt", "counter.receipt.json", "--no-replay", "--timeout-ms", "15000",
        ])
        self.assertEqual(code, 0)
        loaded = es.load_clean_room(out.read_bytes())
        self.assertEqual(es.again_clean_room(loaded, root=self.root), [])
        check = es.main(["check", str(out), "--root", str(self.root)])
        # Replay was skipped, so the certificate is rebuilt but not every obligation is proved.
        self.assertEqual(check, 1)
        verdicts = {o["id"]: o["verdict"] for o in loaded["evidence"]["rows"][0]["obligations"]}
        self.assertEqual(verdicts["artifact.replay"], "not_run")
        self.assertEqual(verdicts["artifact.symbolic"], "proved")


class ExistingEvidenceSetStillLoads(unittest.TestCase):
    def test_demo_set_is_unchanged(self):
        raw = (ROOT / "examples/evidence-set/agent_budget.json").read_bytes()
        data = es.load_any(raw)
        self.assertEqual(data["schema"], es.SCHEMA)
        self.assertEqual(es.canonical(data), raw)


class ReviewRegressions(unittest.TestCase):
    """Regressions for the Codex review of the Clean Room preset."""

    setUp = CertificateRoundTrip.setUp
    export = CertificateRoundTrip.export

    def run_cli(self, *args, cwd):
        return subprocess.run(
            [sys.executable, "-m", "verify.evidence_set", *map(str, args)],
            cwd=cwd, env=dict(os.environ, PYTHONPATH=str(ROOT)),
            capture_output=True, text=True, timeout=300)

    def test_make_without_receipt_builds_and_pins_the_receipt(self):
        out = self.root / "auto.json"
        done = self.run_cli(
            "make", out, "--preset", "clean-room", "--root", self.root,
            "--subject", "auto receipt", "--elf", "counter.so", "--abi", "counter",
            "--no-replay", "--timeout-ms", "15000", cwd=ROOT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        loaded = es.load_clean_room(out.read_bytes())
        receipt_path = self.root / loaded["artifact"]["receipt"]["path"]
        self.assertTrue(receipt_path.is_file())
        self.assertEqual(json.loads(receipt_path.read_text(encoding="utf-8"))["schema"], "crust/verify-artifact/v1")
        self.assertEqual(loaded["artifact"]["receipt"], es.file_pin(receipt_path, self.root)[0])
        self.assertEqual(es.again_clean_room(loaded, root=self.root), [])

    def test_relative_custom_abi_and_spec_resolve_against_root(self):
        profile = json.loads((ROOT / "verify/profiles/counter.abi.json").read_text(encoding="utf-8"))
        spec = profile.pop("spec")
        (self.root / "local-profile.json").write_text(json.dumps(profile), encoding="utf-8")
        (self.root / "local-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        elsewhere = Path(other.name)
        for abi, extra in (("local-profile.json", {}), ("local-profile.json", {"spec": "local-spec.json"})):
            with self.subTest(abi=abi, extra=extra):
                # Codex case: exported with an existing receipt made from the custom ABI under the root.
                kw = dict(extra)
                if 'spec' in kw:
                    kw['spec'] = str(self.root / kw['spec'])
                receipt = verify_artifact(self.root / 'counter.so', str(self.root / abi), replay=False,
                                          symbolic=True, timeout_ms=15_000, **kw)
                (self.root / 'custom.receipt.json').write_bytes(receipt_bytes(receipt))
                cert = self.export(abi=abi, receipt='custom.receipt.json', **extra)
                self.assertEqual(cert["artifact"]["abi"], abi)
                previous = os.getcwd()
                os.chdir(elsewhere)
                try:
                    wrong = es.again_clean_room(cert, root=self.root)
                finally:
                    os.chdir(previous)
                self.assertEqual(wrong, [])
                path = self.root / "custom.json"
                path.write_bytes(es.canonical_clean_room(cert))
                done = self.run_cli("check", path, "--root", self.root, cwd=elsewhere)
                self.assertNotIn("unknown ABI profile", done.stdout + done.stderr)
                self.assertNotIn("unknown specification", done.stdout + done.stderr)
                self.assertIn("Done again on this machine: the same", done.stdout)
        # Built-in names are still names, even if a file with that name sits under the root.
        self.assertEqual(es._profile_input("counter", self.root), "counter")

    def test_changed_per_side_cu_bounds_are_detected_when_delta_is_unchanged(self):
        compare = compare_reports(
            analyze_elf((self.root / "counter.so").read_bytes(), path="counter.so"),
            analyze_elf((self.root / "hello.so").read_bytes(), path="hello.so"),
        )
        (self.root / "pair.cu-compare.json").write_text(dumps(compare), encoding="utf-8")
        cert = self.export(reference_elf="hello.so", cu_compare="pair.cu-compare.json")
        self.assertEqual(es.again_clean_room(cert, root=self.root), [])
        for field in ("max", "min"):
            with self.subTest(field=field):
                stale = json.loads(json.dumps(compare))
                stale["left"]["cu"][field] += 7
                stale["right"]["cu"][field] += 7
                self.assertEqual(stale["delta"], compare["delta"])
                (self.root / "pair.cu-compare.json").write_text(dumps(stale), encoding="utf-8")
                pinned = dict(cert, cu_compare=es.file_pin("pair.cu-compare.json", self.root)[0])
                wrong = es.again_clean_room(pinned, root=self.root)
                self.assertTrue(any("cu_compare left.cu differs" in item for item in wrong), wrong)
                self.assertTrue(any("cu_compare right.cu differs" in item for item in wrong), wrong)
        # A changed per-side path alone is presentation and still re-checks.
        moved = json.loads(json.dumps(compare))
        moved["left"]["path"] = "/elsewhere/counter.so"
        (self.root / "pair.cu-compare.json").write_text(dumps(moved), encoding="utf-8")
        pinned = dict(cert, cu_compare=es.file_pin("pair.cu-compare.json", self.root)[0])
        self.assertEqual(es.again_clean_room(pinned, root=self.root), [])

    def test_cu_compare_receipt_with_asm_rechecks_and_edited_asm_is_detected(self):
        compare = compare_reports(
            analyze_elf((self.root / "counter.so").read_bytes(), path="counter.so", include_asm=True),
            analyze_elf((self.root / "hello.so").read_bytes(), path="hello.so", include_asm=True),
        )
        self.assertIn("asm", compare["left"])
        (self.root / "pair.cu-compare.json").write_text(dumps(compare), encoding="utf-8")
        # Codex regression: a valid --asm receipt was refused with left.asm / right.asm differs.
        cert = self.export(reference_elf="hello.so", cu_compare="pair.cu-compare.json")
        self.assertEqual(es.again_clean_room(cert, root=self.root), [])
        for side in ("left", "right"):
            with self.subTest(side=side):
                edited = json.loads(json.dumps(compare))
                edited[side]["asm"][0] = edited[side]["asm"][0] + "  # edited"
                (self.root / "pair.cu-compare.json").write_text(dumps(edited), encoding="utf-8")
                pinned = dict(cert, cu_compare=es.file_pin("pair.cu-compare.json", self.root)[0])
                wrong = es.again_clean_room(pinned, root=self.root)
                self.assertTrue(any(f"cu_compare {side}.asm differs" in item for item in wrong), wrong)
        # A listing added to a receipt saved without --asm is checked against the decoded bytes.
        plain = compare_reports(
            analyze_elf((self.root / "counter.so").read_bytes(), path="counter.so"),
            analyze_elf((self.root / "hello.so").read_bytes(), path="hello.so"),
        )
        forged = json.loads(json.dumps(plain))
        forged["left"]["asm"] = ["   0  forged"]
        (self.root / "pair.cu-compare.json").write_text(dumps(forged), encoding="utf-8")
        pinned = dict(cert, cu_compare=es.file_pin("pair.cu-compare.json", self.root)[0])
        self.assertTrue(any("cu_compare left.asm differs" in item
                            for item in es.again_clean_room(pinned, root=self.root)))

    def test_edited_file_backed_spec_or_abi_is_detected_when_the_receipt_is_unchanged(self):
        profile = json.loads((ROOT / "verify/profiles/counter.abi.json").read_text(encoding="utf-8"))
        spec = profile.pop("spec")
        (self.root / "embedded-profile.json").write_text(json.dumps(dict(profile, spec=spec)), encoding="utf-8")
        (self.root / "local-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        # Same specification name, different predicate text that accepts the same inputs.
        edited_spec = json.loads(json.dumps(spec))
        edited_spec["accept"] = {"and": [spec["accept"]]}

        receipt = verify_artifact(self.root / "counter.so", "counter", spec=str(self.root / "local-spec.json"),
                                  replay=False, symbolic=True, timeout_ms=15_000)
        (self.root / "custom.receipt.json").write_bytes(receipt_bytes(receipt))
        cert = self.export(spec="local-spec.json", receipt="custom.receipt.json")
        self.assertIsNone(cert["artifact"]["abi_file"])
        self.assertEqual(cert["artifact"]["spec_file"], es.file_pin("local-spec.json", self.root)[0])
        self.assertEqual(es.again_clean_room(cert, root=self.root), [])
        (self.root / "local-spec.json").write_text(json.dumps(edited_spec), encoding="utf-8")
        again = verify_artifact(self.root / "counter.so", "counter", spec=str(self.root / "local-spec.json"),
                                replay=False, symbolic=True, timeout_ms=15_000)
        self.assertEqual(receipt_bytes(again), receipt_bytes(receipt))
        self.assertIn("spec_file hash differs", es.again_clean_room(cert, root=self.root))

        receipt = verify_artifact(self.root / "counter.so", str(self.root / "embedded-profile.json"),
                                  replay=False, symbolic=True, timeout_ms=15_000)
        (self.root / "custom.receipt.json").write_bytes(receipt_bytes(receipt))
        cert = self.export(abi="embedded-profile.json", receipt="custom.receipt.json")
        self.assertEqual(cert["artifact"]["abi_file"], es.file_pin("embedded-profile.json", self.root)[0])
        self.assertIsNone(cert["artifact"]["spec_file"])
        self.assertEqual(es.again_clean_room(cert, root=self.root), [])
        embedded = json.loads((self.root / "embedded-profile.json").read_text(encoding="utf-8"))
        embedded["spec"] = edited_spec
        (self.root / "embedded-profile.json").write_text(json.dumps(embedded), encoding="utf-8")
        again = verify_artifact(self.root / "counter.so", str(self.root / "embedded-profile.json"),
                                replay=False, symbolic=True, timeout_ms=15_000)
        self.assertEqual(receipt_bytes(again), receipt_bytes(receipt))
        self.assertIn("abi_file hash differs", es.again_clean_room(cert, root=self.root))

        # Dropping the pin does not hide the file, and a built-in ABI stays unpinned.
        cert["artifact"]["abi_file"] = None
        self.assertIn("abi_file differs", es.again_clean_room(cert, root=self.root))
        builtin = self.export()
        self.assertIsNone(builtin["artifact"]["abi_file"])
        self.assertIsNone(builtin["artifact"]["spec_file"])
        self.assertEqual(es.again_clean_room(builtin, root=self.root), [])

    def test_kernel_audit_verdicts_are_matched_by_theorem(self):
        from unittest import mock
        (self.root / "axioms.txt").write_text(
            "'Crust.PqShield.requires_pq' depends on axioms: [propext]\n"
            "'Crust.PqShield.live_rejected' depends on axioms: [sorryAx]\n",
            encoding="utf-8")
        cert = self.export(lean="PqShield.lean", theorems=("requires_pq", "live_rejected"),
                           axioms_text="axioms.txt")
        model = next(row for row in cert["evidence"]["rows"] if row["kind"] == "model")
        self.assertEqual({o["id"]: o["verdict"] for o in model["obligations"]},
                         {"requires_pq": "proved", "live_rejected": "refuted"})

        def audit_returning(verdicts):
            def fake(path, theorems, root=None, lean=None):
                return {"kind": "model", "obligations": [
                    {"id": name, "verdict": verdicts[name]} for name in theorems]}
            return fake

        same = {"Crust.PqShield.requires_pq": "proved", "Crust.PqShield.live_rejected": "refuted"}
        with mock.patch.object(es, "model_row", audit_returning(same)):
            self.assertEqual(es.again_clean_room(cert, root=self.root, lean="/fake/lean"), [])
        # Same multiset of verdicts, swapped between the two theorems.
        swapped = {"Crust.PqShield.requires_pq": "refuted", "Crust.PqShield.live_rejected": "proved"}
        with mock.patch.object(es, "model_row", audit_returning(swapped)):
            wrong = es.again_clean_room(cert, root=self.root, lean="/fake/lean")
        self.assertTrue(any(item.startswith("Lean kernel audit differs from the pinned #print axioms log")
                            for item in wrong), wrong)
        self.assertTrue(any("requires_pq" in item and "live_rejected" in item for item in wrong), wrong)

    def test_readme_paired_example_does_not_shadow_stdlib_token(self):
        readme = (ROOT / "research/clean-room/README.md").read_text(encoding="utf-8")
        self.assertNotIn(" token.so", readme)
        self.assertIn("program.so", readme)


if __name__ == "__main__":
    unittest.main()
