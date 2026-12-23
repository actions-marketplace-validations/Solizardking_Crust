"use strict";
// The Research Lab: shows /api/lab. It reads only. Text from files goes in as text, never as HTML.
(() => {
  const box = (id) => document.getElementById(id);
  const node = (tag, cls, ...kids) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    el.append(...kids.filter((k) => k !== null && k !== undefined && k !== ""));
    return el;
  };
  const link = (text, url) => {
    const a = node("a", "", text);
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    return a;
  };
  const words = (value) => String(value).replaceAll("_", " ");
  const count = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const STYLE = { verified: "good", matches: "good", local_checked: "good", independently_reviewed: "good", failed: "reject" };
  const chip = (text, state) => node("span", "status " + (STYLE[state] || "caution"), text);
  const field = (name, value, mono = true) => node("div", "lab-field", node("small", "", name), typeof value === "string" ? node("span", mono ? "mono" : "", value) : value);
  const bullets = (items) => node("ul", "lab-limits", ...items.map((t) => node("li", "", t)));
  const KIND = { spec_receipt: "Crust receipt with its source", spec_file: "Crust spec, proved from source", lean_file: "Lean file", c_receipt: "Crust-C receipt" };
  const NOW = {
    pinned: "Pinned at one commit in another repository.",
    same: "The file on this server has this hash.",
    changed: "This file has changed since the report. The result below is about the older version.",
    missing: "This file is no longer here. The result below is about the older version.",
  };

  // A block that builds its body when it is first opened, because there are hundreds of theorems.
  function fold(cls, head, body, open) {
    const el = node("details", cls, node("summary", "", ...head));
    const fill = () => { if (!el.dataset.full) { el.dataset.full = "1"; el.append(body()); } };
    el.addEventListener("toggle", () => { if (el.open) fill(); });
    if (open) { fill(); el.open = true; }
    return el;
  }

  function theorem(t) {
    return node("div", "lab-theorem", node("strong", "mono", t.name), node("pre", "", t.statement),
      node("small", "muted", t.axioms.length ? "Rests on " + t.axioms.join(", ") : "Uses no axioms"));
  }

  function artifact(a, open) {
    const stale = a.now === "changed" || a.now === "missing";
    return fold("lab-artifact", [node("span", "mono lab-name", a.id), node("span", "lab-side",
      stale ? chip("Changed since", "changed") : null, chip(words(a.status), a.status),
      node("span", "muted", count(a.theorems.length, "theorem")))], () => node("div", "lab-body",
      a.reason ? field("Reason", a.reason, false) : null,
      a.refutes ? field("Result", a.refutes, false) : null,
      field("Kind", KIND[a.kind] || a.kind, false),
      field("SHA-256", a.sha256 || "none"),
      field("Now", NOW[a.now], false),
      field("Replay it", `./crust lab verify '${a.id}'`),
      field("Source", link("Open on GitHub", a.url)),
      a.generated_theorems ? field("Also checked", count(a.generated_theorems, "theorem") + " that Lean generated for its data types", false) : null,
      ...a.theorems.map(theorem)), open);
  }

  function group(g, rows, open) {
    const good = rows.filter((a) => a.status === "verified").length;
    const el = fold("lab-group", [node("span", "lab-title", node("strong", "", g.title), node("span", "muted", g.about)),
      node("span", "lab-side", chip(`${good} of ${rows.length} verified`, good === rows.length ? "verified" : "partial"))],
    () => node("div", "lab-body",
      node("p", "scope-note", g.scope),
      g.limits.length ? field("Limits", bullets(g.limits), false) : null,
      g.docs.length ? field("Read", node("span", "lab-docs", ...g.docs.map((d) => link(d.title, d.url))), false) : null,
      ...rows.map((a) => artifact(a, open && rows.length === 1))), open);
    el.id = "lab-" + g.id;
    return el;
  }

  function showGroups(data, query) {
    const q = query.trim().toLowerCase();
    const out = [];
    for (const g of data.groups) {
      const whole = !q || (g.title + " " + g.about).toLowerCase().includes(q);
      const rows = whole ? g.artifacts : g.artifacts.filter((a) => a.id.toLowerCase().includes(q)
        || a.theorems.some((t) => (t.name + " " + t.statement).toLowerCase().includes(q)));
      if (rows.length) out.push(group(g, rows, Boolean(q)));
    }
    box("lab-groups").replaceChildren(...(out.length ? out : [node("div", "empty", "Nothing matches. Try a file name or a word from a theorem.")]));
  }

  function showSummary(data) {
    const s = data.summary, env = data.environment;
    const outside = data.reproductions.filter((r) => r.by.independent).length;
    const card = (label, value, note, state) => node("div", "evidence-card" + (state ? " " + state : ""), node("small", "", label), node("strong", "", value), node("p", "", note));
    box("lab-summary").replaceChildren(
      card("Proof files", `${s.verified} of ${s.artifacts} verified`, `${s.failed} failed, ${s.not_run} not run. ${count(s.theorems, "theorem")}.`, s.failed ? "reject" : s.verified === s.artifacts ? "good" : ""),
      card("Last replay", data.date.slice(0, 10) + " UTC", `Lean ${env.lean}, Crust ${String(env.crust_commit).slice(0, 9)}. Before it started, the checker had to refuse ${count(data.refused_fakes.length, "fake proof")}.`),
      card("Checked by", data.by.independent ? "An independent reviewer" : "The project itself", data.by.independent ? data.by.name : "This is not an independent review, and not an audit."),
      card("Independent reproductions", String(outside), outside ? "Listed at the end of this page." : "None yet. Yours could be the first."));
    box("lab-summary").after(field("What this does not show", bullets(data.limits), false));
  }

  function showRecords(data) {
    box("lab-records").replaceChildren(...data.records.map((r) => fold("lab-group",
      [node("span", "lab-title", node("strong", "", r.question), node("span", "muted", count(r.evidence.length, "result")))],
      () => node("div", "lab-body", ...r.evidence.map((e) => node("div", "lab-theorem",
        node("span", "lab-side", node("strong", "", words(e.kind)), chip(words(e.status), e.status)),
        node("p", "", e.scope), e.command ? node("pre", "", e.command) : null)),
      field("Limits", bullets(r.limitations), false), field("Record", link("Open on GitHub", r.url))))));
  }

  function showPins(data) {
    const row = (name, detail, state, reason) => node("div", "lab-row", node("span", "lab-title", node("strong", "mono", name), node("span", "muted", detail)),
      node("span", "lab-side", chip(words(state), state)), reason ? node("p", "muted", reason) : null);
    box("lab-pins").replaceChildren(
      ...data.programs.map((p) => row(p.program, `${p.title} on ${p.cluster}. SHA-256 ${p.elf_sha256}.` + (p.slot ? ` Read at slot ${p.slot}.` : "")
        + (p.upgrade_authority ? " It can still be upgraded, so this can change." : ""), p.status, p.reason)),
      ...data.baselines.map((b) => row(`${b.repository.split("/")[1]}: ${b.path}`, `Baseline ${b.baseline}, commit ${b.commit.slice(0, 9)}.`, b.status, b.reason)));
  }

  function showReproductions(data) {
    box("lab-reproductions").replaceChildren(...data.reproductions.map((r) => node("div", "lab-row",
      node("span", "lab-title", node("strong", "", r.by.name || "Not named"), node("span", "muted", `${r.date.slice(0, 10)}. ${r.summary.verified} of ${r.summary.artifacts} verified, ${r.summary.failed} failed.`)),
      node("span", "lab-side", chip(r.by.independent ? "Says independent" : "Not independent", "reported"), link("Report", r.url)))));
  }

  let started = false;
  async function start() {
    if (started) return;
    started = true;
    try {
      const reply = await fetch("/api/lab");
      if (!reply.ok) throw Error("The report is not available.");
      const data = await reply.json();
      showSummary(data); showGroups(data, ""); showRecords(data); showPins(data); showReproductions(data);
      box("lab-search").addEventListener("input", (e) => showGroups(data, e.target.value));
      const wanted = location.hash.startsWith("#lab/") && box("lab-" + location.hash.slice(5));
      if (wanted) { wanted.open = true; wanted.scrollIntoView(); }
    } catch (error) {
      started = false;
      box("lab-summary").replaceChildren(node("div", "empty", `${error.message} You can read it on GitHub, under research/lab.`));
    }
  }

  const pill = document.querySelector('.nav-pill[data-section="lab"]');
  pill.addEventListener("click", () => { history.replaceState(null, "", "#lab"); start(); });
  document.querySelectorAll(".nav-pill").forEach((b) => b !== pill && b.addEventListener("click", () => {
    if (location.hash.startsWith("#lab")) history.replaceState(null, "", location.pathname + location.search);
  }));
  const fromHash = () => { if (location.hash === "#lab" || location.hash.startsWith("#lab/")) { const hash = location.hash; pill.click(); history.replaceState(null, "", hash); } };
  window.addEventListener("hashchange", fromHash);
  fromHash();
})();
