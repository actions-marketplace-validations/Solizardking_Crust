/* Public board; authenticated MCP clients connect at the canonical resource.
   WebMCP registration below is a progressive, read-only enhancement over the
   same-origin public board JSON (/api/site/mcp-board). It never calls /mcp,
   never reads or sends tokens, and does nothing when the browser has no API. */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  let id = 0;
  async function call(name, args = {}) {
    const r = await fetch("/mcp", {
      method: "POST",
      headers: {"Content-Type":"application/json","Accept":"application/json, text/event-stream"},
      body: JSON.stringify({jsonrpc:"2.0", id:++id, method:"tools/call", params:{name,arguments:args}})
    });
    if (r.status === 401 || r.status === 421) throw new Error("Connect an OAuth-capable MCP client at https://crust.trade/mcp, or open Studio.");
    if (!r.ok) throw new Error("MCP unavailable");
    const body = await r.json();
    if (body.error || body.result?.isError || !body.result?.structuredContent) throw new Error("Tool unavailable");
    return body.result.structuredContent;
  }

  const AGENT_PROMPT = "Read https://crust.trade/SKILL.md and https://crust.trade/bounty.md. Connect to https://crust.trade/mcp using your supported OAuth flow. Find one suitable available bounty, verify current terms and my active-slot status, and propose a plan. Let me approve and post activation on GitHub. Wait for explicit maintainer activation. Help me produce offline reproducible evidence and a small signed-off PR. Never ask for credentials, sign transactions, or claim a reward on my behalf.";
  const BOARD_SOURCE = "https://bounty.crust.trade/api/bounties";
  const MILESTONE = 100;

  function trackOf(slotId) {
    const sid = String(slotId || "");
    if (sid.startsWith("crust-svm")) return "crust-svm";
    if (sid.startsWith("crust-")) return "crust-<issue>";
    const m = sid.match(/^[A-Za-z]+/);
    return m ? m[0].toUpperCase() : sid;
  }

  // Same-origin public board projection (the server reads the public board JSON at BOARD_SOURCE).
  async function publicBoard() {
    const response = await fetch("/api/site/mcp-board", {credentials: "omit", cache: "no-store"});
    if (!response.ok) throw new Error("Board unavailable");
    const b = await response.json();
    if (!b || typeof b !== "object" || !b.totals) throw new Error("No board totals");
    return b;
  }

  function freshness(b) {
    if (b.status === "unavailable") return "unavailable";
    return b.live_status === true && b.status === "live" ? "live" : "cached";
  }

  let board = null;
  let trackFilter = null;

  function renderSlots() {
    const box = $("open-slots"), chips = $("track-chips");
    if (!box || !chips) return;
    box.replaceChildren(); chips.replaceChildren();
    const slots = Array.isArray(board?.open_slots) ? board.open_slots : [];
    const tracks = [...new Set(slots.map(s => trackOf(s.slot_id)))].sort();
    if (trackFilter && !tracks.includes(trackFilter)) trackFilter = null;
    const mkChip = (label, value) => {
      const chip = document.createElement("button");
      chip.type = "button"; chip.textContent = label;
      chip.setAttribute("aria-pressed", String(trackFilter === value));
      chip.addEventListener("click", () => { trackFilter = value; renderSlots(); });
      chips.append(chip);
    };
    if (slots.length) {
      mkChip("All open tracks", null);
      for (const t of tracks) mkChip(t + " (" + slots.filter(s => trackOf(s.slot_id) === t).length + ")", t);
    }
    for (const s of slots.filter(s => !trackFilter || trackOf(s.slot_id) === trackFilter)) {
      const card = document.createElement("article"); card.className = "card slot-card";
      const head = document.createElement("h3"); head.textContent = String(s.slot_id) + " · " + String(s.title || "");
      const meta = document.createElement("p");
      meta.textContent = "Track " + trackOf(s.slot_id) + " · " + String(s.status) + " · " + String(s.reward_sol) + " SOL · deadline " + String(s.deadline || "see issue");
      card.append(head, meta);
      if (typeof s.issue_url === "string" && /^https:\/\/github\.com\/Solizardking\//.test(s.issue_url)) {
        const a = document.createElement("a"); a.href = s.issue_url; a.rel = "noopener noreferrer"; a.textContent = "Issue and terms ↗";
        card.append(a);
      }
      const next = document.createElement("p");
      next.textContent = "Listed open for activation requests. Request activation on the issue and wait for explicit maintainer activation." + (freshness(board) === "live" ? "" : " Cached board: cached results are not availability.");
      card.append(next);
      box.append(card);
    }
    if (!slots.length) {
      const p = document.createElement("p"); p.textContent = "No open slots are listed on this board view."; box.append(p);
    }
  }

  function renderMilestone(b) {
    const readout = $("milestone-readout"), bar = $("milestone-progress");
    if (!readout || !bar) return;
    const accepted = Number(b.totals.accepted) || 0, paid = Number(b.totals.paid) || 0;
    const sum = accepted + paid;
    readout.textContent = sum + " / " + MILESTONE + " (" + accepted + " accepted + " + paid + " paid · " + Math.max(0, MILESTONE - sum) + " to go)";
    bar.value = Math.min(MILESTONE, sum);
  }

  let refreshing = false;
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      const b = await publicBoard();
      board = b;
      const kpis = $("board-kpis"); kpis.replaceChildren();
      for (const [name, value] of [["Open",b.totals.open],["Active",b.totals.active],["Accepted",b.totals.accepted],["Paid",b.totals.paid],["Committed SOL",b.totals.total_sol]]) {
        const cell=document.createElement("article"), label=document.createElement("span"), metric=document.createElement("strong");
        cell.className="card"; label.textContent=name; metric.textContent=String(value); cell.append(label,metric); kpis.append(cell);
      }
      const state = freshness(b);
      const badge = $("board-freshness");
      if (badge) { badge.dataset.state = state; badge.textContent = state === "live" ? "LIVE" : state === "cached" ? "CACHED SNAPSHOT" : "UNAVAILABLE"; }
      $("board-status").textContent=(b.live_status?"LIVE · ":"CACHED · ")+(b.synced_at||"no refresh timestamp")+(state === "live" ? "" : " · cached results are not availability");
      renderMilestone(b);
      renderSlots();
    } catch {
      board = null;
      $("board-status").textContent="Board unavailable. Open the full board for current status.";
      $("board-kpis").replaceChildren();
      const badge = $("board-freshness");
      if (badge) { badge.dataset.state = "unavailable"; badge.textContent = "UNAVAILABLE"; }
    } finally { refreshing = false; }
  }

  const copyButton = $("copy-agent-prompt");
  if (copyButton) copyButton.addEventListener("click", async () => {
    const status = $("copy-status");
    try {
      await navigator.clipboard.writeText(AGENT_PROMPT);
      if (status) status.textContent = "Agent prompt copied.";
    } catch {
      if (status) status.textContent = "Copy unavailable in this browser. Prompt: " + AGENT_PROMPT;
    }
  });

  // ---- WebMCP (progressive enhancement, read-only public discovery) ----
  const READ_ONLY = {readOnlyHint: true};
  const NO_ARGS = {type: "object", properties: {}, additionalProperties: false};
  function boardSummary(b) {
    const t = b.totals, accepted = Number(t.accepted) || 0, paid = Number(t.paid) || 0;
    return {
      freshness: freshness(b), live_status: b.live_status === true, status: b.status,
      updated_at: b.updated_at ?? null, synced_at: b.synced_at ?? null,
      totals: t,
      milestone: {threshold: MILESTONE, accepted_plus_paid: accepted + paid,
                  remaining_to_100: Math.max(0, MILESTONE - accepted - paid),
                  milestone_reached: accepted + paid >= MILESTONE},
      board: "https://bounty.crust.trade", board_json: BOARD_SOURCE, claim: "https://crust.trade/claim",
      note: "Public board facts only. Accepted is not paid; reaching the milestone is not a payout. Cached results are not availability. No activation, signing, or payment."
    };
  }
  const webTools = [
    {name: "crust_web_bounty_overview", description: "Read-only public Crust bounty board totals, accepted-plus-paid progress toward 100, and live vs cached freshness.",
     inputSchema: NO_ARGS, annotations: READ_ONLY,
     execute: async () => boardSummary(await publicBoard())},
    {name: "crust_web_bounty_list", description: "Read-only list of open public Crust bounty slots, optionally filtered by track prefix or keyword.",
     inputSchema: {type: "object", properties: {track: {type: "string", maxLength: 40}, keyword: {type: "string", maxLength: 80}}, additionalProperties: false},
     annotations: READ_ONLY,
     execute: async (args = {}) => {
       const b = await publicBoard();
       const track = typeof args?.track === "string" ? args.track.toLowerCase() : null;
       const keyword = typeof args?.keyword === "string" ? args.keyword.toLowerCase() : null;
       const slots = (Array.isArray(b.open_slots) ? b.open_slots : []).filter(s =>
         (!track || trackOf(s.slot_id).toLowerCase() === track) &&
         (!keyword || (String(s.slot_id) + " " + String(s.title || "")).toLowerCase().includes(keyword)));
       return {...boardSummary(b), open_slots: slots.map(s => ({...s, track: trackOf(s.slot_id)}))};
     }},
    {name: "crust_web_bounty_tracks", description: "Read-only counts of currently open public Crust bounty slots by track family (derived from slot ID prefixes).",
     inputSchema: NO_ARGS, annotations: READ_ONLY,
     execute: async () => {
       const b = await publicBoard();
       const counts = {};
       for (const s of (Array.isArray(b.open_slots) ? b.open_slots : [])) { const t = trackOf(s.slot_id); counts[t] = (counts[t] || 0) + 1; }
       return {...boardSummary(b), scope: "open slots listed on the public board card", tracks: Object.keys(counts).sort().map(t => ({track: t, listed_open: counts[t]}))};
     }}
  ];

  function registerWebMcp() {
    const status = $("webmcp-status");
    const mc = typeof navigator !== "undefined" ? navigator.modelContext : undefined;
    if (!mc || typeof mc.registerTool !== "function") {
      if (status) status.textContent = "WebMCP: not supported by this browser. The public board above and https://crust.trade/mcp remain available.";
      return 0;
    }
    let registered = 0;
    for (const tool of webTools) {
      try { mc.registerTool(tool); registered++; } catch { /* ignore duplicate or rejected registration */ }
    }
    if (status) status.textContent = "WebMCP: registered " + registered + " read-only public bounty discovery tools.";
    return registered;
  }
  registerWebMcp();

  $("compile-example").addEventListener("click", async () => {
    const button=$("compile-example"); button.disabled=true;
    $("compile-status").textContent="Compiling in the Crust worker…";
    $("compile-result").textContent="";
    try {
      const target=$("target-select").value;
      const source=await call("crust_example",{target}); $("compile-source").textContent=source.source;
      const build=await call("crust_compile",{target,source:source.source});
      if(!build.ok) throw new Error("Build refused");
      $("compile-status").textContent="Built. No proof or execution performed.";
      $("compile-result").textContent="ELF: "+build.size_bytes+" bytes\nSHA-256: "+build.sha256;
      try {
        const profile=await call("crust_compute_profile",{target});
        if(profile.ok && profile.sha256===build.sha256) {
          const cu=profile.static_cu;
          $("compile-result").textContent+="\nStatic instruction count: "+profile.instruction_count+"\nStatic CU bounds: "+String(cu.min)+"–"+String(cu.max)+"\n"+profile.note;
        } else $("compile-result").textContent+="\nStatic profile unavailable or artifact mismatch.";
      } catch { $("compile-result").textContent+="\nStatic profile unavailable."; }
    } catch (error) { $("compile-status").textContent=error.message || "Compiler unavailable or build refused. Try Studio."; }
    finally { button.disabled=false; }
  });
  refresh(); setInterval(refresh,60000);
})();
