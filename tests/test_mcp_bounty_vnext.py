"""Backwards compatibility and read-only bounty vNext (M1) MCP tools.

Offline: the public board fetch is stubbed, so no network is used.
"""
import json
import shutil
import subprocess
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from studio import contributor_preview as cp
from studio import toolchain, hub

ROOT = Path(__file__).resolve().parents[1]
LEDGER = json.loads((ROOT / "bounties" / "ledger.json").read_text(encoding="utf-8"))

EXISTING_TOOLCHAIN = {
    "crust_evidence", "crust_research_list", "crust_research_search", "crust_research_get",
    "crust_research_evidence", "crust_research_status", "crust_bounty_list", "crust_bounty_status",
    "crust_svm_research_wave", "crust_bounties", "crust_contributor_guide", "crust_install_guide",
    "crust_check", "crust_compile", "crust_targets", "crust_example", "crust_devnet_programs",
    "crust_devnet_compare", "crust_benchmarks", "crust_compute_profile",
    "crust_farm_discover", "crust_farm_permissions", "crust_farm_evidence", "crust_farm_simulate",
}
NEW_TOOLS = {"crust_bounty_overview", "crust_bounty_detail", "crust_bounty_tracks"}
IMP_TOOLS = {"crust_imp_schema", "crust_imp_evidence"}
M2_TOOLS = {"crust_compiler_info", "crust_launch_discovery"}
VIEW_KEYS = {"slot_id", "title", "status", "reward_sol", "deadline", "issue_url"}


def ledger_fetch():
    return json.loads(json.dumps(LEDGER))


def live_board(**overrides):
    data = ledger_fetch()
    data.update({"source": "github:Solizardking/Crust@main", "fresh": True,
                 "last_remote_sync": datetime.now(timezone.utc).isoformat(),
                 "claim_form_available": True, "universal_claims_threshold": 100,
                 "universal_claims_open": False})
    counts = {k: sum(s["status"] == k for s in data["slots"]) for k in ("open", "active", "accepted", "paid")}
    data["accepted_for_cutover"] = counts["accepted"] + counts["paid"]
    data.update(overrides)
    return data


def expected_track_count():
    """Families in the committed ledger; it grows, so tests derive the count instead of pinning it."""
    return len({cp.track_of(s["slot_id"]) for s in LEDGER["slots"]})


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(cp._CACHE.update, at=0.0, data=None)
        cp._CACHE.update(at=0.0, data=None)
        patcher = patch.object(cp, "_fetch", side_effect=OSError("offline test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class CompatibilityTests(Base):
    def test_existing_tools_still_registered_and_read_only(self):
        names = set(toolchain.TOOL_NAMES)
        self.assertTrue(EXISTING_TOOLCHAIN <= names)
        self.assertEqual(names, EXISTING_TOOLCHAIN | NEW_TOOLS | IMP_TOOLS | M2_TOOLS)
        self.assertEqual(len(EXISTING_TOOLCHAIN), 24)
        self.assertEqual(len(toolchain.TOOL_NAMES), 31)
        for tool in toolchain.TOOLS:
            self.assertTrue(tool["annotations"]["readOnlyHint"], tool["name"])
            self.assertFalse(tool["inputSchema"]["additionalProperties"], tool["name"])
        hub_names = {t["name"] for t in hub.MCP_TOOLS}
        self.assertEqual(len(hub_names), len(toolchain.TOOL_NAMES) + 6)  # hosted tools/list = toolchain + 5 hub + faucet
        self.assertEqual(len(hub_names), 37)
        self.assertIn("crust_faucet_claim", hub_names)

    def test_existing_schemas_unchanged(self):
        specs = {t["name"]: t["inputSchema"] for t in toolchain.TOOLS}
        self.assertEqual(specs["crust_bounty_status"], {
            "type": "object", "properties": {"slot_id": {"type": "string", "pattern": "^[A-Za-z0-9._-]{1,80}$"}},
            "required": [], "additionalProperties": False})
        for name in ("crust_bounties", "crust_contributor_guide", "crust_svm_research_wave", "crust_bounty_overview", "crust_bounty_tracks"):
            self.assertEqual(specs[name]["properties"], {}, name)
        self.assertEqual(specs["crust_bounty_list"]["required"], [])
        self.assertEqual(set(specs["crust_bounty_list"]["properties"]),
                         {"track", "status", "keyword", "limit", "cursor", "offset"})
        self.assertEqual(specs["crust_bounty_detail"]["required"], ["slot_id"])

    def test_default_list_is_legacy_catalog(self):
        legacy = cp.catalog()
        self.assertEqual(toolchain.call_tool("crust_bounty_list", {}), legacy)
        self.assertEqual(toolchain.call_tool("crust_bounties", {}), legacy)
        self.assertEqual(cp.list_slots({}), legacy)
        self.assertEqual(set(legacy) , {"status", "live_status", "board", "updated_at", "synced_at", "note", "open_slots", "totals"})
        self.assertTrue(all(set(s) == VIEW_KEYS for s in legacy["open_slots"]))
        self.assertTrue(all(s["status"] == "open" for s in legacy["open_slots"]))
        reserved = {s["slot_id"] for s in cp.research_wave()["slots"]}
        self.assertFalse(reserved & {s["slot_id"] for s in legacy["open_slots"]})

    def test_default_list_matches_live_shaped_board(self):
        data = live_board()
        with patch.object(cp, "_board", return_value=(data, "live")):
            legacy = cp.catalog()
            self.assertEqual(toolchain.call_tool("crust_bounty_list", {}), legacy)
        self.assertTrue(legacy["live_status"])

    def test_status_without_id_is_research_wave_and_with_id_is_legacy_view(self):
        self.assertEqual(toolchain.call_tool("crust_bounty_status", {}), cp.research_wave())
        slot = toolchain.call_tool("crust_bounty_status", {"slot_id": "BOT-02"})
        self.assertTrue(slot["found"])
        self.assertEqual(set(slot["slot"]), VIEW_KEYS)

    def test_unknown_arguments_rejected(self):
        for name, args in (("crust_bounty_list", {"wallet": "x"}), ("crust_bounty_overview", {"x": 1}),
                           ("crust_bounty_tracks", {"x": 1}), ("crust_bounty_detail", {}),
                           ("crust_bounty_detail", {"slot_id": "BOT-02", "extra": 1}),
                           ("crust_bounties", {"status": "all"})):
            with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                toolchain.call_tool(name, args)


class OverviewTests(Base):
    def test_overview_totals_match_ledger(self):
        out = toolchain.call_tool("crust_bounty_overview", {})
        counts = {k: sum(s["status"] == k for s in LEDGER["slots"]) for k in ("open", "active", "accepted", "paid")}
        for k, v in counts.items():
            self.assertEqual(out["totals"][k], v)
        self.assertEqual(out["totals"]["slots"], len(LEDGER["slots"]))
        cut = out["cutover"]
        self.assertEqual(cut["accepted_plus_paid"], counts["accepted"] + counts["paid"])
        self.assertEqual(cut["remaining_to_100"], max(0, 100 - cut["accepted_plus_paid"]))
        self.assertEqual(cut["milestone_reached"], cut["accepted_plus_paid"] >= 100)
        self.assertEqual(out["board"], "https://bounty.crust.trade")
        self.assertEqual(out["claim"], "https://crust.trade/claim")
        self.assertEqual(out["status"], "snapshot")
        self.assertFalse(out["live_status"])
        self.assertIn("updated_at", out)
        self.assertIn("synced_at", out)
        self.assertEqual(out["tracks"], expected_track_count())

    def test_overview_live_claim_fields_and_no_private_data(self):
        data = live_board()
        with patch.object(cp, "_board", return_value=(data, "live")):
            out = cp.overview()
        self.assertEqual(out["status"], "live")
        self.assertIs(out["cutover"]["claim_form_available"], True)
        self.assertIs(out["cutover"]["universal_claims_open"], False)
        self.assertFalse(out["cutover"]["count_mismatch"])
        blob = json.dumps(out).lower()
        for private in ("contributor_id", "wallet", "address", "tx_signature", "payout_address"):
            self.assertNotIn(private, blob)

    def test_overview_flags_published_count_mismatch(self):
        data = live_board(accepted_for_cutover=3)
        with patch.object(cp, "_board", return_value=(data, "live")):
            out = cp.overview()
        self.assertTrue(out["cutover"]["count_mismatch"])
        self.assertEqual(out["cutover"]["published_accepted_for_cutover"], 3)

    def test_overview_milestone_boundary(self):
        data = ledger_fetch()
        for s in data["slots"]:
            s["status"] = "accepted"
        with patch.object(cp, "_board", return_value=(data, "snapshot")):
            cut = cp.overview()["cutover"]
        self.assertTrue(cut["milestone_reached"])
        self.assertEqual(cut["remaining_to_100"], 0)
        self.assertIsNone(cut["claim_form_available"])

    def test_unavailable_board(self):
        with patch.object(cp, "_board", return_value=({}, "unavailable")):
            out = cp.overview()
            self.assertEqual(out["status"], "unavailable")
            self.assertIsNone(out["totals"])
            self.assertEqual(cp.tracks()["tracks"], [])
            self.assertFalse(cp.detail("BOT-02")["found"])
            self.assertEqual(cp.list_slots({"status": "all"})["status"], "unavailable")


class ListFilterTests(Base):
    def test_status_all_and_pagination(self):
        first = toolchain.call_tool("crust_bounty_list", {"status": "all", "limit": 50})
        self.assertEqual(first["matched"], len(LEDGER["slots"]))
        self.assertEqual(first["returned"], 50)
        self.assertEqual(first["next_cursor"], "50")
        seen = [s["slot_id"] for s in first["slots"]]
        cursor = first["next_cursor"]
        while cursor:
            page = toolchain.call_tool("crust_bounty_list", {"status": "all", "limit": 50, "cursor": cursor})
            seen += [s["slot_id"] for s in page["slots"]]
            cursor = page["next_cursor"]
        self.assertEqual(seen, [s["slot_id"] for s in LEDGER["slots"]])
        offset = toolchain.call_tool("crust_bounty_list", {"status": "all", "limit": 50, "offset": 50})
        self.assertEqual([s["slot_id"] for s in offset["slots"]], seen[50:100])

    def test_status_open_filter_matches_default_membership(self):
        default_ids = [s["slot_id"] for s in cp.catalog()["open_slots"]]
        filtered = toolchain.call_tool("crust_bounty_list", {"status": "open"})
        self.assertEqual([s["slot_id"] for s in filtered["slots"]], default_ids)
        for s in filtered["slots"]:
            self.assertTrue(VIEW_KEYS <= set(s))
            self.assertEqual(s["track"], cp.track_of(s["slot_id"]))

    def test_track_keyword_and_status_filters(self):
        bot = toolchain.call_tool("crust_bounty_list", {"track": "bot", "status": "all"})
        self.assertEqual(bot["matched"], sum(cp.track_of(s["slot_id"]) == "BOT" for s in LEDGER["slots"]))
        self.assertTrue(all(s["track"] == "BOT" for s in bot["slots"]))
        accepted = toolchain.call_tool("crust_bounty_list", {"status": "accepted", "limit": 50})
        self.assertEqual(accepted["matched"], sum(s["status"] == "accepted" for s in LEDGER["slots"]))
        kw = toolchain.call_tool("crust_bounty_list", {"status": "all", "keyword": "Crust Bot", "limit": 50})
        self.assertGreater(kw["matched"], 0)
        self.assertLessEqual(kw["matched"], len(LEDGER["slots"]))
        none = toolchain.call_tool("crust_bounty_list", {"status": "all", "keyword": "zz-no-such-keyword"})
        self.assertEqual((none["matched"], none["slots"], none["next_cursor"]), (0, [], None))

    def test_filtered_rows_expose_issue_links_and_no_contributor_fields(self):
        out = toolchain.call_tool("crust_bounty_list", {"status": "all", "limit": 50, "offset": 0})
        for s in out["slots"]:
            self.assertTrue(s["issue_url"] is None or s["issue_url"].startswith("https://github.com/Solizardking/"))
            for private in ("contributor", "contributor_id", "contributor_x", "tx_signature", "note"):
                self.assertNotIn(private, s)
        derived = toolchain.call_tool("crust_bounty_list", {"status": "all", "keyword": "Raydium quote benchmark: independent", "limit": 5})
        self.assertTrue(any(s["issue_url_derived"] for s in derived["slots"]))

    def test_boundaries_rejected(self):
        bad = [{"limit": 0}, {"limit": 51}, {"limit": "5"}, {"limit": True}, {"limit": 2.5},
               {"offset": -1}, {"offset": "1"}, {"cursor": "-1"}, {"cursor": "abc"}, {"cursor": 3},
               {"cursor": "1", "offset": 2}, {"status": "closed"}, {"status": 1}, {"track": "a b"},
               {"track": ""}, {"keyword": ""}, {"keyword": "x" * 81}]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ValueError):
                toolchain.call_tool("crust_bounty_list", args)
        ok = toolchain.call_tool("crust_bounty_list", {"cursor": "2", "offset": 2, "limit": 1, "status": "all"})
        self.assertEqual(ok["filters"]["offset"], 2)

    def test_offset_past_end_is_empty(self):
        out = toolchain.call_tool("crust_bounty_list", {"status": "all", "offset": 5000})
        self.assertEqual((out["returned"], out["next_cursor"]), (0, None))


class DetailTests(Base):
    def test_open_slot_detail(self):
        # The committed ledger may have no open slot, so reopen one in a copy of the snapshot.
        data = ledger_fetch()
        next(s for s in data["slots"] if s["slot_id"] == "BOT-04").update(
            status="open", stage="open_for_activation", accepted_at=None, activated_at=None)
        with patch.object(cp, "_board", return_value=(data, "snapshot")):
            out = toolchain.call_tool("crust_bounty_detail", {"slot_id": "BOT-04"})
        self.assertTrue(out["found"])
        self.assertEqual(out["slot"]["status"], "open")
        self.assertTrue(out["listed_in_open_catalog"])
        self.assertEqual(out["lifecycle_stage"], "open_for_activation")
        self.assertIn("activation", out["availability"])
        self.assertIn("cached", out["availability"])  # offline snapshot labeled
        self.assertEqual(out["slot"]["links"]["issue_url"], "https://github.com/Solizardking/Crust/issues/667")
        self.assertEqual(out["eligibility"], "unknown_needs_human_confirmation")
        self.assertIn("never inferred from names", out["non_binding"])
        for private in ("contributor", "contributor_id", "contributor_x", "tx_signature"):
            self.assertNotIn(private, out["slot"])

    def test_accepted_and_reserved_and_unknown(self):
        accepted = cp.detail("SVMN-B01")
        self.assertEqual(accepted["slot"]["status"], "accepted")
        self.assertFalse(accepted["listed_in_open_catalog"])
        self.assertIn("Accepted is not paid", accepted["availability"])
        self.assertTrue(accepted["slot"]["reserved_research_wave"])
        missing = toolchain.call_tool("crust_bounty_detail", {"slot_id": "NOPE-99"})
        self.assertFalse(missing["found"])
        for bad in ("", "bad id", "x" * 81, 5, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cp.detail(bad)

    def test_live_detail_has_no_cached_warning(self):
        with patch.object(cp, "_board", return_value=(live_board(), "live")):
            out = cp.detail("BOT-02")
        self.assertNotIn("cached snapshot", out["availability"])


class TrackTests(Base):
    def test_tracks_cover_every_slot(self):
        out = toolchain.call_tool("crust_bounty_tracks", {})
        self.assertEqual(out["track_count"], expected_track_count())
        self.assertEqual(sum(t["slots"] for t in out["tracks"]), len(LEDGER["slots"]))
        for key in ("open", "active", "accepted", "paid"):
            self.assertEqual(sum(t[key] for t in out["tracks"]), sum(s["status"] == key for s in LEDGER["slots"]))
        names = {t["track"] for t in out["tracks"]}
        self.assertTrue({"BOT", "crust-svm", "crust-<issue>", "R", "SVMN", "PERPS", "IMP", "BUILD", "SB"} <= names)
        bot = next(t for t in out["tracks"] if t["track"] == "BOT")
        self.assertEqual(bot["listed_open"], sum(1 for s in cp.catalog()["open_slots"] if s["slot_id"].startswith("BOT")))
        self.assertTrue(all(t["funding"] == "committed" for t in out["tracks"]))

    def test_unfunded_proposal_labeled(self):
        data = ledger_fetch()
        data["slots"].append({"slot_id": "PROP-01", "title": "Proposal", "status": "open", "reward_sol": 0,
                              "reward_label": "unfunded proposal", "issue_url": "https://github.com/Solizardking/Crust/issues/1"})
        with patch.object(cp, "_board", return_value=(data, "snapshot")):
            out = cp.tracks()
        prop = next(t for t in out["tracks"] if t["track"] == "PROP")
        self.assertEqual(prop["funding"], "unfunded_proposal")
        self.assertEqual(out["track_count"], expected_track_count() + 1)

    def test_track_derivation(self):
        cases = {"crust-235-1": "crust-<issue>", "crust-svm-2": "crust-svm", "R3-01": "R",
                 "BTC-CLARITY-R01": "BTC", "DOCS-VI-01": "DOCS", "BOT-02": "BOT"}
        for slot, track in cases.items():
            self.assertEqual(cp.track_of(slot), track)


class DiscoveryAndPortalTests(unittest.TestCase):
    def test_well_known_mcp_json_requires_clerk_oauth(self):
        meta = json.loads((ROOT / "site" / ".well-known" / "mcp.json").read_text(encoding="utf-8"))
        auth = meta["authentication"]
        self.assertIs(auth["required"], True)
        self.assertEqual(auth["authorization_servers"], ["https://clerk.crust.trade"])
        self.assertEqual(auth["resource"], "https://crust.trade/mcp")
        self.assertEqual(meta["transport"]["url"], "https://crust.trade/mcp")

    def test_plugin_manifests_unchanged_and_identical(self):
        a = (ROOT / "site" / "crust-mcp.json").read_bytes()
        b = (ROOT / "plugins" / "crust" / "mcp.json").read_bytes()
        self.assertEqual(a, b)
        self.assertNotIn(b"authentication", a)

    def test_portal_markup_and_prompt(self):
        html = (ROOT / "site" / "mcp-portal.html").read_text(encoding="utf-8")
        for element in ("board-freshness", "milestone-progress", "milestone-readout", "track-chips",
                        "open-slots", "copy-agent-prompt", "webmcp-status"):
            self.assertIn('id="' + element + '"', html)
        js = (ROOT / "site" / "mcp-portal.js").read_text(encoding="utf-8")
        prompt = ("Read https://crust.trade/SKILL.md and https://crust.trade/bounty.md. Connect to https://crust.trade/mcp "
                  "using your supported OAuth flow. Find one suitable available bounty, verify current terms and my "
                  "active-slot status, and propose a plan. Let me approve and post activation on GitHub. Wait for explicit "
                  "maintainer activation. Help me produce offline reproducible evidence and a small signed-off PR. Never ask "
                  "for credentials, sign transactions, or claim a reward on my behalf.")
        self.assertIn(json.dumps(prompt), js)
        self.assertIn("navigator.modelContext", js)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_webmcp_hook_in_node(self):
        script = r'''
const fs = require("fs"), vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const board = {status:"live", live_status:true, synced_at:"t", totals:{open:4,active:29,accepted:78,paid:0,slots:111,total_sol:27.75},
  open_slots:[{slot_id:"BOT-02",title:"a",status:"open",reward_sol:0.25,deadline:"2027-01-06",issue_url:"https://github.com/Solizardking/Crust/issues/665"},
              {slot_id:"BOT-03",title:"b",status:"open",reward_sol:0.25,deadline:"2027-01-06",issue_url:"https://github.com/Solizardking/Crust/issues/666"}]};
function el(){ return {children:[], dataset:{}, textContent:"", className:"", value:0, disabled:false, style:{},
  append(...c){this.children.push(...c)}, replaceChildren(){this.children=[]}, addEventListener(k,f){this["on"+k]=f}, setAttribute(){}}; }
async function run(withApi){
  const ids = {}; const calls = []; const registered = [];
  const document = {getElementById(i){ return ids[i] || (ids[i]=el()); }, createElement(){ return el(); }};
  const fetch = async (url, opts) => { calls.push([url, opts && opts.method || "GET"]); return {ok:true, status:200, json: async () => board}; };
  const navigator = withApi ? {modelContext:{registerTool(t){registered.push(t)}}} : {};
  const ctx = {document, fetch, navigator, setInterval(){}, console, Error, String, Number, Array, Object, Math, JSON, Set};
  vm.createContext(ctx); vm.runInContext(src, ctx);
  await new Promise(r => setTimeout(r, 20));
  const out = {registered: registered.map(t => t.name), calls, status: ids["webmcp-status"] && ids["webmcp-status"].textContent,
               badge: ids["board-freshness"] && ids["board-freshness"].textContent, milestone: ids["milestone-readout"] && ids["milestone-readout"].textContent};
  if (withApi) {
    const byName = Object.fromEntries(registered.map(t => [t.name, t]));
    out.readOnly = registered.every(t => t.annotations && t.annotations.readOnlyHint === true);
    out.overview = await byName.crust_web_bounty_overview.execute({});
    out.list = await byName.crust_web_bounty_list.execute({track:"bot"});
    out.tracks = await byName.crust_web_bounty_tracks.execute({});
  }
  return out;
}
(async () => { console.log(JSON.stringify({with: await run(true), without: await run(false)})); })();
'''
        proc = subprocess.run(["node", "-e", script, str(ROOT / "site" / "mcp-portal.js")],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)
        w = res["with"]
        self.assertEqual(w["registered"], ["crust_web_bounty_overview", "crust_web_bounty_list", "crust_web_bounty_tracks"])
        self.assertTrue(w["readOnly"])
        self.assertEqual(w["overview"]["milestone"]["accepted_plus_paid"], 78)
        self.assertEqual(w["overview"]["freshness"], "live")
        self.assertEqual(len(w["list"]["open_slots"]), 2)
        self.assertEqual(w["tracks"]["tracks"], [{"track": "BOT", "listed_open": 2}])
        self.assertEqual(w["badge"], "LIVE")
        self.assertTrue(w["milestone"].startswith("78 / 100"))
        for url, method in w["calls"] + res["without"]["calls"]:
            self.assertEqual((url, method), ("/api/site/mcp-board", "GET"))
        self.assertEqual(res["without"]["registered"], [])
        self.assertIn("not supported", res["without"]["status"])


if __name__ == "__main__":
    unittest.main()
