"""Tests for the CI MCP plugin parity gate (tools/mcp_plugin_sync.py).

The gate keeps the portable plugin's advertised tool list — the
backticked `crust_*` names in plugins/crust/README.md — in sync, in
both directions, with the canonical MCP tool registry
(studio.toolchain.TOOL_NAMES), and keeps the two copies of the MCP
manifest (plugins/crust/mcp.json and site/crust-mcp.json)
byte-identical. These tests pin the comparison rules on synthetic
trees and that the committed tree itself passes.
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "mcp_plugin_sync", ROOT / "tools" / "mcp_plugin_sync.py")
mcp_plugin_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mcp_plugin_sync)

TOOLS = ["crust_check", "crust_farm_discover", "crust_targets"]

MCP_JSON = b'{\n  "mcpServers": {"crust": {"url": "https://crust.trade/mcp"}}\n}\n'


def readme_text(tools=TOOLS):
    lines = ["# Connect to Crust", ""]
    for name in tools:
        lines.append(f"| `{name}` | a tool |")
    return ("\n".join(lines) + "\n").encode("utf-8")


def write_tree(root, readme_bytes, plugin_mcp=MCP_JSON, site_mcp=MCP_JSON):
    (root / "plugins" / "crust").mkdir(parents=True, exist_ok=True)
    (root / "site").mkdir(parents=True, exist_ok=True)
    (root / "plugins" / "crust" / "README.md").write_bytes(readme_bytes)
    (root / "plugins" / "crust" / "mcp.json").write_bytes(plugin_mcp)
    (root / "site" / "crust-mcp.json").write_bytes(site_mcp)


class CheckTest(unittest.TestCase):
    def run_check(self, readme_bytes, plugin_mcp=MCP_JSON,
                  site_mcp=MCP_JSON, tools=TOOLS):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tree(root, readme_bytes, plugin_mcp, site_mcp)
            return mcp_plugin_sync.check(root, tools)

    def test_matching_plugin_passes(self):
        report = self.run_check(readme_text())
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["advertised_tool_names"], TOOLS)

    def test_missing_tool_name_fails(self):
        partial = readme_text(tools=["crust_check", "crust_targets"])
        report = self.run_check(partial)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("crust_farm_discover" in p
                            and "does not advertise" in p
                            for p in report["problems"]), report)

    def test_extra_advertised_tool_fails(self):
        extra = readme_text(tools=TOOLS + ["crust_no_such_tool"])
        report = self.run_check(extra)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("crust_no_such_tool" in p
                            and "not a canonical" in p
                            for p in report["problems"]), report)

    def test_unbackticked_mention_does_not_count(self):
        plain = readme_text().replace(b"`crust_check`", b"crust_check")
        report = self.run_check(plain)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("crust_check" in p
                            for p in report["problems"]), report)

    def test_mcp_manifest_drift_fails(self):
        drifted = bytearray(MCP_JSON)
        drifted[3] ^= 0x01
        report = self.run_check(readme_text(), site_mcp=bytes(drifted))
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("differ" in p for p in report["problems"]),
                        report)


class CurrentTreeTest(unittest.TestCase):
    def test_canonical_names_come_from_the_registry(self):
        names = mcp_plugin_sync.canonical_tool_names()
        # The contributor-preview tools whose plugin advertisement is
        # the reason this gate exists (PR #350).
        for name in ("crust_bounties", "crust_contributor_guide",
                     "crust_install_guide"):
            self.assertIn(name, names)

    def test_committed_tree_passes(self):
        report = mcp_plugin_sync.check(
            ROOT, mcp_plugin_sync.canonical_tool_names())
        self.assertTrue(report["ok"], report)


if __name__ == "__main__":
    unittest.main()
