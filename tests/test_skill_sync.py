"""Tests for the CI skill-doc sync gate (tools/skill_sync.py).

The gate keeps the two SKILL.md copies (repository root and
site/SKILL.md) byte-identical and requires every canonical MCP tool
name — derived from studio.toolchain.TOOL_NAMES — to be indexed, in
backticked form, in each copy. These tests pin the comparison rules
on synthetic trees and that the committed tree itself passes.
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "skill_sync", ROOT / "tools" / "skill_sync.py")
skill_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(skill_sync)

TOOLS = ["crust_check", "crust_farm_discover", "crust_targets"]


def skill_text(tools=TOOLS):
    lines = ["# Crust", ""]
    for name in tools:
        lines.append(f"| `{name}` | a tool |")
    return ("\n".join(lines) + "\n").encode("utf-8")


def write_tree(root, root_bytes, site_bytes):
    (root / "site").mkdir(parents=True, exist_ok=True)
    (root / "SKILL.md").write_bytes(root_bytes)
    (root / "site" / "SKILL.md").write_bytes(site_bytes)


class CheckTest(unittest.TestCase):
    def run_check(self, root_bytes, site_bytes, tools=TOOLS):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, root_bytes, site_bytes)
            return skill_sync.check(root, tools)

    def test_identical_copies_pass(self):
        report = self.run_check(skill_text(), skill_text())
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["problems"], [])

    def test_one_byte_drift_fails(self):
        drifted = bytearray(skill_text())
        drifted[3] ^= 0x01
        report = self.run_check(skill_text(), bytes(drifted))
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("differ" in p for p in report["problems"]),
                        report)

    def test_missing_tool_name_fails(self):
        partial = skill_text(tools=["crust_check", "crust_targets"])
        report = self.run_check(partial, partial)
        self.assertFalse(report["ok"], report)
        missing = [p for p in report["problems"]
                   if "crust_farm_discover" in p]
        # Both copies are missing the entry, so it is reported twice.
        self.assertEqual(len(missing), 2, report)

    def test_unbackticked_mention_does_not_count(self):
        plain = skill_text().replace(b"`crust_check`", b"crust_check")
        report = self.run_check(plain, plain)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("crust_check" in p
                            for p in report["problems"]), report)


class CurrentTreeTest(unittest.TestCase):
    def test_canonical_names_come_from_the_registry(self):
        names = skill_sync.canonical_tool_names()
        # The farming preview tools are part of the registry (appended
        # from studio.farm_preview); the gate exists because their
        # index entries went missing once.
        for name in ("crust_farm_discover", "crust_farm_permissions",
                     "crust_farm_evidence", "crust_farm_simulate"):
            self.assertIn(name, names)

    def test_committed_tree_passes(self):
        report = skill_sync.check(ROOT, skill_sync.canonical_tool_names())
        self.assertTrue(report["ok"], report)


if __name__ == "__main__":
    unittest.main()
