/* The Crust terminal. Needs a GitHub session; the server checks that on every request. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); }, C = window.Crust, el = C.el;
  var log = $("log"), cmd = $("cmd"), code = $("code"), name = $("name");
  var turns = [], past = [], at = 0, busy = false, lines = 0, machine = { on: false }, clock = 0, capability = null;
  var HELP = "examples            list the programs you can open\nopen NAME           open one in the editor\ncheck               type-check the editor\nprogram             compile it and prove every rule\nbounties            open bounty slots\nxsearch QUESTION    search public posts on X. Add from:handle to read one account\ncomputer            start your Linux desktop (15 minutes)\n! COMMAND           run a command on that computer\npush                copy the editor's file to that computer\nstop                turn the computer off\nstatus              provider availability and configured daily limits\nwhoami, clear, logout\n\nAnything else goes to Clawd. Editor sharing is off unless you explicitly choose it for that question.";
  var EXAMPLES = ["agent_budget", "escrow", "token_escrow", "key_vault", "piggy_bank", "launch_curve", "pay_once", "swap_pool"];

  function down() { log.scrollTop = log.scrollHeight; }
  function out(text, cls) { var n = el("pre", cls || "", text); log.appendChild(n); down(); return n; }
  function proof(text) {
    var box = el("pre"); text.split("\n").forEach(function (l) {
      var bad = /^BROKEN|NOT PROVED/.test(l), good = /^proved|: PROVED/.test(l);
      box.appendChild(el("span", bad ? "err" : good ? "good" : "", l + "\n"));
    }); log.appendChild(box); down();
  }
  function fail(e) {
    if (e.status === 401) { out("Your sign-in ended. Your code is still in the editor: copy it, then reload to sign in again.", "err"); return; }
    out(e.message || "That did not work.", "err");
  }
  function work(p) { busy = true; $("run").disabled = true; return p.catch(fail).then(function () { busy = false; $("run").disabled = false; cmd.focus({ preventScroll: true }); }); }
  function save() { try { sessionStorage.setItem("crust-terminal", JSON.stringify([name.value, code.value])); } catch (e) { /* private mode */ } }
  function verdict(text, cls) { $("verdict").textContent = text; $("verdict").className = "chip " + (cls || ""); }
  function where() {
    var before = code.value.slice(0, code.selectionStart).split("\n");
    $("pos").textContent = "Line " + before.length + ", column " + (before[before.length - 1].length + 1);
  }
  /* Call after the editor's text changes. A verdict only ever describes the text that was sent. */
  function changed() {
    var n = code.value.split("\n").length, all = [];
    if (n !== lines) { lines = n; for (var i = 1; i <= n; i++) all.push(i); $("gutter").textContent = all.join("\n"); }
    $("gutter").scrollTop = code.scrollTop;
    $("size").textContent = code.value.length.toLocaleString("en") + " of 16,384 characters";
    verdict("Not proved"); where(); save();
  }
  function open(id) { return C.api("/api/site/run", { op: "example", name: id }).then(function (d) { code.value = d.output; name.value = id + ".crust"; changed(); out("Opened " + id + ".crust in the editor.", "dim"); }); }
  function prove(op) {
    var wait = out(op === "check" ? "Checking" : "Compiling and proving", "dim dots");
    var sent = code.value;
    return C.api("/api/site/run", { op: op, source: sent }).then(function (d) {
      wait.remove(); var ok = op === "check" ? /^OK/.test(d.output) : /: PROVED\./.test(d.output);
      if (op === "check") out(d.output, ok ? "" : "err"); else proof(d.output);
      if (code.value !== sent) return;
      if (op === "check") verdict(ok ? "Types fit, not proved" : "Check failed", ok ? "" : "bad"); else verdict(ok ? "Proved" : "Not proved", ok ? "ok" : "bad");
    }, function (e) { wait.remove(); if (code.value === sent && e.status === 422) verdict("Check failed", "bad"); throw e; });
  }

  /* ---- computer */
  function show(m) {
    machine = m; $("screen").hidden = !m.on; $("desk").classList.toggle("on", m.on); clearInterval(clock);
    if (!m.on) { $("vnc").removeAttribute("src"); return; }
    if (!/^https:\/\/[a-z0-9.-]+\.e2b\.(app|dev)\//.test(m.stream_url)) throw Error("The computer sent an address this page does not trust.");
    if ($("vnc").src !== m.stream_url) $("vnc").src = m.stream_url;
    var end = Date.now() + m.seconds_left * 1000;
    clock = setInterval(function () { var s = Math.max(0, Math.round((end - Date.now()) / 1000)); $("left").textContent = Math.floor(s / 60) + ":" + ("0" + s % 60).slice(-2) + " left"; if (!s) { show({ on: false }); out("Your computer's 15 minutes are up. Everything on it is gone.", "dim"); } }, 1000);
  }
  function computer(action, extra) { return C.api("/api/site/computer", Object.assign({ action: action }, extra || {})); }

  /* ---- Clawd */
  function clawd(text) {
    turns.push({ role: "user", text: text });
    var box = null, all = "", said = "", failed = "", wait = out("Clawd is thinking", "dim dots"), step = null;
    var sharedSource = $("share-editor").checked ? code.value : "";
    $("share-editor").checked = false;
    function code_button(node, src) {
      if (!/^\s*(\/\/[^\n]*\n\s*)*program\s+\w+;/.test(src)) return;
      var b = el("button", "btn small", "Put this in the editor"); b.type = "button";
      b.onclick = function () { code.value = src; name.value = /program\s+(\w+)/.exec(src)[1].toLowerCase() + ".crust"; changed(); out("Replaced the editor's text. Type program to prove it.", "dim"); }; node.appendChild(b);
    }
    return C.stream("/api/site/clawd", { messages: turns.slice(-8), source: sharedSource.trim() ? sharedSource : "" }, function (e) {
      wait.remove();
      if (e.text) { if (!box) { box = el("div", "say clawd-say"); box.dataset.from = "Clawd"; log.appendChild(box); all = ""; } all += e.text; said += e.text; C.render(box, all, code_button); }
      if (e.tool) {
        box = null; if (said) said += "\n\n";
        if (e.running) { step = el("details", "step"); step.appendChild(el("summary", "", e.tool + (e.input ? ": " + e.input : ""))); log.appendChild(step); }
        else { if (!step) { step = el("details", "step"); step.appendChild(el("summary", "", e.tool)); log.appendChild(step); } if (e.input) step.appendChild(el("pre", "", e.input)); step.appendChild(el("pre", "", e.output || "Done.")); if (/^BROKEN|NOT PROVED/m.test(e.output)) step.open = true; step = null; }
      }
      if (e.error) failed = e.error;
      down();
    }).catch(function (e) { if (e.status === 401) { turns.pop(); throw e; } failed = e.message; }).then(function () {
      wait.remove(); if (said.trim()) turns.push({ role: "assistant", text: said.trim().slice(0, 7000) }); else turns.pop();
      if (failed) out(failed, "err");
    }, function (e) { wait.remove(); throw e; });
  }

  function xsearch(text) {
    var from = [], query = text.replace(/(^|\s)from:@?(\w{1,15})\b/gi, function (all, gap, handle) { from.push(handle); return " "; }).trim();
    if (!query) return Promise.reject(Error("Say what to look for, such as: xsearch what is new from:crustlanguage"));
    var wait = out("Searching X", "dim dots");
    return C.api("/api/site/run", { op: "x", query: query, handles: from.join(",") }).then(function (d) {
      wait.remove(); var box = el("div", "say clawd-say"); box.dataset.from = "X Search"; log.appendChild(box); C.render(box, d.output); down();
    }, function (e) { wait.remove(); throw e; });
  }

  /* ---- commands */
  function run(text) {
    text = text.trim(); if (!text || busy) return;
    past.push(text); at = past.length; cmd.value = ""; cmd.style.height = "";
    log.appendChild(el("div", "you", text)); down();
    var w = text.split(/\s+/), k = w[0].toLowerCase(), one = w.length === 1;
    if (k === "crust" && /^(check|program|examples|help)$/.test(w[1] || "")) { k = w[1]; one = true; }
    if (text[0] === "!") return work(computer("exec", { command: text.slice(1).trim() }).then(function (d) { out(d.output || "(no output)"); }));
    if (one && (k === "help" || k === "?")) return out(HELP);
    if (one && k === "clear") { log.textContent = ""; turns = []; return; }
    if (one && (k === "examples" || k === "ls")) return out(EXAMPLES.join("\n"));
    if (k === "open" && w.length === 2) return work(open(w[1].replace(/\.crust$/, "")));
    if (k === "xsearch") return work(xsearch(w.slice(1).join(" ")));
    if (one && k === "check") return work(prove("check"));
    if (one && (k === "program" || k === "prove")) return work(prove("program"));
    if (one && k === "status") return out(capability || "Provider availability is unknown.", "dim");
    if (one && k === "whoami") return out($("who").textContent);
    if (one && k === "logout") return $("signout").click();
    if (one && k === "bounties") return work(C.api("/api/site/bounties").then(function (d) { out(d.slots.filter(function (s) { return s.status === "open"; }).map(function (s) { return s.slot_id + "  " + s.title + "\n  " + s.reward_label + "  " + s.issue_url; }).join("\n") || "No slots are open right now."); out("Ask on the issue and wait to be activated before you start.", "dim"); }));
    if (one && k === "computer") { var wait = out("Starting your Linux desktop. This can take a minute", "dim dots"); return work(computer("start").then(function (m) { wait.remove(); show(m); out("Your computer is on, below. Try: ! crust --version\nIt is wiped after 15 minutes. Never type a seed phrase or sign in to anything important on it.", "good"); }, function (e) { wait.remove(); throw e; })); }
    if (one && k === "push") return work(computer("push", { name: name.value.trim(), source: code.value }).then(function (d) { out(d.output, "good"); }));
    if (one && k === "stop") return work(computer("stop").then(function (m) { show(m); out("Your computer is off.", "dim"); }));
    return work(clawd(text));
  }
  $("line").addEventListener("submit", function (e) { e.preventDefault(); run(cmd.value); });
  cmd.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); run(cmd.value); }
    else if (e.key === "ArrowUp" && !/\n/.test(cmd.value) && at > 0) { e.preventDefault(); cmd.value = past[--at]; }
    else if (e.key === "ArrowDown" && !/\n/.test(cmd.value) && at < past.length) { e.preventDefault(); cmd.value = past[++at] || ""; }
  });
  cmd.addEventListener("input", function () { cmd.style.height = ""; cmd.style.height = Math.min(140, cmd.scrollHeight) + "px"; });
  code.addEventListener("input", changed); code.addEventListener("scroll", function () { $("gutter").scrollTop = code.scrollTop; });
  ["keyup", "click", "focus"].forEach(function (k) { code.addEventListener(k, where); });
  [].forEach.call(document.querySelectorAll("[data-run],[data-fill]"), function (b) {
    b.onclick = function () { if (b.dataset.run) return run(b.dataset.run); cmd.value = b.dataset.fill; cmd.focus(); };
  });
  name.addEventListener("input", save);
  $("b-check").onclick = function () { run("check"); }; $("b-prove").onclick = function () { run("program"); }; $("stop").onclick = function () { run("stop"); };
  $("signout").onclick = function () { (machine.on ? computer("stop").catch(function () {}) : Promise.resolve()).then(function () { return C.api("/api/site/logout", {}); }).then(function () { try { sessionStorage.removeItem("crust-terminal"); } catch (e) { /* none */ } location.href = "/"; }).catch(fail); };

  C.me.then(function (d) {
    var f = d.features || {}, most = d.limits || {};
    var serviceLabels = [
      ["E2B desktop", "computer", "computers_a_day"],
      ["AI help (configured model)", "terminal_agent", "questions_a_day"],
      ["X search", "x_search", "x_searches_a_day"],
      ["Browser Use", "browser", "web_visits_a_day"]
    ];
    capability = serviceLabels.map(function (pair) {
      var enabled = f[pair[1]] === true, limit = most[pair[2]];
      return pair[0] + ": " + (enabled ? "configured" : "unavailable") + (enabled && Number.isFinite(limit) ? " · up to " + limit + " per day" : "");
    }).join("\n");
    $("service-status").textContent = capability;
    [].forEach.call(document.querySelectorAll("#unlock [data-feature]"), function (row) {
      row.querySelector(".much").textContent = !f[row.dataset.feature] ? "Off right now" : most[row.dataset.limit] ? most[row.dataset.limit] + " a day" : "";
    });
    if (most.computer_minutes) $("minutes").textContent = "A disposable Linux desktop, " + most.computer_minutes + " minutes each";
    [].forEach.call(document.querySelectorAll("[data-needs]"), function (b) { b.hidden = !f[b.dataset.needs]; });
    var how = new URLSearchParams(location.search).get("sign-in");
    if (!d.login) {
      $("gate-cta").hidden = false; $("gate-go").hidden = !d.sign_in_ready;
      $("gate-text").textContent = !d.sign_in_ready ? "GitHub sign-in is not switched on yet. Studio works without it." : how === "failed" ? "That sign-in did not finish. Try once more." : "An editor, a prover and an AI assistant for Solana programs. Sign in with GitHub to start.";
      return;
    }
    $("gate").hidden = true; $("gate").style.display = "none"; $("desk").hidden = false; $("who").textContent = d.login; $("who").hidden = false; $("signout").hidden = false;
    out("Signed in as " + d.login + ".", "dim");
    out("Type program to prove the file on the left, help for commands, or just ask Clawd." + (d.features.terminal_agent ? "\nQuestions go to the configured AI provider; X search uses xAI. Editor source is excluded unless you choose to share it for that request. Don't paste keys or private work." : "\nClawd is not configured here right now. Other features depend on server availability."), "");
    var kept = null; try { kept = JSON.parse(sessionStorage.getItem("crust-terminal")); } catch (e) { kept = null; }
    if (kept && kept[1]) { name.value = kept[0]; code.value = kept[1]; changed(); } else work(open("agent_budget"));
    if (d.features.computer) computer("status").then(show).catch(function () {});
    cmd.focus({ preventScroll: true });
  });
})();
