"""M2 read-only discovery tools: compiler/target honesty, Crustium status, launch.crust.trade.

Offline: the launch listing fetch is stubbed, so no network is used.
"""
import json
import time
import socket
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from studio import discovery_preview as dp
from studio import toolchain, hub

ROOT = Path(__file__).resolve().parents[1]

LIVE = {
    "updatedAt": 1798303936857,
    "totals": {"launches": 2, "trades": 3, "volume": 5, "wallets": 1},
    "launches": [
        {"address": "CBgRmVN57pj6BRrT8gu9mQY6URNbXnRpzpch347hZ2eo", "mint": "44k8q9Bamk58w2QDwsac9wqzKVAJjhuwHezerZccv2PQ",
         "creator": "EVDV9jkJx3E7U2vfsZkKdYjKv7TFBZGUv7ekZQdjnJCe", "name": "crust", "symbol": "CRUST",
         "uri": "http://localhost:3000/api/files/x.json", "trades": 2, "broken": False,
         "created": {"sig": "S" * 80}},
        {"address": "B" * 44, "mint": "M" * 44, "creator": "W" * 44, "name": "two", "symbol": "TWO", "trades": 1, "broken": False},
    ],
    "recent": [{"wallet": "EVDV9jkJx3E7U2vfsZkKdYjKv7TFBZGUv7ekZQdjnJCe"}],
    "leaders": {"traders": [{"wallet": "EVDV9jkJx3E7U2vfsZkKdYjKv7TFBZGUv7ekZQdjnJCe"}]},
}

M1_AND_EARLIER = {
    "crust_evidence", "crust_research_list", "crust_research_search", "crust_research_get",
    "crust_research_evidence", "crust_research_status", "crust_bounty_list", "crust_bounty_status",
    "crust_bounty_overview", "crust_bounty_detail", "crust_bounty_tracks",
    "crust_svm_research_wave", "crust_bounties", "crust_contributor_guide", "crust_install_guide",
    "crust_check", "crust_compile", "crust_targets", "crust_example", "crust_devnet_programs",
    "crust_devnet_compare", "crust_benchmarks", "crust_compute_profile",
    "crust_farm_discover", "crust_farm_permissions", "crust_farm_evidence", "crust_farm_simulate",
    "crust_imp_schema", "crust_imp_evidence",
}


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(dp._CACHE.update, at=0.0, data=None, fetched_at=None)
        dp._CACHE.update(at=0.0, data=None, fetched_at=None)
        patcher = patch.object(dp, "_fetch_launches", side_effect=OSError("offline test"))
        self.fetch = patcher.start()
        self.addCleanup(patcher.stop)


class RegistryTests(Base):
    def test_additive_registry_and_read_only(self):
        names = set(toolchain.TOOL_NAMES)
        self.assertTrue(M1_AND_EARLIER <= names)
        self.assertEqual(len(M1_AND_EARLIER), 29)
        self.assertEqual(names - M1_AND_EARLIER, {"crust_compiler_info", "crust_launch_discovery"})
        specs = {t["name"]: t for t in toolchain.TOOLS}
        for name in ("crust_compiler_info", "crust_launch_discovery"):
            self.assertTrue(specs[name]["annotations"]["readOnlyHint"])
            self.assertEqual(specs[name]["inputSchema"]["properties"], {})
            self.assertFalse(specs[name]["inputSchema"]["additionalProperties"])
        self.assertEqual(len({t["name"] for t in hub.MCP_TOOLS}), len(names) + 6)
        self.assertIn("crust_faucet_claim", {t["name"] for t in hub.MCP_TOOLS})

    def test_arguments_rejected(self):
        for name in ("crust_compiler_info", "crust_launch_discovery"):
            for args in ({"url": "https://example.com"}, {"sign": True}, {"wallet": "x"}):
                with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                    toolchain.call_tool(name, args)

    def test_compiler_info_does_not_fetch(self):
        toolchain.call_tool("crust_compiler_info", {})
        self.fetch.assert_not_called()


class CompilerInfoTests(Base):
    def test_targets_match_registry_and_kinds(self):
        from crustcli.sbpf_targets import SBPF_TARGETS
        from studio.playground import SBPF_EMITTERS
        out = toolchain.call_tool("crust_compiler_info", {})
        self.assertEqual(out["target_count"], len(SBPF_TARGETS))
        self.assertEqual([t["name"] for t in out["targets"]], [t["name"] for t in SBPF_TARGETS])
        self.assertEqual(sum(out["targets_by_kind"].values()), len(SBPF_TARGETS))
        self.assertEqual(set(out["targets_by_kind"]), {"fixed-lowering", "source-literal", "source-driven"})
        for item in out["targets"]:
            self.assertEqual(item["hosted_compile"], item["name"] in set(SBPF_EMITTERS))
            self.assertIn(item["kind"], dp.KIND_LABELS)
        legacy = toolchain.call_tool("crust_targets", {})
        self.assertEqual(legacy["count"], out["target_count"])

    def test_target_honesty(self):
        out = toolchain.call_tool("crust_compiler_info", {})
        blob = " ".join(out["not_claimed"]).lower()
        self.assertIn("not a general-purpose svm or solana compiler", blob)
        self.assertIn("not audited production infrastructure", blob)
        self.assertIn("not an official solana language", blob)
        self.assertIn("experimental", out["language"])
        meanings = {k: v.lower() for k, v in out["kind_meanings"].items()}
        self.assertIn("source literal on a fixed abi", meanings["source-literal"])
        self.assertIn("bounded source-driven", meanings["source-driven"])
        self.assertIn("fixed lowering", meanings["fixed-lowering"])

    def test_proof_tiers_are_separated_and_not_run(self):
        out = toolchain.call_tool("crust_compiler_info", {})
        tiers = {t["tier"]: t for t in out["proof_tiers"]}
        self.assertEqual(set(tiers), {"parse_and_typecheck", "z3_compiled_byte_rules", "lean_exact_elf", "runtime_replay"})
        self.assertEqual(tiers["lean_exact_elf"]["lean_toolchain"], "v4.36.0")
        self.assertIn("not an exact-ELF proof", tiers["lean_exact_elf"]["meaning"])
        self.assertIn("not a full semantic proof", tiers["z3_compiled_byte_rules"]["meaning"])
        for tier in out["proof_tiers"][1:]:
            self.assertFalse(tier["run_by_this_tool"])
        self.assertIn("not a proof", tiers["runtime_replay"]["meaning"])

    def test_crustium_is_research_prototype_not_compiler(self):
        c = toolchain.call_tool("crust_compiler_info", {})["crustium"]
        self.assertEqual(c["status"], "research_prototype")
        self.assertFalse(c["hosted_service"])
        self.assertFalse(c["compiler"])
        self.assertIn("Not a shipped browser", c["summary"])


class LaunchDiscoveryTests(Base):
    def test_offline_snapshot_fallback(self):
        out = toolchain.call_tool("crust_launch_discovery", {})
        self.assertEqual(out["status"], "snapshot")
        self.assertFalse(out["live_status"])
        self.assertEqual(out["launches"], [])
        self.assertIsNone(out["totals"])
        self.assertIn("snapshot", out["note"])

    def test_timeout_and_bad_payloads_fall_back(self):
        for effect in (socket.timeout("t"), urllib.error.URLError("u"), ValueError("bad json")):
            dp._CACHE.update(at=0.0, data=None, fetched_at=None)
            with patch.object(dp, "_fetch_launches", side_effect=effect):
                self.assertEqual(dp.launch_discovery()["status"], "snapshot")
        for payload in ([], {}, {"launches": "x"}, {"launches": [{}] * 5001}, None):
            dp._CACHE.update(at=0.0, data=None, fetched_at=None)
            self.assertEqual(dp.launch_discovery(fetch=lambda p=payload: p)["status"], "snapshot")

    def test_live_listing_allowlist(self):
        out = dp.launch_discovery(fetch=lambda: json.loads(json.dumps(LIVE)))
        self.assertEqual(out["status"], "live")
        self.assertTrue(out["live_status"])
        self.assertEqual(out["totals"], {"launches": 2, "trades": 3, "wallets": 1})
        self.assertEqual(out["launches_returned"], 2)
        self.assertEqual(out["listing_updated_at"], "2026-12-26T16:52:16.857000Z")
        for row in out["launches"]:
            self.assertEqual(set(row), {"address", "mint", "name", "symbol", "trades", "broken"})
        blob = json.dumps(out)
        self.assertNotIn("EVDV9jkJx3E7U2vfsZkKdYjKv7TFBZGUv7ekZQdjnJCe", blob)
        self.assertNotIn("localhost", blob)
        self.assertNotIn("S" * 80, blob)

    def test_truncation(self):
        data = json.loads(json.dumps(LIVE))
        data["launches"] = [dict(LIVE["launches"][0], address=str(i)) for i in range(25)]
        out = dp.launch_discovery(fetch=lambda: data)
        self.assertEqual(out["launches_returned"], dp.MAX_LAUNCHES)
        self.assertTrue(out["launches_truncated"])

    def test_labels_and_no_actions(self):
        for fetch in (None, lambda: LIVE):
            dp._CACHE.update(at=0.0, data=None, fetched_at=None)
            out = dp.launch_discovery(fetch=fetch)
            for label in ("devnet", "TEST ONLY", "no real funds", "mainnet NO-GO"):
                self.assertIn(label, out["labels"])
            self.assertEqual(out["network"], "devnet")
            self.assertEqual(out["mcp_actions"], {"signs": False, "broadcasts": False, "wallet_access": False, "deploys": False})
            self.assertEqual([e["method"] for e in out["public_read_endpoints"]], ["GET"])
            self.assertNotIn("mainnet-beta", json.dumps(out["public_read_endpoints"]))

    def test_fair_launch_recorded_result_is_labeled(self):
        fl = dp.launch_discovery()["fair_launch"]
        self.assertEqual(fl["label"], "TEST ONLY")
        self.assertIsNone(fl["hosted_endpoint"])
        self.assertIn("unfunded", fl["bounty_lanes"])
        rec = fl["recorded_check"]
        self.assertIsNotNone(rec)
        self.assertEqual(rec["stages"]["deployment"], "not run")
        self.assertIn("not a proof", rec["note"])

    def test_fetch_is_fixed_url_bounded_no_redirect(self):
        self.assertEqual(dp.LAUNCH_API, "https://launch.crust.trade/api/crust/launches")
        self.assertIsNone(dp._NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))
        src = (ROOT / "studio" / "discovery_preview.py").read_text(encoding="utf-8")
        for forbidden in ("subprocess", "solders", "Keypair", "sendTransaction", "urlopen("):
            self.assertNotIn(forbidden, src)

    def test_cache_hit_keeps_original_fetch_time(self):
        calls = []
        def fetch():
            calls.append(1)
            return json.loads(json.dumps(LIVE))
        with patch.object(dp, "_fetch_launches", side_effect=fetch):
            first = dp.launch_discovery()
            time.sleep(0.01)
            second = dp.launch_discovery()
        self.assertEqual(len(calls), 1)
        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertEqual(first["fetched_at"], second["fetched_at"])
        self.assertGreater(second["cache_age_seconds"], 0)

    def test_interrupted_http_response_falls_back(self):
        import http.client
        for effect in (http.client.IncompleteRead(b"{"), http.client.BadStatusLine("x")):
            dp._CACHE.update(at=0.0, data=None, fetched_at=None)
            with patch.object(dp, "_fetch_launches", side_effect=effect):
                out = toolchain.call_tool("crust_launch_discovery", {})
            self.assertEqual(out["status"], "snapshot")
            self.assertIsNone(out["fetched_at"])

    def test_concurrent_calls_share_one_fetch_without_error(self):
        import threading as th
        calls = []
        def fetch():
            calls.append(1)
            time.sleep(0.05)
            return json.loads(json.dumps(LIVE))
        results, errors = [], []
        def worker():
            try:
                results.append(dp.launch_discovery())
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        with patch.object(dp, "_fetch_launches", side_effect=fetch):
            threads = [th.Thread(target=worker) for _ in range(6)]
            for x in threads:
                x.start()
            for x in threads:
                x.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 6)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len({r["fetched_at"] for r in results}), 1)
        self.assertEqual(sum(r["cache_hit"] for r in results), 5)


class DocsTests(unittest.TestCase):
    def test_docs_index_new_tools_and_webmcp_intact(self):
        for f in ("SKILL.md", "site/SKILL.md", "plugins/crust/README.md"):
            text = (ROOT / f).read_text(encoding="utf-8")
            self.assertIn("`crust_compiler_info`", text, f)
            self.assertIn("`crust_launch_discovery`", text, f)
        js = (ROOT / "site" / "mcp-portal.js").read_text(encoding="utf-8")
        self.assertIn("navigator.modelContext", js)
        self.assertIn("crust_web_bounty_overview", js)


if __name__ == "__main__":
    unittest.main()
