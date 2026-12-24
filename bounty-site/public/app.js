(function () {
  "use strict";
  var state = { data: null, status: "", q: "" };
  var $ = function (id) { return document.getElementById(id); };
  var STAGE = {
    open_for_activation: "Open for activation: comment your plan on the issue",
    activation_requested: "Activation requested, awaiting maintainer",
    activated_report_pending: "Activated: report pending",
    activated_pr_pending: "Activated: PR pending",
    report_submitted: "Report posted: awaiting review",
    accepted_awaiting_address: "Accepted: awaiting payout address (private DM)",
    paid: "Paid"
  };
  var LABEL = { open: "Open", active: "Active", accepted: "Accepted · payout pending", paid: "Paid" };
  var ORDER = { open: 0, active: 1, accepted: 2, paid: 3 };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function link(href, text, cls) {
    var a = el("a", cls, text);
    a.href = href; a.rel = "noopener"; a.target = "_blank";
    return a;
  }
  function sol(x) { return (Math.round((Number(x) || 0) * 100) / 100).toFixed(2) + " SOL"; }
  function slotsWord(n) { return n + (n === 1 ? " slot" : " slots"); }
  function when(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
  }

  function renderKpis(t) {
    $("k-available").textContent = sol(t.available_sol);
    $("k-available-sub").textContent = slotsWord(t.available_slots) + " open";
    $("k-total").textContent = sol(t.total_sol);
    $("k-total-sub").textContent = slotsWord(t.slots) + " total";
    $("k-active").textContent = sol(t.active_sol);
    $("k-active-sub").textContent = slotsWord(t.active_slots);
    $("k-accepted").textContent = sol(t.accepted_sol);
    $("k-accepted-sub").textContent = slotsWord(t.accepted_slots);
    $("k-paid").textContent = sol(t.paid_sol);
    $("k-paid-sub").textContent = slotsWord(t.paid_slots);
    document.querySelectorAll("[data-count]").forEach(function (c) {
      var k = c.getAttribute("data-count");
      c.textContent = k === "all" ? t.slots : t[k + "_slots"];
    });
  }

  function card(s) {
    var c = el("article", "card");
    c.dataset.status = s.status;
    var head = el("div", "card-head");
    var left = el("div");
    left.appendChild(el("span", "slot-id", s.slot_id + " · "));
    left.appendChild(link(s.issue_url, "#" + s.issue, "issue-link"));
    head.appendChild(left);
    var pill = el("span", "pill");
    pill.dataset.status = s.status;
    pill.appendChild(el("i"));
    pill.appendChild(document.createTextNode(LABEL[s.status] || s.status));
    head.appendChild(pill);
    c.appendChild(head);
    c.appendChild(el("h3", null, s.title));
    if (s.scope) c.appendChild(el("p", "scope-text", s.scope));
    if (s.stage) c.appendChild(el("p", "stage", STAGE[s.stage] || s.stage));

    var kv = el("div", "kv");
    function kvItem(label, node) {
      var d = el("div");
      d.appendChild(el("p", "label", label));
      var v = el("div", "v");
      if (typeof node === "string") v.textContent = node; else if (node) v.appendChild(node);
      d.appendChild(v);
      kv.appendChild(d);
    }
    kvItem("Reward", s.reward_label || sol(s.reward_sol));
    kvItem("Contributor", s.contributor ? link("https://github.com/" + encodeURIComponent(s.contributor), "@" + s.contributor) : "Unclaimed");
    kvItem("Deadline", s.deadline || "—");
    c.appendChild(kv);

    var g = s.github;
    if (g) {
      var parts = ["Issue " + (g.state || "")];
      if (g.comments !== null && g.comments !== undefined) parts.push(g.comments + " comments");
      var act = el("p", "activity");
      act.textContent = parts.join(" · ");
      if (g.last_comment) {
        act.appendChild(document.createTextNode(" · last: "));
        act.appendChild(link(g.last_comment.url, "@" + g.last_comment.author + " " + when(g.last_comment.created_at)));
      }
      if (g.linked_prs && g.linked_prs.length) {
        act.appendChild(document.createTextNode(" · linked PRs: "));
        g.linked_prs.forEach(function (p, i) {
          if (i) act.appendChild(document.createTextNode(", "));
          act.appendChild(link(p.url, "#" + p.number + " (" + p.state + ")"));
        });
      }
      c.appendChild(act);
    }
    if (s.note) c.appendChild(el("p", "note", s.note));
    if (s.status === "paid" && s.receipt_url) {
      var amt = s.paid_amount !== null && s.paid_amount !== undefined ? s.paid_amount + " " + (s.paid_asset || "SOL") + " · " : "";
      c.appendChild(link(s.receipt_url, "✓ Paid " + amt + "view on Solscan ↗", "receipt"));
    } else if (s.status === "accepted" && state.data.claims_open) {
      c.appendChild(link("/claim", "Claim your payout →", "cta"));
    } else if (s.status === "open") {
      c.appendChild(link(s.issue_url, "Request activation on GitHub →", "cta"));
    }
    return c;
  }

  function render() {
    var d = state.data;
    if (!d) return;
    renderKpis(d.totals);
    var q = state.q.trim().toLowerCase();
    var slots = d.slots.filter(function (s) {
      if (state.status && s.status !== state.status) return false;
      if (!q) return true;
      var hay = [s.slot_id, "#" + s.issue, s.issue, s.title, s.scope, s.contributor, s.note, s.status].join(" ").toLowerCase();
      return hay.indexOf(q) !== -1;
    }).sort(function (a, b) { return ORDER[a.status] - ORDER[b.status] || a.issue - b.issue || a.slot_id.localeCompare(b.slot_id); });
    var root = $("cards");
    root.textContent = "";
    if (!slots.length) root.appendChild(el("p", "empty", "No bounty slots match this filter."));
    slots.forEach(function (s) { root.appendChild(card(s)); });
    $("meta").textContent = "Payout deadline " + d.payout_deadline + " · ledger synced " + when(d.synced_at || d.last_sync) + " · source " + (d.source || "ledger");
  }

  function load() {
    return fetch("/api/bounties", { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (d) { state.data = d; render(); }).catch(function (e) {
      if (!state.data) $("cards").textContent = "";
      if (!state.data) $("cards").appendChild(el("p", "empty", "Could not load bounties: " + e.message));
    });
  }

  document.querySelectorAll("#tabs button").forEach(function (b) {
    b.addEventListener("click", function () {
      state.status = b.getAttribute("data-status");
      document.querySelectorAll("#tabs button").forEach(function (x) { x.setAttribute("aria-selected", x === b ? "true" : "false"); });
      render();
    });
  });
  $("search").addEventListener("input", function (e) { state.q = e.target.value; render(); });

  function setLive(st, text) { $("live").dataset.state = st; $("live-text").textContent = text; }
  function connect() {
    if (!window.EventSource) { setLive("offline", "Auto-refresh"); setInterval(load, 30000); return; }
    var es = new EventSource("/api/events");
    es.addEventListener("hello", function () { setLive("live", "Live"); });
    es.addEventListener("update", function () { load(); });
    es.onerror = function () { setLive("offline", "Reconnecting"); };
    es.onopen = function () { setLive("live", "Live"); load(); };
  }
  load();
  connect();
  setInterval(load, 60000);
})();
