/* Crust account, wallet and helper. Text from people, models and servers is only ever set as text. */
(function (root) {
  "use strict";
  if (typeof document === "undefined") { root.CrustFellowship = { summarizeBoard: summarizeBoard }; return; }
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function api(path, body) {
    return fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {})
      .then(function (r) { return r.json().then(function (d) { if (!r.ok) { var e = Error(d.error || "That did not work."); e.status = r.status; throw e; } return d; }); });
  }
  /* Read one JSON object per line and hand each to `on`. */
  function stream(path, body, on) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(function (r) {
      if (!r.ok || !r.body) return r.json().then(function (d) { var e = Error(d.error || "That did not work."); e.status = r.status; throw e; });
      var reader = r.body.getReader(), decode = new TextDecoder(), left = "";
      return (function next() {
        return reader.read().then(function (part) {
          left += decode.decode(part.value || new Uint8Array(), { stream: !part.done });
          var lines = left.split("\n"); left = lines.pop();
          lines.forEach(function (line) { if (line.trim()) on(JSON.parse(line)); });
          return part.done ? undefined : next();
        });
      })();
    });
  }
  /* A small, safe subset of Markdown: code, bullets, bold and links to our own places. */
  function inline(node, text) {
    var re = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)|<?(https:\/\/[^\s<>)\]"'`]+)>?/g, at = 0, m;
    while ((m = re.exec(text))) {
      node.appendChild(document.createTextNode(text.slice(at, m.index))); at = re.lastIndex;
      if (m[1]) node.appendChild(el("code", "", m[1]));
      else if (m[2]) node.appendChild(el("strong", "", m[2]));
      else {
        var url = (m[4] || m[5]).replace(/[.,;:]+$/, ""), tail = (m[4] || m[5]).slice(url.length), host = "";
        try { host = new URL(url).hostname + new URL(url).pathname.toLowerCase(); } catch (e) { host = ""; }
        if (/^([a-z]+\.)?crust\.trade\/|^github\.com\/solizardking\/|^discord\.gg\/ghhr4vxnk$|^x\.com\/crustlanguage$|^(x|twitter)\.com\/[a-z0-9_]{1,15}\/status\/\d{1,20}$/.test(host)) {
          var a = el("a", "", m[3] || url.replace("https://", "")); a.href = url; a.target = "_blank"; a.rel = "noopener"; node.appendChild(a);
        } else node.appendChild(document.createTextNode(m[3] ? m[3] + " (" + url + ")" : url));
        node.appendChild(document.createTextNode(tail));
      }
    }
    node.appendChild(document.createTextNode(text.slice(at)));
  }
  function render(box, text, onCode) {
    box.textContent = "";
    text.split(/```/).forEach(function (part, i) {
      if (i % 2) {
        var code = part.replace(/^[a-z]*\n/, "").replace(/\n$/, ""), pre = el("pre", "", code); box.appendChild(pre);
        if (onCode) onCode(box, code);
        return;
      }
      var list = null;
      part.split("\n").forEach(function (line) {
        if (!line.trim()) { list = null; return; }
        var bullet = /^\s*([-*]|\d+\.)\s+(.*)/.exec(line), kind = bullet && bullet[1].length > 1 ? "OL" : "UL";
        if (bullet) { if (!list || list.tagName !== kind) { box.appendChild(list = el(kind)); if (kind === "OL") list.start = parseInt(bullet[1], 10); } var li = el("li"); inline(li, bullet[2]); list.appendChild(li); return; }
        list = null; var p = el("p"); inline(p, line.replace(/^#+\s*/, "")); box.appendChild(p);
      });
    });
  }

  /* ---- account */
  var me = api("/api/site/me").catch(function () { return { login: null, sign_in_ready: false, features: {} }; });
  var signin = $("signin");
  if (signin) me.then(function (d) {
    if (d.login) { signin.textContent = "Terminal"; signin.title = "Signed in as " + d.login; signin.href = "/terminal"; }
    else signin.href = d.sign_in_ready ? "/oauth/login" : "/terminal";
  });

  /* ---- wallet: connect to show an address and its balance. It never asks for a signature. */
  var std = [], wallet = null, sheet = $("wallet-sheet"), button = $("wallet");
  function add(w) { if (w && w.features && w.features["standard:connect"] && (w.chains || []).some(function (c) { return /^solana:/.test(c); }) && !std.some(function (x) { return x.name === w.name; })) std.push(w); }
  window.addEventListener("wallet-standard:register-wallet", function (e) { if (typeof e.detail === "function") e.detail({ register: add }); });
  try { window.dispatchEvent(new CustomEvent("wallet-standard:app-ready", { detail: { register: add } })); } catch (e) { /* no wallets */ }
  function wallets() {
    var found = std.map(function (w) { return { name: w.name, go: function () { return w.features["standard:connect"].connect().then(function (r) { return (r.accounts || w.accounts)[0].address; }); }, stop: function () { var f = w.features["standard:disconnect"]; return f && f.disconnect(); } }; });
    [["Phantom", window.phantom && window.phantom.solana], ["Solflare", window.solflare], ["Backpack", window.backpack && window.backpack.solana]].forEach(function (x) {
      if (x[1] && x[1].connect && !found.some(function (f) { return f.name === x[0]; })) found.push({ name: x[0], go: function () { return x[1].connect().then(function (r) { return String((r && r.publicKey) || x[1].publicKey); }); }, stop: function () { return x[1].disconnect && x[1].disconnect(); } });
    });
    return found;
  }
  function short(a) { return a.slice(0, 4) + "…" + a.slice(-4); }
  function draw(note) {
    var box = $("wallet-body"); box.textContent = "";
    if (note) box.appendChild(el("p", "fine", note));
    if (wallet) {
      box.appendChild(el("p", "addr", wallet.address));
      ["mainnet", "devnet"].forEach(function (n) {
        var row = el("div", "row"); row.appendChild(el("span", "", n[0].toUpperCase() + n.slice(1)));
        row.appendChild(el("b", "", wallet.locked ? "–" : !wallet.balance ? "Reading…" : wallet.balance[n] == null ? "Not available" : wallet.balance[n] + " SOL")); box.appendChild(row);
      });
      if (wallet.locked) { var go = el("a", "btn primary", "Sign in with GitHub to see your balance"); go.href = "/oauth/login"; box.appendChild(go); }
      var off = el("button", "btn", "Disconnect"); off.type = "button";
      off.onclick = function () { Promise.resolve(wallet.stop()).catch(function () {}); wallet = null; button.textContent = "Connect wallet"; draw(); };
      box.appendChild(off); return;
    }
    var found = wallets(), list = el("ul"); box.appendChild(list);
    found.forEach(function (w) {
      var li = el("li"), b = el("button", "btn", w.name); b.type = "button"; b.appendChild(el("span", "label", "Connect")); li.appendChild(b); list.appendChild(li);
      b.onclick = function () {
        w.go().then(function (address) {
          if (!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(address)) throw Error();
          wallet = { address: address, stop: w.stop }; button.textContent = short(address); draw();
          return api("/api/site/balance?address=" + address).then(function (d) { if (wallet && wallet.address === address) { wallet.balance = d; draw(); } }, function (e) { if (wallet && wallet.address === address) { wallet.balance = {}; wallet.locked = e.status === 401; draw(); } });
        }).catch(function () { draw("The wallet did not connect."); });
      };
    });
    if (!found.length) {
      box.appendChild(el("p", "fine", "No Solana wallet found in this browser. On a phone, open crust.trade inside your wallet app. You don't need one to write or prove a program."));
    }
  }
  [button, $("wallet-menu")].forEach(function (b) { if (b) b.addEventListener("click", function () { draw(); sheet.showModal(); }); });
  if (sheet) sheet.addEventListener("click", function (e) { if (e.target === sheet || e.target.closest("[data-close]")) sheet.close(); });

  /* ---- newest bounties, and the Live Research Fellowship strip.
     One request to /api/site/bounties (the site's own normalized copy of bounty.crust.trade, with the
     last-deploy ledger as its fallback). The summary is a pure function so it can be tested in Node. */
  function rewardSol(label) {
    var m = /^\s*(\d+(?:\.\d+)?)\s*SOL\b/.exec(String(label == null ? "" : label));
    return m ? Number(m[1]) : null;
  }
  function safeIssue(url) {
    return typeof url === "string" && /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/(issues|pull)\/\d+$/.test(url) ? url : "";
  }
  /* Returns { state, counts, funded, sol, open, milestone, asOf, problems }.
     state: fresh | stale | snapshot | invalid. Numbers are never invented: invalid means show "Unavailable". */
  function summarizeBoard(d, now) {
    var out = { state: "invalid", counts: null, funded: null, sol: null, open: [], milestone: null, asOf: "", problems: [] };
    if (!d || typeof d !== "object" || Array.isArray(d)) { out.problems.push("not an object"); return out; }
    if (!Array.isArray(d.slots)) { out.problems.push("missing slots"); return out; }
    var counts = { open: 0, active: 0, accepted: 0, paid: 0 }, sol = 0, solKnown = true, seen = {};
    for (var i = 0; i < d.slots.length; i++) {
      var s = d.slots[i];
      if (!s || typeof s !== "object" || ["open", "active", "accepted", "paid"].indexOf(s.status) < 0) { out.problems.push("missing or unknown status"); return out; }
      if (typeof s.slot_id === "string") { if (seen[s.slot_id]) { out.problems.push("duplicate slot"); return out; } seen[s.slot_id] = true; }
      counts[s.status]++;
      var r = rewardSol(s.reward_label);
      if (r == null || !isFinite(r)) solKnown = false; else sol += r;
      if (s.status === "open") out.open.push({ slot_id: String(s.slot_id || ""), title: String(s.title || ""), reward_label: String(s.reward_label || ""), deadline: s.deadline ? String(s.deadline) : "", issue_url: safeIssue(s.issue_url) });
    }
    var funded = d.slots.length;
    var sum = counts.open + counts.active + counts.accepted + counts.paid;
    if (sum !== funded) { out.problems.push("counts do not sum"); return out; }
    if (d.counts && typeof d.counts === "object") {
      for (var k = 0; k < 4; k++) {
        var key = ["open", "active", "accepted", "paid"][k], v = d.counts[key];
        if (v == null) { out.problems.push("missing count " + key); return out; }
        if (typeof v !== "number" || v !== counts[key]) { out.problems.push("count mismatch " + key); return out; }
      }
    } else if (d.counts != null) { out.problems.push("bad counts"); return out; }
    out.counts = counts; out.funded = funded; out.sol = solKnown ? Math.round(sol * 100) / 100 : null;
    out.milestone = { accepted: counts.accepted, target: 100, reached: counts.accepted >= 100 };
    out.asOf = typeof d.as_of === "string" ? d.as_of : "";
    var t = out.asOf ? Date.parse(out.asOf) : NaN;
    if (d.live === false) out.state = "snapshot";
    else if (d.live !== true) { out.state = "snapshot"; out.problems.push("missing live flag"); }
    else if (!isFinite(t)) { out.state = "stale"; out.problems.push("missing refresh time"); }
    else if (now - t > 24 * 60 * 60 * 1000 || t - now > 10 * 60 * 1000) out.state = "stale";
    else out.state = "fresh";
    return out;
  }
  function fmtTime(iso) {
    var t = Date.parse(iso); if (!isFinite(t)) return "";
    try { return new Date(t).toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC"); } catch (e) { return ""; }
  }
  function renderBoard(d, failed) {
    var slots = $("slots"), line = $("slots-count");
    if (!slots) return;
    var sum = failed ? { state: "invalid", problems: ["request failed"] } : summarizeBoard(d, Date.now());
    var badge = $("fellow-fresh"), badgeText = $("fellow-fresh-text"), observed = $("fellow-observed");
    function metric(id, value) { var n = $(id); if (n) n.textContent = value == null ? "\u2014" : String(value); }
    slots.textContent = "";
    if (sum.state === "invalid") {
      if (line) line.textContent = "The list did not load or did not add up. The board has every slot.";
      ["m-funded", "m-accepted", "m-active", "m-open", "m-paid", "m-sol"].forEach(function (id) { metric(id, null); });
      if ($("fellow-milestone")) $("fellow-milestone").textContent = "Unavailable";
      if ($("fellow-bar")) $("fellow-bar").style.width = "0%";
      if (badge) { badge.setAttribute("data-state", "unavailable"); if (badgeText) badgeText.textContent = "Unavailable"; }
      if (observed) observed.textContent = "Unavailable. See the live board at bounty.crust.trade.";
      slots.appendChild(el("li", "", "Open slots are unavailable here right now. The live board lists every slot."));
      return sum;
    }
    var c = sum.counts;
    if (line) line.textContent = c.open + " open, " + c.active + " in progress, " + c.accepted + " accepted and waiting for payment, " + c.paid + " paid." + (sum.state === "fresh" ? "" : " From the last verified snapshot, so the live board may differ.");
    metric("m-funded", sum.funded); metric("m-accepted", c.accepted); metric("m-active", c.active); metric("m-open", c.open); metric("m-paid", c.paid);
    metric("m-sol", sum.sol == null ? null : sum.sol.toFixed(2) + " SOL");
    var ms = $("fellow-milestone");
    if (ms) ms.textContent = sum.milestone.accepted + " / " + sum.milestone.target + " accepted" + (sum.milestone.reached ? " \u00b7 threshold reached; claims still follow the claim service and original terms" : "");
    var bar = $("fellow-bar");
    if (bar) bar.style.width = Math.max(0, Math.min(100, 100 * sum.milestone.accepted / sum.milestone.target)).toFixed(1) + "%";
    var when = fmtTime(sum.asOf);
    if (badge) {
      badge.setAttribute("data-state", sum.state);
      if (badgeText) badgeText.textContent = sum.state === "fresh" ? "Fresh" : sum.state === "stale" ? "Stale" : "Last verified snapshot";
    }
    if (observed) observed.textContent = (sum.state === "fresh" ? "Observed refresh: " : "Last verified snapshot: ") + (when || "time not reported") + " \u00b7 source: bounty.crust.trade via /api/site/bounties";
    sum.open.forEach(function (s) {
      var li = el("li"), left = el("div"); left.appendChild(el("strong", "", s.title)); left.appendChild(el("small", "", s.slot_id + " \u00b7 " + s.reward_label + (s.deadline ? " \u00b7 due " + s.deadline : "") + " \u00b7 open"));
      li.appendChild(left);
      if (s.issue_url) { var a = el("a", "btn small", "Read and ask for it"); a.href = s.issue_url; li.appendChild(a); }
      slots.appendChild(li);
    });
    if (!sum.open.length) slots.appendChild(el("li", "", "Every slot is taken right now. New ones appear here first."));
    return sum;
  }
  if ($("slots")) api("/api/site/bounties").then(function (d) { renderBoard(d, false); }, function () { renderBoard(null, true); });

  window.Crust = { el: el, api: api, stream: stream, render: render, me: me };

  /* ---- Clawd, the free helper */
  var opener = $("clawd-open"); if (!opener) return;
  var turns = [], busy = false, panel = null, log, input, send;
  var STARTS = ["I'm new. Where do I start?", "What does a proof cover?", "Show me a tiny program with one rule", "How do bounties work?"];
  function say(cls, text) { var d = el("div", "say " + cls, text); log.appendChild(d); log.scrollTop = log.scrollHeight; return d; }
  function ask(text) {
    text = text.trim(); if (!text || busy) return;
    busy = true; send.disabled = true; input.value = "";
    var old = log.querySelector(".starts"); if (old) old.remove();
    say("me", text); turns.push({ role: "user", text: text });
    var box = say("", ""), all = "", failed = ""; box.appendChild(el("span", "dots", "Reading the repo"));
    stream("/api/site/ask", { messages: turns.slice(-8) }, function (e) {
      if (e.text) { all += e.text; render(box, all); log.scrollTop = log.scrollHeight; }
      if (e.error) failed = e.error;
    }).catch(function (e) { failed = e.message; }).then(function () {
      if (all) turns.push({ role: "assistant", text: all }); else { box.remove(); turns.pop(); }
      if (failed || !all) say("bad", failed || "No answer came back. Ask again.");
      busy = false; send.disabled = false; input.focus();
    });
  }
  function build() {
    panel = el("section", "clawd"); panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Crust Clawd, the free helper");
    var head = el("header"), who = el("div"), close = el("button", "btn small", "Close"); close.type = "button";
    who.appendChild(el("strong", "", "Crust Clawd")); who.appendChild(el("p", "", "Free AI helper. It can be wrong, so check the docs."));
    var claw = el("i", "", "🦞"); claw.setAttribute("aria-hidden", "true"); head.appendChild(claw); head.appendChild(who); head.appendChild(close);
    log = el("div", "log"); log.setAttribute("aria-live", "polite");
    var form = el("form", "ask"), row = el("div"); input = el("textarea"); input.maxLength = 1500; input.rows = 1; input.setAttribute("aria-label", "Your question"); input.placeholder = "Ask about Crust";
    send = el("button", "btn primary", "Send"); row.appendChild(input); row.appendChild(send); form.appendChild(row);
    form.appendChild(el("p", "fine", "Questions go to OpenRouter and a free model's provider, which may keep them. Never share keys or seed phrases."));
    panel.appendChild(head); panel.appendChild(log); panel.appendChild(form); document.body.appendChild(panel);
    say("", "Hi, I'm Clawd. I can help you install Crust, write your first rule, or find a bounty.");
    var starts = el("div", "starts"); STARTS.forEach(function (s) { var b = el("button", "btn small", s); b.type = "button"; b.onclick = function () { ask(s); }; starts.appendChild(b); }); log.appendChild(starts);
    form.addEventListener("submit", function (e) { e.preventDefault(); ask(input.value); });
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); } });
    close.onclick = hide; panel.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
  }
  function hide() { panel.hidden = true; panel.style.display = "none"; opener.hidden = false; opener.focus(); }
  opener.addEventListener("click", function () { if (!panel) build(); panel.hidden = false; panel.style.display = ""; opener.hidden = true; input.focus(); });
  me.then(function (d) { if (d.features && d.features.free_agent) opener.hidden = false; });
  root.CrustFellowship = { summarizeBoard: summarizeBoard, renderBoard: renderBoard };
})(typeof globalThis !== "undefined" ? globalThis : this);
