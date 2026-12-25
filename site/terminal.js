/* The Crust terminal. Needs a GitHub session; the server checks that on every request. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); }, C = window.Crust, el = C.el;
  var log = $("log"), cmd = $("cmd"), code = $("code"), name = $("name");
  var turns = [], past = [], at = 0, busy = false, machine = { on: false }, clock = 0;
  var HELP = "examples            list the programs you can open\nopen NAME           open one in the editor\ncheck               type-check the editor\nprogram             compile it and prove every rule\nbounties            open bounty slots\ncomputer            start your Linux desktop (15 minutes)\n! COMMAND           run a command on that computer\npush                copy the editor's file to that computer\nstop                turn the computer off\nwhoami, clear, logout\n\nAnything else goes to Clawd. Clawd can see the file in the editor.";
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
  function open(id) { return C.api("/api/site/run", { op: "example", name: id }).then(function (d) { code.value = d.output; name.value = id + ".crust"; save(); out("Opened " + id + ".crust in the editor.", "dim"); }); }
  function prove(op) {
    var wait = out(op === "check" ? "Checking" : "Compiling and proving", "dim dots");
    return C.api("/api/site/run", { op: op, source: code.value }).then(function (d) { wait.remove(); op === "check" ? out(d.output, /^OK/.test(d.output) ? "good" : "err") : proof(d.output); }, function (e) { wait.remove(); throw e; });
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
    function code_button(node, src) {
      if (!/^\s*(\/\/[^\n]*\n\s*)*program\s+\w+;/.test(src)) return;
      var b = el("button", "btn small", "Put this in the editor"); b.type = "button";
      b.onclick = function () { code.value = src; name.value = /program\s+(\w+)/.exec(src)[1].toLowerCase() + ".crust"; save(); out("Replaced the editor's text. Type program to prove it.", "dim"); }; node.appendChild(b);
    }
    return C.stream("/api/site/clawd", { messages: turns.slice(-8), source: code.value.trim() ? code.value : "" }, function (e) {
      wait.remove();
      if (e.text) { if (!box) { box = el("div", "say clawd-say"); log.appendChild(box); all = ""; } all += e.text; said += e.text; C.render(box, all, code_button); }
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
    if (one && k === "check") return work(prove("check"));
    if (one && (k === "program" || k === "prove")) return work(prove("program"));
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
  code.addEventListener("input", save); name.addEventListener("input", save);
  $("b-check").onclick = function () { run("check"); }; $("b-prove").onclick = function () { run("program"); }; $("stop").onclick = function () { run("stop"); };
  $("signout").onclick = function () { (machine.on ? computer("stop").catch(function () {}) : Promise.resolve()).then(function () { return C.api("/api/site/logout", {}); }).then(function () { try { sessionStorage.removeItem("crust-terminal"); } catch (e) { /* none */ } location.href = "/"; }).catch(fail); };

  C.me.then(function (d) {
    var how = new URLSearchParams(location.search).get("sign-in");
    if (!d.login) {
      $("gate-cta").hidden = false; $("gate-go").hidden = !d.sign_in_ready;
      $("gate-text").textContent = !d.sign_in_ready ? "GitHub sign-in is not switched on yet. Studio works without it." : how === "failed" ? "That sign-in did not finish. Try once more." : "Write a program, prove its rules, and get help from Clawd. Sign in with GitHub to start.";
      return;
    }
    $("gate").hidden = true; $("gate").style.display = "none"; $("desk").hidden = false; $("who").textContent = d.login; $("signout").hidden = false;
    out("Crust terminal. Signed in as " + d.login + ".\nDeveloper preview: unaudited, and nothing here can sign or deploy.", "dim");
    out("Type program to prove the file on the left, help for commands, or just ask Clawd." + (d.features.terminal_agent ? "\nQuestions and the file in the editor go to xAI, or to OpenAI if xAI is down. Don't paste keys or private work." : "\nClawd is not switched on here yet, but every command works."), "");
    var kept = null; try { kept = JSON.parse(sessionStorage.getItem("crust-terminal")); } catch (e) { kept = null; }
    if (kept && kept[1]) { name.value = kept[0]; code.value = kept[1]; } else work(open("agent_budget"));
    if (d.features.computer) computer("status").then(show).catch(function () {});
    cmd.focus({ preventScroll: true });
  });
})();
