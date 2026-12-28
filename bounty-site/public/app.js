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
    accepted_awaiting_address: "Accepted: awaiting payout address (claim form at crust.trade/claim)",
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
    a.href = href; a.rel = "noopener noreferrer"; a.target = "_blank";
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

  function pickSlotPr(s) {
    var urls = [s.pr_url, s.submission_url];
    for (var i = 0; i < urls.length; i++) {
      if (urls[i] && typeof urls[i] === "string") {
        var m = urls[i].match(/\/pull\/(\d+)/);
        if (m) return Number(m[1]);
      }
    }
    var g = s.github;
    if (g && Array.isArray(g.linked_prs) && g.linked_prs.length) {
      if (s.contributor) {
        var who = s.contributor.toLowerCase();
        for (var j = g.linked_prs.length - 1; j >= 0; j--) {
          var lp = g.linked_prs[j];
          if (lp && lp.number && lp.author && lp.author.toLowerCase() === who) return Number(lp.number);
        }
      }
      return null;
    }
    return null;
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
    var foreign = s.issue_repo && s.issue_repo !== ((state.data && state.data.repo) || "Solizardking/Crust");
    left.appendChild(link(s.issue_url, (foreign ? s.issue_repo.split("/").pop() : "") + "#" + s.issue, "issue-link"));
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

    var actions = el("div", "card-actions");
    var hasPrimary = false;
    if (s.status === "paid" && s.receipt_url) {
      var amt = s.paid_amount !== null && s.paid_amount !== undefined ? s.paid_amount + " " + (s.paid_asset || "SOL") + " · " : "";
      actions.appendChild(link(s.receipt_url, "✓ Paid " + amt + "view on Solscan ↗", "receipt"));
      hasPrimary = true;
    } else if (s.status === "accepted" && (state.data.claim_form_available ?? state.data.claims_open)) {
      actions.appendChild(link("/claim", "Check your claim window →", "cta"));
      hasPrimary = true;
    } else if (s.status === "open") {
      actions.appendChild(link(s.issue_url, "Request activation on GitHub →", "cta"));
      hasPrimary = true;
    }

    var prNum = pickSlotPr(s);
    if (prNum && $("verify-form")) {
      var vbtn = el("button", "btn quiet btn-verify", "Verify PR #" + prNum);
      vbtn.type = "button";
      vbtn.addEventListener("click", function () {
        $("v-target").value = s.slot_id;
        $("v-pr").value = String(prNum);
        $("v-user").value = s.contributor || "";
        var sec = $("verify");
        if (sec && typeof sec.scrollIntoView === "function") {
          sec.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        runVerify();
      });
      actions.appendChild(vbtn);
      hasPrimary = true;
    }
    if (hasPrimary) c.appendChild(actions);
    return c;
  }

  // Payout schedule: early Dec 30 / Dec 31 commitments are preserved on their
  // original schedule; universal claims require owner approval. Counts come from
  // the full ledger so they stay accurate as slots move.
  function payoutSchedule(d) {
    var all = Array.isArray(d.all_slots) ? d.all_slots : (d.slots || []);
    // A slot's payout date is its explicit payout_due when recorded, else its deadline.
    function payoutDate(x) { return x.payout_due || x.deadline; }
    function cohort(day) {
      var rows = all.filter(function (x) { return x.status === "accepted" && payoutDate(x) === day; });
      var amount = rows.reduce(function (n, x) { return n + (Number(x.reward_sol) || 0); }, 0);
      return rows.length + " accepted, " + sol(amount);
    }
    var gate = all.filter(function (x) { return x.status === "accepted" || x.status === "paid"; }).length;
    var threshold = d.universal_claims_threshold || 100;
    return "Payout schedule: original 2026-12-30 (" + cohort("2026-12-30") + ") and 2026-12-31 (" + cohort("2026-12-31") +
      ") commitments preserved on their original schedule · universal claims at crust.trade/claim require owner approval and " +
      threshold + " accepted (" + gate + " / " + threshold + ")";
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
    $("meta").textContent = payoutSchedule(d) + " · board checked " + when(d.last_remote_sync || d.last_sync) + " · source " + (d.source || "ledger");
  }

  function load() {
    return fetch("/api/bounties", { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (d) { state.data = d; render(); setLive(d.fresh === true || (d.fresh === undefined && String(d.source).startsWith("github:")) ? "live" : "offline", d.fresh === true || (d.fresh === undefined && String(d.source).startsWith("github:")) ? "Live" : "Cached"); }).catch(function (e) {
      setLive("offline", "Unavailable");
      if (!state.data) $("cards").textContent = "";
      if (!state.data) $("cards").appendChild(el("p", "empty", "Could not load bounties: " + e.message));
    });
  }

  // Four-gate claim eligibility verifier
  function showErrors(lines) {
    var box = $("v-errors");
    if (!box) return;
    box.textContent = "";
    if (!lines || !lines.length) {
      box.hidden = true;
      return;
    }
    var ul = el("ul");
    lines.forEach(function (msg) { ul.appendChild(el("li", null, msg)); });
    box.appendChild(ul);
    box.hidden = false;
  }

  function setGate(key, pillId, detailId, checks, details) {
    var passed = checks && checks[key] === true;
    var pill = $(pillId);
    var detail = $(detailId);
    if (!pill || !detail) return;
    pill.textContent = passed ? "PASS" : "FAIL";
    pill.dataset.state = passed ? "pass" : "fail";
    detail.textContent = (details && details[key]) || (passed ? "verified" : "failed");
  }

  function renderVerifyResult(report, qs) {
    var resultBox = $("v-result");
    var badge = $("v-badge");
    var summary = $("v-summary");
    var checked = $("v-checked");
    var linksBox = $("v-links");
    var snippetWrap = $("v-snippet-wrap");
    var snippet = $("v-snippet");

    badge.src = "/api/verify-claim.svg?" + qs;
    badge.alt = report.eligible ? "crust claim: eligible" : "crust claim: ineligible";

    var checks = report.checks || {};
    var passedCount = ["fork", "pr_from_fork", "activated", "signoff"].filter(function (k) { return checks[k] === true; }).length;
    if (report.errors && report.errors.length) {
      summary.textContent = "Verification incomplete (" + passedCount + "/4 gates passed) — fail-closed";
      summary.dataset.state = "error";
    } else if (report.eligible) {
      summary.textContent = "Eligible for review (" + passedCount + "/4 gates passed)";
      summary.dataset.state = "pass";
    } else {
      summary.textContent = "Ineligible (" + passedCount + "/4 gates passed)";
      summary.dataset.state = "fail";
    }
    checked.textContent = report.checked_at ? "Checked " + when(report.checked_at) : "";

    setGate("fork", "vg-fork-pill", "vg-fork-detail", checks, report.details);
    setGate("pr_from_fork", "vg-pr-pill", "vg-pr-detail", checks, report.details);
    setGate("activated", "vg-act-pill", "vg-act-detail", checks, report.details);
    setGate("signoff", "vg-sign-pill", "vg-sign-detail", checks, report.details);

    if (Array.isArray(report.unsigned_commits) && report.unsigned_commits.length) {
      var listText = " Missing on: " + report.unsigned_commits.slice(0, 6).map(function (sha) { return String(sha).slice(0, 7); }).join(", ");
      if (report.unsigned_commits.length > 6) listText += " (+" + (report.unsigned_commits.length - 6) + " more)";
      $("vg-sign-detail").textContent += listText;
    }

    linksBox.textContent = "";
    var anyLink = false;
    if (report.fork_url) { linksBox.appendChild(link(report.fork_url, "Fork repository ↗", "v-ext-link")); anyLink = true; }
    if (report.pr_url) { linksBox.appendChild(link(report.pr_url, "Pull request #" + report.pr + " ↗", "v-ext-link")); anyLink = true; }
    if (report.activation_comment_url) { linksBox.appendChild(link(report.activation_comment_url, "Activation comment ↗", "v-ext-link")); anyLink = true; }
    linksBox.hidden = !anyLink;

    var origin = window.location.origin;
    var badgeUrl = origin + "/api/verify-claim.svg?" + qs;
    var jsonUrl = origin + "/api/verify-claim?" + qs;
    snippet.value = "[![crust claim](" + badgeUrl + ")](" + jsonUrl + ")";
    snippetWrap.hidden = false;

    showErrors(report.errors || []);
    resultBox.hidden = false;
  }

  function runVerify() {
    var targetRaw = ($("v-target").value || "").trim().replace(/^#/, "");
    var prRaw = ($("v-pr").value || "").trim().replace(/^#/, "");
    var userRaw = ($("v-user").value || "").trim().replace(/^@/, "");
    var btn = $("v-submit");

    if (!targetRaw) {
      $("v-result").hidden = true;
      showErrors(["Enter a slot ID (e.g. crust-258-1) or issue number (e.g. 258)."]);
      return;
    }
    if (!/^[1-9]\d{0,8}$/.test(prRaw)) {
      $("v-result").hidden = true;
      showErrors(["Enter a valid positive PR number."]);
      return;
    }

    var params = new URLSearchParams();
    if (/^[1-9]\d{0,8}$/.test(targetRaw)) params.set("issue", targetRaw);
    else params.set("slot", targetRaw);
    params.set("pr", prRaw);
    if (userRaw) params.set("user", userRaw);

    var qs = params.toString();
    btn.disabled = true;
    btn.textContent = "Checking…";
    showErrors([]);

    fetch("/api/verify-claim?" + qs, { cache: "no-cache" }).then(function (r) {
      return r.json().then(function (body) { return { ok: r.ok, status: r.status, body: body }; });
    }).then(function (res) {
      if (!res.ok) {
        $("v-result").hidden = true;
        showErrors([res.body && res.body.error ? res.body.error : "HTTP " + res.status]);
        return;
      }
      renderVerifyResult(res.body, qs);
    }).catch(function (err) {
      $("v-result").hidden = true;
      showErrors(["Could not verify claim: " + err.message]);
    }).finally(function () {
      btn.disabled = false;
      btn.textContent = "Verify claim";
    });
  }

  var form = $("verify-form");
  if (form) {
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      runVerify();
    });
  }
  var copyBtn = $("v-copy");
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var input = $("v-snippet");
      if (!input || !input.value) return;
      var done = function () {
        copyBtn.textContent = "Copied!";
        setTimeout(function () { copyBtn.textContent = "Copy badge"; }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(input.value).then(done).catch(function () {
          input.select();
          document.execCommand("copy");
          done();
        });
      } else {
        input.select();
        document.execCommand("copy");
        done();
      }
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
    es.addEventListener("hello", function () { load(); });
    es.addEventListener("update", function () { load(); });
    es.onerror = function () { setLive("offline", "Reconnecting"); };
    es.onopen = function () { load(); };
  }
  load();
  connect();
  setInterval(load, 60000);
})();
