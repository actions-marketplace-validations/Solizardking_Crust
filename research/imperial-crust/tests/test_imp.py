# SPDX-License-Identifier: Apache-2.0
import json
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / "python"))
sys.path.insert(0, str(ROOT))

import allowlist
import mcp_catalog
import reference
import subject
from studio import toolchain


class ImperialShowcaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.norm, _ = subject.load("normalize.crust")
        cls.costs, _ = subject.load("costs.crust")

    def test_docs_fee_and_funding_examples(self):
        self.assertEqual(reference.usd_to_micro("10000") * 1 // 10000, 1_000_000)  # pragma: allowlist secret
        self.assertEqual(reference.funding_micro_exact(20_000_000_000, 10_000, 86400), 4_800_000)  # pragma: allowlist secret
        display = subject.display_cost({
            "record_id": "FICT:COST-DOC-FUND",
            "notional_usd": "20000",  # pragma: allowlist secret
            "fee_bps": 1,
            "builder_fee_bps": None,
            "funding_rate_pct_per_hour": "0.001",
            "hold_seconds": 86400,  # pragma: allowlist secret
            "side": "long",
        }, self.costs)
        self.assertEqual(display["funding"]["amount_micro"], 4_800_000)
        self.assertTrue(display["funding"]["position_pays"])

    def test_missing_and_null_stay_distinct(self):
        rec = json.loads(allowlist.strip_allowlist((HERE / "fixtures" / "markets.json").read_text()))["records"][1]
        out = subject.normalize_market(rec, self.norm)
        self.assertEqual(out["fields"]["mark_price"]["state"], "null")
        self.assertEqual(out["fields"]["fill_price"]["state"], "absent")
        self.assertEqual(out["fields"]["mark_price"]["presence_code"], 1)
        self.assertEqual(out["fields"]["fill_price"]["presence_code"], 0)

    def test_mcp_readonly_errors(self):
        self.assertEqual(mcp_catalog.schema_lookup("crust-imp-cost-display/v1")["status"], "ok")
        shared = mcp_catalog.schema_lookup("crust-perps-accounting-record/v1")
        self.assertEqual(shared["status"], "ok")
        self.assertEqual(shared["schema"]["properties"]["schema"]["const"], "crust-perps-accounting-record/v1")
        self.assertEqual(shared["schema"]["properties"]["scale_invariants"]["properties"]["fee_denom_bps"]["const"], 10000)  # pragma: allowlist secret
        self.assertEqual(mcp_catalog.schema_lookup("nope")["status"], "not_found")
        self.assertEqual(mcp_catalog.evidence_lookup("NOPE")["status"], "error")
        self.assertEqual(mcp_catalog.refuse_forbidden("wallet_sign")["error"], "forbidden_tool")
        self.assertFalse(mcp_catalog.schema_lookup("crust-imp-market-record/v1")["freshness"]["live_fetch"])

    def test_hosted_tools_are_read_only(self):
        schema = toolchain.call_tool("crust_imp_schema", {"schema_id": "crust-imp-market-record/v1"})
        self.assertEqual(schema["status"], "ok")
        self.assertFalse(schema["live_api_called"])
        shared = toolchain.call_tool("crust_imp_schema", {"schema_id": "crust-perps-accounting-record/v1"})
        self.assertEqual(shared["status"], "ok")
        self.assertFalse(shared["freshness"]["live_fetch"])
        with self.assertRaises(ValueError):
            toolchain.call_tool("crust_imp_schema", {"schema_id": "x", "wallet": "no"})
        names = toolchain.TOOL_NAMES
        self.assertIn("crust_imp_schema", names)
        self.assertIn("crust_imp_evidence", names)
        self.assertNotIn("crust_imp_order", names)

    def test_funded_imp_slots_keep_terms_through_lifecycle(self):
        ledger = json.loads((ROOT / "bounties" / "ledger.json").read_text(encoding="utf-8"))
        slots = {s["slot_id"]: s for s in ledger["slots"]}
        for sid in ("IMP-01", "IMP-02", "IMP-03", "IMP-04", "IMP-05"):
            slot = slots[sid]
            # Stable funding terms hold in every lifecycle state.
            self.assertEqual(slot["slot_id"], sid)
            self.assertTrue(isinstance(slot["title"], str) and slot["title"].startswith("Imperial \u00d7 Crust: "), sid)
            self.assertEqual(slot["round"], 19)
            self.assertEqual(slot["reward_sol"], 0.25)
            self.assertEqual(slot["reward_label"], "0.25 SOL")
            self.assertIs(slot["claim_require_star_and_fork"], True)
            # Lifecycle invariants depend on status instead of freezing "open".
            status = slot["status"]
            self.assertIn(status, ("open", "active", "accepted", "paid"), sid)
            if status == "open":
                self.assertEqual(slot["stage"], "open_for_activation", sid)
                self.assertIsNone(slot["contributor"], sid)
                self.assertIsNone(slot["tx_signature"], sid)
            elif status in ("active", "accepted"):
                self.assertTrue(isinstance(slot["contributor"], str) and slot["contributor"].strip(), sid)
                self.assertIsNone(slot["tx_signature"], sid)
            else:
                self.assertTrue(isinstance(slot["tx_signature"], str) and slot["tx_signature"].strip(), sid)
            self.assertIn("https://crust.trade/claim", slot["note"])
            self.assertIn("No affiliation", slot["note"])
            self.assertIn("one active slot", slot["note"])


class CatalogContractTests(unittest.TestCase):
    def test_exact_tool_surface(self):
        tools = {t["name"]: t for t in toolchain.TOOLS if t["name"].startswith("crust_imp_")}
        self.assertEqual(set(tools), {"crust_imp_schema", "crust_imp_evidence"})
        for name, spec in tools.items():
            self.assertTrue(spec["annotations"]["readOnlyHint"])
            self.assertFalse(spec["annotations"]["openWorldHint"])
            self.assertFalse(spec["inputSchema"]["additionalProperties"])
            with self.assertRaises(ValueError):
                toolchain.call_tool(name, {})
            args = {spec["inputSchema"]["required"][0]: "IMP-04"}
            with self.assertRaises(ValueError):
                toolchain.call_tool(name, {**args, "account": "fictional"})
        for suffix in ("account", "credential", "wallet", "routing", "ORDER", "sign"):
            name = "crust_imp_" + suffix
            self.assertEqual(mcp_catalog.refuse_forbidden(name)["error"], "forbidden_tool")
            with self.assertRaises(ValueError):
                toolchain.imp_preview.call(name, {})
        self.assertEqual(mcp_catalog.refuse_forbidden("other")["error"], "unknown_tool")

    def test_public_mock_contract(self):
        path = HERE / "fixtures" / "mcp-mocks.json"
        mock = json.loads(allowlist.strip_allowlist(path.read_text(encoding="utf-8")))
        for case, expected in mock["responses"].items():
            with self.subTest(case=case):
                if case.startswith("schema"):
                    reply = toolchain.call_tool("crust_imp_schema", {"schema_id": expected["schema_id"]})
                else:
                    reply = toolchain.call_tool("crust_imp_evidence", {"lane": expected.get("lane", "IMP-99")})
                for key, value in expected.items():
                    actual = reply[key]["id"] if key == "lane" else reply[key]
                    self.assertEqual(actual, value)
                for key, value in mock["freshness"].items():
                    self.assertEqual(reply["freshness"][key], value)
                self.assertIs(reply["live_api_called"], False)

    def test_schema_and_evidence_digests(self):
        for schema_id, path in mcp_catalog.ALLOWED_SCHEMAS.items():
            reply = toolchain.call_tool("crust_imp_schema", {"schema_id": schema_id})
            self.assertEqual(reply["sha256"], sha256(path.read_bytes()).hexdigest())
            self.assertEqual(reply["schema"]["properties"]["schema"]["const"], schema_id)
        raw = (HERE / "showcase" / "evidence.json").read_bytes()
        for lane in sorted(mcp_catalog.ALLOWED_LANES):
            reply = toolchain.call_tool("crust_imp_evidence", {"lane": lane})
            self.assertEqual(set(reply), {"status", "lane", "freshness", "live_api_called"})
            self.assertEqual(reply["lane"]["id"], lane)
            self.assertEqual(reply["freshness"]["evidence_sha256"], sha256(raw).hexdigest())

    def test_invalid_input(self):
        for value in (None, [], {}, False, "", " ", "x" * 65):
            self.assertEqual(mcp_catalog.schema_lookup(value)["error"], "invalid_schema_id")
            self.assertEqual(mcp_catalog.evidence_lookup(value)["error"], "unknown_lane")

    def test_unavailable_or_mislabeled_schema(self):
        key = "crust-imp-cost-display/v1"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "schema.json"
            with patch.dict(mcp_catalog.ALLOWED_SCHEMAS, {key: path}):
                for raw in (None, b"\xff", b'{"properties":{"schema":{"const":"other"}}}'):
                    if raw is not None:
                        path.write_bytes(raw)
                    reply = mcp_catalog.schema_lookup(key)
                    self.assertEqual(reply["status"], "unavailable")
                    self.assertNotIn("schema", reply)

    def test_snapshot_failures_and_single_read(self):
        row = {"id": "IMP-04", "result": "fail", "summary": "fictional", "extra": True}

        def snapshot(rows):
            return json.dumps({"schema": "crust-imp-evidence/v1", "lanes": rows}).encode()

        for raw, status in ((None, "unavailable"), (b"{", "unavailable"),
                            (snapshot([None]), "unavailable"), (snapshot([row, row]), "unavailable"),
                            (snapshot([]), "not_found"), (snapshot([row]), "ok")):
            with self.subTest(raw=raw), patch.object(mcp_catalog, "_read", side_effect=[raw, None]):
                reply = mcp_catalog.evidence_lookup("IMP-04")
                self.assertEqual(reply["status"], status)
                meta = reply["freshness"]
                self.assertEqual(meta["mode"], "bundled_snapshot")
                self.assertIs(meta["live_fetch"], False)
                self.assertEqual(meta["evidence_sha256"], sha256(raw).hexdigest() if raw else None)
                if status == "ok":
                    self.assertEqual(reply["lane"]["result"], "fail")
                    self.assertNotIn("extra", reply["lane"])


if __name__ == "__main__":
    unittest.main()
