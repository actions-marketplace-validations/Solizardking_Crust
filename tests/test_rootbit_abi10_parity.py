"""ABI 1.0 rejection corpus, differential check.py parity, and negative controls."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from compiler.abi_manifest import load_manifest
from compiler.anchor_idl import AnchorIdlError
from compiler.rootbit_abi import validate_rootbit_abi
from tests.test_rootbit_abi_fixture import run_cli

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "rootbit-abi-1"
V1 = FIXTURES / "v1"
V2 = FIXTURES / "v2"
NEG_DIR = FIXTURES / "abi-1.0-negative"
CORPUS_PATH = NEG_DIR / "corpus.json"
RECEIPT_PATH = NEG_DIR / "receipt.json"

PINNED_ROOTBIT_HASHES = {
    "check.py": "e6549b3d99f002708e51ae5056f5ca53035d2b26e45124a6ac0dc3f7d918aad7",
    "schema.json": "2b671725a62a65aca23557288bf3c02361dadca3fa7f6fd02da20f3bd378ad8f",
}

PINNED_FIXTURE_HASHES = {
    "v1/manifest.rootbit-abi-1.json": "dd1a7b9fb92949ed39465b86225740af4f23bc59a73720c15f2fd1edd1374a11",
    "v1/expected-vectors.json": "aafef828db1b7bfcd174f3e6a0027bb99851c6cd04321230ea7128d6405c4644",
    "v2/manifest.rootbit-abi-1.json": "5e0403671df2250ee5ce96f05740bb9e0979e336c6e620519879ed81519c522b",
    "v2/expected-vectors.json": "728d1c83f023cd5df2fa7a262132a26beb7061aaaaba80c5b176e171390fac58",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _load_corpus() -> dict:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _check_expected_wire(manifest: dict, vectors: dict) -> None:
    spec = vectors["instructions"][0]
    inputs = spec["inputs"]
    wire = bytearray(manifest["instructionBytes"])
    for item in manifest["inputs"]:
        name, typ, offset = item["name"], item["type"], item["offset"]
        val = inputs[name]
        if typ == "u64":
            raw = int(val).to_bytes(8, "little")
        elif typ == "u8":
            raw = int(val).to_bytes(1, "little")
        elif typ == "pubkey":
            raw = bytes(val["bytes"])
        else:
            raise AssertionError(f"unsupported input type {typ}")
        wire[offset : offset + len(raw)] = raw
    if bytes(spec["wire"]["bytes"]) != bytes(wire):
        raise AssertionError("expected wire bytes mismatch")
    if spec["wire"]["hex"] != bytes(wire).hex():
        raise AssertionError("expected wire hex mismatch")


def _check_expected_metas(manifest: dict, vectors: dict) -> None:
    expected = [
        (a["name"], a["signer"], a["writable"])
        for a in manifest["accounts"]
    ]
    actual = [
        (a["name"], a["is_signer"], a["is_writable"])
        for a in vectors["instructions"][0]["accounts"]
    ]
    if actual != expected:
        raise AssertionError(f"account metas mismatch: {actual!r} != {expected!r}")


def _check_expected_errors(manifest: dict, vectors: dict) -> None:
    raw = manifest["errors"]
    if isinstance(raw, dict):
        expected = dict(raw)
    else:
        expected = {row["name"]: row["code"] for row in raw}
    actual = {row["name"]: row["code"] for row in vectors["errors"]}
    if actual != expected:
        raise AssertionError(f"error codes mismatch: {actual!r} != {expected!r}")


def _run_ts_check(fixture_dir: Path) -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not installed")
    return subprocess.run(
        [node, "--experimental-strip-types", str(fixture_dir / "examples" / "ts" / "check.ts")],
        cwd=fixture_dir,
        capture_output=True,
        text=True,
        check=False,
    )


class RootbitAbi10CorpusTests(unittest.TestCase):
    def test_corpus_integrity_and_existing_fixtures_unchanged(self):
        corpus = _load_corpus()
        self.assertGreaterEqual(len(corpus["cases"]), 28)
        self.assertEqual(len(corpus["cases"]), corpus["negative_count"])
        for entry in corpus["cases"]:
            path = NEG_DIR / entry["file"]
            self.assertTrue(path.is_file(), entry["file"])
            self.assertEqual(_sha256(path), entry["sha256"], entry["file"])
        for entry in corpus["positive_cases"]:
            path = NEG_DIR / entry["file"]
            self.assertTrue(path.is_file(), entry["file"])
            self.assertEqual(_sha256(path), entry["sha256"], entry["file"])
        for rel, expected_hash in PINNED_FIXTURE_HASHES.items():
            self.assertEqual(_sha256(FIXTURES / rel), expected_hash, rel)
        self.assertTrue(RECEIPT_PATH.is_file())
        receipt = json.loads(RECEIPT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(receipt["corpus_sha256"], _sha256(CORPUS_PATH))

    def test_negative_corpus_rejected_by_cli_and_api(self):
        corpus = _load_corpus()
        for entry in corpus["cases"]:
            path = NEG_DIR / entry["file"]
            with self.subTest(case=entry["file"]):
                code, _, err = run_cli(
                    ["idl-import", str(path), "--check", "--profile", "abi-1.0"]
                )
                self.assertEqual(code, 2, f"{entry['file']} was accepted (stderr={err!r})")
                with self.assertRaises(AnchorIdlError):
                    load_manifest(path, profile="abi-1.0")
                # Duplicate JSON keys cannot survive dict construction in json.loads;
                # that rule is enforced by load_manifest and CLI above.
                if "duplicate-json-key" not in entry["file"]:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    with self.assertRaises(AnchorIdlError):
                        validate_rootbit_abi(data, profile="abi-1.0")

    def test_positive_manifests_accepted_under_abi10(self):
        corpus = _load_corpus()
        targets = [V2 / "manifest.rootbit-abi-1.json"] + [
            NEG_DIR / entry["file"] for entry in corpus["positive_cases"]
        ]
        for path in targets:
            with self.subTest(manifest=path.name):
                code, _, err = run_cli(
                    ["idl-import", str(path), "--check", "--profile", "abi-1.0"]
                )
                self.assertEqual(code, 0, f"{path.name} rejected: {err}")
                manifest = load_manifest(path, profile="abi-1.0")
                self.assertEqual(manifest["origin"], "rootbit-abi-1")

    def test_v1_compat_preserved_but_abi10_rejects(self):
        v1_manifest = V1 / "manifest.rootbit-abi-1.json"
        code_compat, _, err_compat = run_cli(["idl-import", str(v1_manifest), "--check"])
        self.assertEqual(code_compat, 0, err_compat)
        code_strict, _, _ = run_cli(
            ["idl-import", str(v1_manifest), "--check", "--profile", "abi-1.0"]
        )
        self.assertEqual(code_strict, 2)
        with self.assertRaises(AnchorIdlError):
            load_manifest(v1_manifest, profile="abi-1.0")


@unittest.skipUnless(os.environ.get("ROOTBIT_TOOLS"), "ROOTBIT_TOOLS checkout not set")
class RootbitAbi10DifferentialParityTests(unittest.TestCase):
    def test_check_py_and_crust_abi10_exact_parity(self):
        rb_tools = Path(os.environ["ROOTBIT_TOOLS"])
        rb_dir = rb_tools / "protocols" / "rootbit-abi-1"
        check_py = rb_dir / "check.py"
        for name, expected_hash in PINNED_ROOTBIT_HASHES.items():
            target = rb_dir / name
            self.assertTrue(target.is_file(), f"missing {target}")
            self.assertEqual(_sha256(target), expected_hash, f"pin mismatch for {name}")

        corpus = _load_corpus()
        files = (
            [NEG_DIR / e["file"] for e in corpus["cases"]]
            + [NEG_DIR / e["file"] for e in corpus["positive_cases"]]
            + [
                V1 / "manifest.rootbit-abi-1.json",
                V2 / "manifest.rootbit-abi-1.json",
                rb_dir / "transfer.idl.json",
            ]
        )

        mismatches = []
        for path in files:
            rb = subprocess.run(
                [sys.executable, str(check_py), "--manifest", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            rb_accept = rb.returncode == 0
            cr_code, _, cr_err = run_cli(
                ["idl-import", str(path), "--check", "--profile", "abi-1.0"]
            )
            cr_accept = cr_code == 0
            if rb_accept != cr_accept:
                mismatches.append(
                    f"{path.name}: rootbit={rb_accept} crust={cr_accept} ({cr_err.strip()})"
                )
            elif not cr_accept and cr_code != 2:
                mismatches.append(
                    f"{path.name}: expected exit 2 on reject, got {cr_code}"
                )
        self.assertEqual(mismatches, [], "\n".join(mismatches))


class RootbitPositiveFixtureNegativeControlsTests(unittest.TestCase):
    def _assert_controls_for(self, fixture_dir: Path, new_err_code: int) -> None:
        base_manifest = json.loads(
            (fixture_dir / "manifest.rootbit-abi-1.json").read_text(encoding="utf-8")
        )
        base_vectors = json.loads(
            (fixture_dir / "expected-vectors.json").read_text(encoding="utf-8")
        )
        # Sanity: unmutated fixture passes Python and TypeScript checks.
        _check_expected_wire(base_manifest, base_vectors)
        _check_expected_metas(base_manifest, base_vectors)
        _check_expected_errors(base_manifest, base_vectors)

        # 1. Flip one wire byte.
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / fixture_dir.name
            shutil.copytree(fixture_dir, copy_dir)
            vec_path = copy_dir / "expected-vectors.json"
            vec = json.loads(vec_path.read_text(encoding="utf-8"))
            vec["instructions"][0]["wire"]["bytes"][0] ^= 0x01
            vec["instructions"][0]["wire"]["hex"] = bytes(
                vec["instructions"][0]["wire"]["bytes"]
            ).hex()
            vec_path.write_text(json.dumps(vec, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                _check_expected_wire(base_manifest, vec)
            ran = _run_ts_check(copy_dir)
            self.assertNotEqual(ran.returncode, 0, "TS check failed to catch flipped wire byte")

        # 2. Swap two account metas (changing ordered signer/writable flags and keys).
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / fixture_dir.name
            shutil.copytree(fixture_dir, copy_dir)
            vec_path = copy_dir / "expected-vectors.json"
            vec = json.loads(vec_path.read_text(encoding="utf-8"))
            accounts = vec["instructions"][0]["accounts"]
            accounts[0], accounts[1] = accounts[1], accounts[0]
            accounts[0]["index"] = 0
            accounts[1]["index"] = 1
            vec_path.write_text(json.dumps(vec, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                _check_expected_metas(base_manifest, vec)
            ran = _run_ts_check(copy_dir)
            self.assertNotEqual(ran.returncode, 0, "TS check failed to catch swapped account metas")

        # 3. Renumber one error code (in vectors and independently in manifest).
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / fixture_dir.name
            shutil.copytree(fixture_dir, copy_dir)
            vec_path = copy_dir / "expected-vectors.json"
            vec = json.loads(vec_path.read_text(encoding="utf-8"))
            vec["errors"][0]["code"] = new_err_code
            vec_path.write_text(json.dumps(vec, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                _check_expected_errors(base_manifest, vec)
            ran = _run_ts_check(copy_dir)
            self.assertNotEqual(ran.returncode, 0, "TS check failed to catch renumbered error code")

            mut_manifest = json.loads(
                (fixture_dir / "manifest.rootbit-abi-1.json").read_text(encoding="utf-8")
            )
            if isinstance(mut_manifest["errors"], dict):
                first_name = next(iter(mut_manifest["errors"]))
                mut_manifest["errors"][first_name] = new_err_code
            else:
                mut_manifest["errors"][0]["code"] = new_err_code
            with self.assertRaises(AssertionError):
                _check_expected_errors(mut_manifest, base_vectors)

    def test_v1_negative_controls(self):
        self._assert_controls_for(V1, 99)

    def test_v2_negative_controls(self):
        self._assert_controls_for(V2, 19)


if __name__ == "__main__":
    unittest.main()
