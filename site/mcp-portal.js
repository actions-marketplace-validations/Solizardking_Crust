/* Public board; authenticated MCP clients connect at the canonical resource. */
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
  let refreshing = false;
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      const response = await fetch("/api/site/mcp-board");
      if (!response.ok) throw new Error("Board unavailable");
      const b = await response.json();
      if (!b.totals) throw new Error("No board totals");
      const kpis = $("board-kpis"); kpis.replaceChildren();
      for (const [name, value] of [["Open",b.totals.open],["Active",b.totals.active],["Accepted",b.totals.accepted],["Paid",b.totals.paid],["Committed SOL",b.totals.total_sol]]) {
        const cell=document.createElement("article"), label=document.createElement("span"), metric=document.createElement("strong");
        cell.className="card"; label.textContent=name; metric.textContent=String(value); cell.append(label,metric); kpis.append(cell);
      }
      $("board-status").textContent=(b.live_status?"LIVE · ":"CACHED · ")+(b.synced_at||"no refresh timestamp");
    } catch {
      $("board-status").textContent="Board unavailable. Open the full board for current status.";
      $("board-kpis").replaceChildren();
    } finally { refreshing = false; }
  }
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
