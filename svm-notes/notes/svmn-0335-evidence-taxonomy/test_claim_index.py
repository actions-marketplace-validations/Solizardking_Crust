"""Deterministic unit tests for the SVMN-0335 claim-index validator (stdlib only)."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

NOTE_DIR = Path(__file__).resolve().parent
REPO_ROOT = NOTE_DIR.parents[2]
VALIDATOR = NOTE_DIR / "validator.py"
CLAIMS = NOTE_DIR / "claims.json"
RESULTS = NOTE_DIR / "results.json"
BROKEN_DIR = NOTE_DIR / "broken"


def run_validator(index_path: Path, repo_root: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(VALIDATOR), str(index_path), "--repo-root", str(repo_root)],
        capture_output=True,
        text=True,
        check=False,
    )


def load_claims() -> dict:
    return json.loads(CLAIMS.read_text(encoding="utf-8"))


def load_validator_module():
    spec = importlib.util.spec_from_file_location("validator", VALIDATOR)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ClaimIndexValidatorTests(unittest.TestCase):
    def write_temp_json(self, tmp: str, name: str, data: object) -> Path:
        path = Path(tmp) / name
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return path

    def test_valid_index_passes(self) -> None:
        proc = run_validator(CLAIMS)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertTrue(out["valid"])
        self.assertEqual(out["claims_checked"], 8)
        self.assertEqual(out["errors"], [])
        self.assertEqual(
            out["classes"],
            {
                "author-reported": 2,
                "compiled-program": 2,
                "fixture": 2,
                "model": 2,
            },
        )

    def test_results_json_matches_fresh_validator_output(self) -> None:
        proc = run_validator(CLAIMS)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertEqual(RESULTS.read_text(encoding="utf-8"), proc.stdout)

    def test_validator_output_is_deterministic(self) -> None:
        first = run_validator(CLAIMS)
        second = run_validator(CLAIMS)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(second.returncode, 0)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.stderr, second.stderr)

    def test_broken_examples_rejected_with_expected_claim_ids(self) -> None:
        cases = [
            ("missing-class.json", {"SVMN-0335-C05"}, {"missing_field"}),
            ("missing-scope.json", {"SVMN-0335-C03"}, {"invalid_value"}),
            ("missing-pin.json", {"SVMN-0335-C01"}, {"missing_field"}),
            ("swapped-citations.json", {"SVMN-0335-C03", "SVMN-0335-C04"}, {"expected_mismatch"}),
            ("mislabelled-fixture.json", {"SVMN-0335-C05"}, {"kind_class_mismatch"}),
            (
                "author-reported-as-replayed.json",
                {"SVMN-0335-C07"},
                {"author_reported_replayed", "author_reported_replay_command"},
            ),
        ]
        for filename, expected_ids, expected_codes in cases:
            with self.subTest(fixture=filename):
                proc = run_validator(BROKEN_DIR / filename)
                self.assertEqual(proc.returncode, 1, msg=f"{filename}: {proc.stdout}")
                out = json.loads(proc.stdout)
                self.assertFalse(out["valid"])
                seen_ids = {err["claim_id"] for err in out["errors"]}
                seen_codes = {err["code"] for err in out["errors"]}
                self.assertTrue(
                    expected_ids.issubset(seen_ids),
                    msg=f"{filename}: expected claim ids {expected_ids}, got {seen_ids}",
                )
                self.assertTrue(
                    expected_codes.issubset(seen_codes),
                    msg=f"{filename}: expected codes {expected_codes}, got {seen_codes}",
                )

    def test_duplicate_json_key_rejected(self) -> None:
        text = CLAIMS.read_text(encoding="utf-8")
        # Introduce a nested duplicate key via Unicode escape on note_id.
        dup = text.replace('"note_id": "SVMN-0335",', '"note_id": "SVMN-0335",\n  "note_\\u0069d": "SVMN-0335",', 1)
        self.assertNotEqual(dup, text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dup.json"
            path.write_text(dup, encoding="utf-8")
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        self.assertTrue(any(err["code"] == "invalid_json" for err in out["errors"]))

    def test_non_finite_number_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][4]["source"]["expected"]["generated_cases_passed"] = float("nan")
        raw = json.dumps(doc, allow_nan=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nan.json"
            path.write_text(raw, encoding="utf-8")
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        self.assertTrue(any(err["code"] == "invalid_json" for err in out["errors"]))

    def test_overflowing_float_in_index_rejected(self) -> None:
        for literal in ("1e500", "-1e500"):
            with self.subTest(literal=literal):
                text = CLAIMS.read_text(encoding="utf-8")
                bad = text.replace('"generated_cases_passed": 50733', f'"generated_cases_passed": {literal}', 1)
                self.assertNotEqual(bad, text)
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "overflow.json"
                    path.write_text(bad, encoding="utf-8")
                    proc = run_validator(path)
                self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
                out = json.loads(proc.stdout)
                self.assertFalse(out["valid"])
                self.assertTrue(any(err["code"] == "invalid_json" for err in out["errors"]))

    def test_overflowing_float_in_cited_json_rejected(self) -> None:
        for literal in ("1e500", "-1e500"):
            with self.subTest(literal=literal):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp) / "repo"
                    root.mkdir()
                    cited = root / "overflow-cited.json"
                    raw = f'{{"status": "pass", "value": {literal}}}\n'.encode("utf-8")
                    cited.write_bytes(raw)
                    doc = load_claims()
                    c05 = copy.deepcopy(doc["claims"][4])
                    c05["source"]["path"] = "overflow-cited.json"
                    c05["source"]["sha256"] = hashlib.sha256(raw).hexdigest()
                    c05["source"]["locator"] = {"type": "json_pointer", "pointer": ""}
                    c05["source"]["expected"] = {"status": "pass"}
                    doc["claims"] = [c05]
                    doc["unresolved"] = []
                    idx_path = self.write_temp_json(tmp, "overflow-cited-index.json", doc)
                    proc = run_validator(idx_path, repo_root=root)
                self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
                out = json.loads(proc.stdout)
                self.assertFalse(out["valid"])
                self.assertTrue(
                    any(
                        err["claim_id"] == "SVMN-0335-C05" and err["code"] == "cited_json_invalid"
                        for err in out["errors"]
                    )
                )

    def test_finite_float_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            cited = root / "float-cited.json"
            raw = b'{"status": "pass", "ratio": 0.1}\n'
            cited.write_bytes(raw)
            doc = load_claims()
            c05 = copy.deepcopy(doc["claims"][4])
            c05["source"]["path"] = "float-cited.json"
            c05["source"]["sha256"] = hashlib.sha256(raw).hexdigest()
            c05["source"]["locator"] = {"type": "json_pointer", "pointer": ""}
            c05["source"]["expected"] = {"status": "pass", "ratio": 0.1}
            doc["claims"] = [c05]
            doc["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "float-index.json", doc)
            proc = run_validator(idx_path, repo_root=root)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertTrue(json.loads(proc.stdout)["valid"])

    def test_sha256_mismatch_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["source"]["sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "bad-sha.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C01" and err["code"] == "sha256_mismatch" for err in out["errors"])
        )

    def test_unknown_field_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["extra_field"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "unknown.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C01" and err["code"] == "unknown_field" for err in out["errors"])
        )

    def test_unknown_evidence_class_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["evidence_class"] = "hearsay"
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "bad-class.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(
                err["claim_id"] == "SVMN-0335-C01" and err["code"] == "invalid_evidence_class"
                for err in out["errors"]
            )
        )

    def test_model_without_checker_result_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["verification"]["checker_result"] = None
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "no-checker-result.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(
                err["claim_id"] == "SVMN-0335-C01" and err["code"] == "model_checker_result_required"
                for err in out["errors"]
            )
        )

    def test_bool_is_not_int_for_expected_or_line_range(self) -> None:
        doc = load_claims()
        doc["claims"][5]["source"]["expected"]["passed"] = True
        doc["claims"][7]["source"]["locator"]["start"] = True
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "bool-int.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C06" and err["code"] == "expected_mismatch" for err in out["errors"])
        )
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C08" and err["code"] == "invalid_value" for err in out["errors"])
        )

    def test_path_traversal_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["source"]["path"] = "../outside.json"
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "escape.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C01" and err["code"] == "invalid_source_path" for err in out["errors"])
        )

    def test_enametoolong_source_path_rejected_without_aborting(self) -> None:
        doc = load_claims()
        c01 = copy.deepcopy(doc["claims"][0])
        c01["source"]["path"] = ("a" * 300) + ".json"
        c05 = copy.deepcopy(doc["claims"][4])
        c05["source"]["sha256"] = "0" * 64
        doc["claims"] = [c01, c05]
        doc["unresolved"] = [u for u in doc["unresolved"] if u["related_claim"] == "SVMN-0335-C01"]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "enametoolong.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        self.assertEqual(out["claims_checked"], 2)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C01" and err["code"] == "invalid_source_path" for err in out["errors"]),
            msg=out["errors"],
        )
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C05" and err["code"] == "sha256_mismatch" for err in out["errors"]),
            msg=out["errors"],
        )

    def test_mismatch_claim_requires_unresolved_entry(self) -> None:
        doc = load_claims()
        c05 = copy.deepcopy(doc["claims"][4])
        c05["verification"]["citation_status"] = "mismatch"
        doc["claims"][4] = c05
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "unresolved-missing.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        c05_codes = {err["code"] for err in out["errors"] if err["claim_id"] == "SVMN-0335-C05"}
        self.assertIn("unresolved_missing", c05_codes)
        self.assertIn("citation_not_supports", c05_codes)

    def test_mismatch_and_unverifiable_with_unresolved_still_rejected(self) -> None:
        for bad_status in ("mismatch", "unverifiable"):
            with self.subTest(citation_status=bad_status):
                doc = load_claims()
                c05 = copy.deepcopy(doc["claims"][4])
                c05["verification"]["citation_status"] = bad_status
                doc["claims"][4] = c05
                doc["unresolved"].append(
                    {
                        "id": "SVMN-0335-U99",
                        "related_claim": "SVMN-0335-C05",
                        "reason": "Deliberate test unresolved entry for non-supports status.",
                    }
                )
                with tempfile.TemporaryDirectory() as tmp:
                    path = self.write_temp_json(tmp, f"{bad_status}.json", doc)
                    proc = run_validator(path)
                self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
                out = json.loads(proc.stdout)
                self.assertFalse(out["valid"])
                c05_codes = {err["code"] for err in out["errors"] if err["claim_id"] == "SVMN-0335-C05"}
                self.assertIn("citation_not_supports", c05_codes)
                self.assertNotIn("unresolved_missing", c05_codes)

    def test_symlink_loop_in_source_path_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            loop = root / "loop.json"
            try:
                loop.symlink_to(loop)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            doc = load_claims()
            c05 = copy.deepcopy(doc["claims"][4])
            c05["source"]["path"] = "loop.json"
            doc["claims"] = [c05]
            doc["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "loop-index.json", doc)
            proc = run_validator(idx_path, repo_root=root)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C05" and err["code"] == "invalid_source_path" for err in out["errors"])
        )

    def test_symlink_escape_outside_repo_root_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            outside = Path(tmp) / "outside.json"
            raw = b'{"status": "pass"}\n'
            outside.write_bytes(raw)
            escape = root / "escape.json"
            try:
                escape.symlink_to(outside)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            doc = load_claims()
            c05 = copy.deepcopy(doc["claims"][4])
            c05["source"]["path"] = "escape.json"
            c05["source"]["sha256"] = hashlib.sha256(raw).hexdigest()
            c05["source"]["expected"] = {"status": "pass"}
            doc["claims"] = [c05]
            doc["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "escape-index.json", doc)
            proc = run_validator(idx_path, repo_root=root)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C05" and err["code"] == "invalid_source_path" for err in out["errors"])
        )

    def test_symlink_loop_repo_root_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_root = Path(tmp) / "bad-root"
            try:
                bad_root.symlink_to(bad_root)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            proc = run_validator(CLAIMS, repo_root=bad_root)
        self.assertEqual(proc.returncode, 2, msg=proc.stderr + proc.stdout)
        self.assertEqual(proc.stdout, "")
        self.assertNotEqual(proc.stderr.strip(), "")

    def test_invalid_utf8_line_range_does_not_poison_cache_or_skip_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            bad_text = root / "bad.txt"
            raw = b"ok\n\xff\xfeinvalid\n"
            bad_text.write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()

            doc = load_claims()
            c08a = copy.deepcopy(doc["claims"][7])
            c08a["id"] = "SVMN-0335-C08"
            c08a["source"]["path"] = "bad.txt"
            c08a["source"]["sha256"] = sha
            c08a["source"]["locator"] = {"type": "line_range", "start": 1, "end": 2}
            c08a["source"]["expected"] = {"contains": ["ok"]}
            c08a["verification"]["replay_status"] = "replayed_pass"
            c08a["verification"]["replay_command"] = "true"

            c08b = copy.deepcopy(c08a)
            c08b["id"] = "SVMN-0335-C09"

            doc["claims"] = [c08a, c08b]
            doc["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "bad-utf8.json", doc)
            proc = run_validator(idx_path, repo_root=root)

        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertFalse(out["valid"])
        expected = {
            "cited_text_invalid",
            "author_reported_replayed",
            "author_reported_replay_command",
        }
        for cid in ("SVMN-0335-C08", "SVMN-0335-C09"):
            codes = {err["code"] for err in out["errors"] if err["claim_id"] == cid}
            self.assertEqual(codes, expected, msg=f"{cid}: {out['errors']}")

    def test_compiled_program_missing_expected_elf_sha256_rejected(self) -> None:
        doc = load_claims()
        del doc["claims"][2]["source"]["expected"]["elf_sha256"]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "missing-elf-sha.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(
                err["claim_id"] == "SVMN-0335-C03" and err["code"] == "compiled_program_expected_missing"
                for err in out["errors"]
            )
        )

    def test_author_reported_not_run_with_replay_command_rejected(self) -> None:
        doc = load_claims()
        self.assertEqual(doc["claims"][6]["verification"]["replay_status"], "not_run")
        doc["claims"][6]["verification"]["replay_command"] = "echo fake"
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "author-cmd.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        c07_codes = {err["code"] for err in out["errors"] if err["claim_id"] == "SVMN-0335-C07"}
        self.assertIn("author_reported_replay_command", c07_codes)
        self.assertNotIn("author_reported_replayed", c07_codes)

    def test_duplicate_keys_in_cited_json_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            cited = root / "dup-cited.json"
            raw = b'{"status": "pass", "status": "fail"}\n'
            cited.write_bytes(raw)
            doc = load_claims()
            c05 = copy.deepcopy(doc["claims"][4])
            c05["source"]["path"] = "dup-cited.json"
            c05["source"]["sha256"] = hashlib.sha256(raw).hexdigest()
            c05["source"]["locator"] = {"type": "json_pointer", "pointer": ""}
            c05["source"]["expected"] = {"status": "pass"}
            doc["claims"] = [c05]
            doc["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "dup-cited-index.json", doc)
            proc = run_validator(idx_path, repo_root=root)
        self.assertEqual(proc.returncode, 1, msg=proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C05" and err["code"] == "cited_json_invalid" for err in out["errors"])
        )

    def test_line_splitting_ignores_u2028_and_handles_crlf_lf_cr(self) -> None:
        validator_mod = load_validator_module()
        self.assertEqual(validator_mod._split_lines_strict(""), [])
        self.assertEqual(validator_mod._split_lines_strict("a\n"), ["a"])
        self.assertEqual(validator_mod._split_lines_strict("a\r\n"), ["a"])
        self.assertEqual(validator_mod._split_lines_strict("a\r"), ["a"])
        self.assertEqual(validator_mod._split_lines_strict("a\n\n"), ["a", ""])
        self.assertEqual(validator_mod._split_lines_strict("\n"), [""])
        self.assertEqual(validator_mod._split_lines_strict("a\nb\rc\r\nd"), ["a", "b", "c", "d"])
        self.assertEqual(validator_mod._split_lines_strict("a\u2028b\u2029c\x85d\x0be\x0cf\n"), ["a\u2028b\u2029c\x85d\x0be\x0cf"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            u2028_file = root / "u2028.txt"
            raw = "first\u2028second\n".encode("utf-8")
            u2028_file.write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()

            doc = load_claims()
            c08 = copy.deepcopy(doc["claims"][7])
            c08["source"]["path"] = "u2028.txt"
            c08["source"]["sha256"] = sha
            c08["source"]["locator"] = {"type": "line_range", "start": 1, "end": 1}
            c08["source"]["expected"] = {"contains": ["first\u2028second"]}
            doc["claims"] = [c08]
            doc["unresolved"] = []
            ok_path = self.write_temp_json(tmp, "u2028-ok.json", doc)
            ok_proc = run_validator(ok_path, repo_root=root)
            self.assertEqual(ok_proc.returncode, 0, msg=ok_proc.stderr + ok_proc.stdout)

            doc["claims"][0]["source"]["locator"]["end"] = 2
            oob_path = self.write_temp_json(tmp, "u2028-oob.json", doc)
            oob_proc = run_validator(oob_path, repo_root=root)
            self.assertEqual(oob_proc.returncode, 1, msg=oob_proc.stderr + oob_proc.stdout)
            oob_out = json.loads(oob_proc.stdout)
            self.assertTrue(
                any(
                    err["claim_id"] == "SVMN-0335-C08"
                    and err["code"] == "locator_error"
                    and "1 lines" in err["message"]
                    for err in oob_out["errors"]
                )
            )

    def test_schema_pointer_regex_and_line_range_expected(self) -> None:
        schema = json.loads((NOTE_DIR / "claim-index.schema.json").read_text(encoding="utf-8"))
        locator_one_of = schema["$defs"]["claim"]["properties"]["source"]["properties"]["locator"]["oneOf"]
        pointer_pattern = locator_one_of[0]["properties"]["pointer"]["pattern"]
        pat = re.compile(pointer_pattern)
        for valid_ptr in ("", "/", "/a", "/a/b", "/a~1b/m~0n/k~01", "//"):
            with self.subTest(valid_ptr=valid_ptr):
                self.assertIsNotNone(pat.fullmatch(valid_ptr))
        for invalid_ptr in ("a", "/~", "/~2", "/a~x", "/~0~"):
            with self.subTest(invalid_ptr=invalid_ptr):
                self.assertIsNone(pat.fullmatch(invalid_ptr))

        all_of = schema["$defs"]["claim"]["allOf"]
        line_range_rules = [
            rule
            for rule in all_of
            if rule.get("if", {})
            .get("properties", {})
            .get("source", {})
            .get("properties", {})
            .get("locator", {})
            .get("properties", {})
            .get("type", {})
            .get("const")
            == "line_range"
        ]
        self.assertEqual(len(line_range_rules), 1)
        expected_schema = line_range_rules[0]["then"]["properties"]["source"]["properties"]["expected"]
        self.assertFalse(expected_schema["additionalProperties"])
        self.assertEqual(expected_schema["required"], ["contains"])
        contains_schema = expected_schema["properties"]["contains"]
        self.assertEqual(contains_schema["minItems"], 1)
        self.assertEqual(contains_schema["items"]["pattern"], r"\S")

        cit_schema = schema["$defs"]["claim"]["properties"]["verification"]["properties"]["citation_status"]
        self.assertIn("citation_not_supports", cit_schema["description"])

        checked = 0
        missing: list[str] = []

        def walk(node: object, path: str = "$") -> None:
            nonlocal checked
            if isinstance(node, dict):
                node_type = node.get("type")
                is_string = node_type == "string" or (isinstance(node_type, list) and "string" in node_type)
                if is_string and node.get("minLength") == 1:
                    checked += 1
                    if node.get("pattern") != r"\S":
                        missing.append(path)
                for key, value in node.items():
                    walk(value, f"{path}.{key}")
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    walk(item, f"{path}[{idx}]")

        walk(schema)
        self.assertGreater(checked, 0)
        self.assertEqual(missing, [], msg=f"minLength:1 string definitions missing pattern \\S: {missing}")

    def test_fixture_replayed_pass_requires_command(self) -> None:
        doc = load_claims()
        doc["claims"][4]["verification"]["replay_command"] = None
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "no-replay-cmd.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(
                err["claim_id"] == "SVMN-0335-C05" and err["code"] == "replay_command_required"
                for err in out["errors"]
            )
        )

    def test_pin_mismatch_rejected(self) -> None:
        doc = load_claims()
        doc["claims"][0]["source"]["pinned_revision"] = "b" * 40
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_temp_json(tmp, "pin-mismatch.json", doc)
            proc = run_validator(path)
        self.assertEqual(proc.returncode, 1)
        out = json.loads(proc.stdout)
        self.assertTrue(
            any(err["claim_id"] == "SVMN-0335-C01" and err["code"] == "pin_mismatch" for err in out["errors"])
        )

    def test_missing_index_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_validator(Path(tmp) / "does-not-exist.json")
        self.assertEqual(proc.returncode, 2)

    def test_json_pointer_rfc6901_unescaping(self) -> None:
        validator_mod = load_validator_module()

        doc = {"a/b": {"m~n": {"status": "pass", "k~1": 7}}}
        self.assertEqual(validator_mod.resolve_json_pointer(doc, "/a~1b/m~0n/k~01"), 7)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cited = root / "cited.json"
            raw = (json.dumps(doc, indent=2) + "\n").encode("utf-8")
            cited.write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()
            index = load_claims()
            c05 = copy.deepcopy(index["claims"][4])
            c05["source"]["path"] = "cited.json"
            c05["source"]["sha256"] = sha
            c05["source"]["locator"] = {"type": "json_pointer", "pointer": "/a~1b/m~0n"}
            c05["source"]["expected"] = {"status": "pass", "k~1": 7}
            index["claims"] = [c05]
            index["unresolved"] = []
            idx_path = self.write_temp_json(tmp, "unescape.json", index)
            proc = run_validator(idx_path, repo_root=root)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        self.assertTrue(json.loads(proc.stdout)["valid"])


if __name__ == "__main__":
    unittest.main()
