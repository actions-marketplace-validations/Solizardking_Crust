/* Live build panel for crust.trade. It calls the site's own public MCP endpoint. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ICON = {
    ok: "M2.5 6.5 5 9l4.5-6", bad: "M3 3l6 6M9 3l-6 6", warn: "M6 2.5v4M6 9v.2", wait: "M6 3v3l2 1.5"
  };

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function chip(kind, text) {
    var node = el("span", "chip " + kind);
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    svg.setAttribute("viewBox", "0 0 12 12"); svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", ICON[kind]); path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "1.8");
    path.setAttribute("stroke-linecap", "round"); path.setAttribute("stroke-linejoin", "round");
    svg.appendChild(path); node.appendChild(svg); node.appendChild(document.createTextNode(text));
    return node;
  }
  function count(n, unit) { return n.toLocaleString("en-US") + " " + unit + (n === 1 ? "" : "s"); }

  /* copy buttons */
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var target = $(button.dataset.copy);
      function done(text) { button.textContent = text; setTimeout(function () { button.textContent = "Copy"; }, 1600); }
      function select() { getSelection().selectAllChildren(target); done("Selected"); }
      if (!navigator.clipboard) return select();
      navigator.clipboard.writeText(target.textContent).then(function () { done("Copied"); }, select);
    });
  });

  /* MCP */
  var id = 0;
  function tool(name, args) {
    return fetch("/mcp", {
      method: "POST", headers: { "Content-Type": "application/json", "Accept": "application/json, text/event-stream" },
      body: JSON.stringify({ jsonrpc: "2.0", id: ++id, method: "tools/call", params: { name: name, arguments: args } })
    }).then(function (res) {
      if (res.status === 401) throw new Error("Connect a Clerk OAuth-capable MCP client, or open Studio.");
      if (res.status === 429) throw new Error("Too many builds in a minute. Wait a moment, then try again.");
      if (!res.ok) throw new Error("The live compiler did not answer. Try again, or use Studio.");
      return res.json();
    }, function () {
      throw new Error("The live compiler could not be reached. Check your connection.");
    }).then(function (msg) {
      if (msg.error) throw new Error(msg.error.message);
      if (msg.result.isError) throw new Error(msg.result.content[0].text);
      return msg.result.structuredContent;
    });
  }

  /* byte map: one cell per byte */
  var canvas = $("bytes"), map = { data: null, base: null, state: "built" }, frame = 0;
  function draw(progress) {
    var data = map.data;
    if (!data) return;
    var dpr = Math.min(devicePixelRatio || 1, 2), w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w) return;
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    var g = canvas.getContext("2d"); g.scale(dpr, dpr);
    var cols = Math.ceil(Math.sqrt(data.length * w / h)), rows = Math.ceil(data.length / cols);
    while (rows * (w / cols) > h) { cols++; rows = Math.ceil(data.length / cols); }
    var size = w / cols, gap = size > 6 ? 1.5 : size > 3.5 ? 1 : 0.5;
    for (var i = 0; i < data.length; i++) {
      var col = i % cols, v = data[i], diff = map.state === "edited" && map.base && map.base[i] !== v;
      var lit = 0.3 + 0.7 * v / 255;
      if (diff) g.fillStyle = "#f87171";
      else if (!v) g.fillStyle = "#1f1f23";
      else if (map.state === "match" && col / cols <= progress) g.fillStyle = "rgba(20,241,149," + lit + ")";
      else g.fillStyle = "rgba(153,69,255," + lit + ")";
      g.fillRect(col * size, Math.floor(i / cols) * size, size - gap, size - gap);
    }
  }
  function show(state) {
    cancelAnimationFrame(frame);
    map.state = state;
    if (state !== "match" || still) return draw(1);
    var start = performance.now();
    (function tick(now) {
      var p = Math.min(1, Math.max(0, (now - start) / 650));
      draw(p);
      if (p < 1) frame = requestAnimationFrame(tick);
    })(start);
  }
  addEventListener("resize", function () { cancelAnimationFrame(frame); draw(1); });
  function bytes(b64) {
    var raw = atob(b64), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  /* live build panel */
  var HINT = {
    "hello": "Change the text and build again.",
    "checked-debit": "Swap two parameters and build again.",
    "counter": "This target accepts only this program.",
    "token": "This target accepts only this program.",
    "finance": "This target accepts only these functions.",
    "draft-amm": "The compiler lowers these named functions."
  };
  var programs = {}, bases = {}, current = "hello", run = 0;
  var src = $("src"), build = $("build"), verdict = $("verdict"), meta = $("meta");
  var tabs = Array.prototype.slice.call(document.querySelectorAll(".tabs button"));

  function say(kind, title, text) {
    verdict.textContent = "";
    if (title) verdict.appendChild(chip(kind, title));
    verdict.appendChild(el("p", "", text));
  }
  function describe(out) { meta.textContent = count(out.size_bytes, "byte") + " · " + out.sha256.slice(0, 8) + "…" + out.sha256.slice(-4); }

  function compile(name, source) {
    return tool("crust_compile", { source: source, target: programs[name].target });
  }
  function base(name) {
    if (bases[name]) return Promise.resolve(bases[name]);
    return compile(name, programs[name].source).then(function (out) {
      return (bases[name] = { out: out, data: bytes(out.elf_base64) });
    });
  }

  function go() {
    var mine = ++run, name = current, source = src.value, p = programs[name];
    if (!p) return say("warn", "Not ready", "The example programs did not load. Reload the page.");
    if (!source.trim()) return say("bad", "Nothing to build", "Type some Crust source first.");
    var fresh = function () { return mine === run; };
    build.disabled = true;
    say("wait", "Building", "Compiling your source.");
    Promise.all([base(name), source === p.source ? base(name).then(function (b) { return b.out; }) : compile(name, source)])
      .then(function (r) {
        if (!fresh()) return;
        var ref = r[0], out = r[1];
        if (!out.ok) {
          map.data = ref.data; show("built"); describe(ref.out);
          return say("bad", "Refused", out.error.replace(/^source\.crust:?/, "Line ").replace(/^Line (\d+):(\d+): error: /, "Line $1, column $2: ").replace(/^Line\s+error: /, ""));
        }
        map.data = bytes(out.elf_base64); map.base = ref.data; describe(out);
        if (out.sha256 !== ref.out.sha256) {
          show("edited");
          var n = Math.abs(map.data.length - ref.data.length);
          for (var i = 0; i < Math.min(map.data.length, ref.data.length); i++) if (map.data[i] !== ref.data[i]) n++;
          return say("warn", "Your own version", "It built. " + count(n, "byte") + (n === 1 ? " differs" : " differ") + " from our " + name + " program, shown in red.");
        }
        show("built");
        say("wait", "Reading devnet", "Built. Now reading the deployed copy.");
        return tool("crust_devnet_compare", { program: name }).then(function (live) {
          if (!fresh()) return;
          if (live.status === "match") {
            show("match");
            say("ok", "Match", "Devnet runs exactly these " + live.build_bytes.toLocaleString("en-US") + " bytes. Read at slot " + live.read_at_slot.toLocaleString("en-US") + ".");
          } else if (live.status === "different") {
            say("bad", "Different", "The program on devnet is not this build. It may have been upgraded.");
          } else {
            say("warn", "Devnet unavailable", "Your program built, but devnet did not answer, so nothing was compared.");
          }
        });
      })
      .catch(function (err) { if (fresh()) say("warn", "Could not finish", err.message); })
      .then(function () { if (fresh()) build.disabled = false; });
  }

  function pick(name, focus) {
    current = name; run++;
    build.disabled = false;
    tabs.forEach(function (tab) {
      var on = tab.dataset.p === name;
      tab.setAttribute("aria-selected", String(on)); tab.tabIndex = on ? 0 : -1;
      if (on) { $("lab-panel").setAttribute("aria-labelledby", tab.id); if (focus) tab.focus(); }
    });
    if (!programs[name]) return;
    src.value = programs[name].source; src.scrollTop = 0;
    $("hint").textContent = HINT[name];
    go();
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { pick(tab.dataset.p); });
    tab.addEventListener("keydown", function (e) {
      var n = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
      if (n == null) return;
      e.preventDefault(); pick(tabs[(n + tabs.length) % tabs.length].dataset.p, true);
    });
  });
  build.addEventListener("click", go);
  src.addEventListener("keydown", function (e) { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); go(); } });

  /* small-screen menu */
  var menu = $("menu");
  menu.addEventListener("click", function (e) { if (e.target.closest("a,button")) menu.open = false; });
  document.addEventListener("click", function (e) { if (!menu.contains(e.target)) menu.open = false; });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && menu.open) { menu.open = false; menu.firstElementChild.focus(); } });

  /* devnet table */
  function check(row) {
    var cell = row.lastElementChild, name = row.dataset.program;
    cell.setAttribute("aria-live", "polite");
    cell.textContent = ""; cell.appendChild(chip("wait", "Checking"));
    function put(node, title) { cell.textContent = ""; if (title) node.title = title; cell.appendChild(node); }
    return tool("crust_devnet_compare", { program: name }).then(function (live) {
      if (live.status === "match") put(chip("ok", "Match"), "Read at slot " + live.read_at_slot);
      else if (live.status === "different") put(chip("bad", "Different"));
      else put(chip("warn", "Unavailable"), live.reason);
    }).catch(function (err) { put(chip("warn", "Unavailable"), err.message); });
  }
  var rows = Array.prototype.slice.call(document.querySelectorAll("#live tbody tr"));
  rows.forEach(function (row) { row.querySelector("button").addEventListener("click", function () { check(row); }); });
  $("all").addEventListener("click", function () {
    var button = this; button.disabled = true;
    rows.reduce(function (prev, row) { return prev.then(function () { return check(row); }); }, Promise.resolve())
      .then(function () { button.disabled = false; button.textContent = "Compare again"; });
  });

  fetch("/programs.json").then(function (r) { return r.json(); }).then(function (data) {
    data.programs.forEach(function (p) { programs[p.program] = p; });
    pick(current);
  }).catch(function () { say("warn", "Not ready", "The example programs did not load. Reload the page."); });

  /* competition arena lane filter: cards declare their lanes; unlike units are never compared across lanes */
  var laneButtons = Array.prototype.slice.call(document.querySelectorAll(".lanes [data-lane]"));
  laneButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      var lane = button.dataset.lane;
      laneButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
      document.querySelectorAll(".arena-card").forEach(function (card) {
        card.hidden = lane !== "all" && (" " + card.dataset.lanes + " ").indexOf(" " + lane + " ") < 0;
      });
    });
  });

  /* research explorer: the generated same-origin catalog, rendered as text only */
  var rxList = $("rx-list");
  if (rxList) {
    var rxTrack = $("rx-track"), rxStatus = $("rx-status"), rxSearch = $("rx-search"), rxText = $("rx-status-text"), rxItems = [];
    var safeUrl = function (u) { return typeof u === "string" && /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/(issues|pull)\/\d+$/.test(u) ? u : ""; };
    var STATUS_LABEL = { merged_reference: "Merged reference", submitted: "Submitted" };
    var drawRx = function () {
      var track = rxTrack.value, status = rxStatus.value, q = rxSearch.value.trim().toLowerCase();
      var shown = rxItems.filter(function (r) {
        return (!track || r.track === track) && (!status || r.record_status === status) &&
          (!q || [r.title, r.slot_id, r.contributor, r.track].join(" ").toLowerCase().indexOf(q) >= 0);
      });
      rxList.textContent = "";
      shown.slice(0, 12).forEach(function (r) {
        var li = document.createElement("li"), url = safeUrl(r.url);
        var title = document.createElement(url ? "a" : "span");
        title.textContent = String(r.title || r.slot_id || "Untitled"); if (url) title.href = url;
        li.appendChild(title);
        var meta = document.createElement("small");
        var who = document.createElement(typeof r.contributor === "string" && /^[A-Za-z0-9-]{1,39}$/.test(r.contributor) ? "a" : "span");
        who.textContent = "@" + String(r.contributor || "unknown"); if (who.tagName === "A") who.href = "https://github.com/" + r.contributor;
        meta.appendChild(document.createTextNode([r.slot_id, r.track, STATUS_LABEL[r.record_status] || r.record_status || "status not recorded"].filter(Boolean).join(" \u00b7 ") + " \u00b7 "));
        meta.appendChild(who);
        li.appendChild(meta);
        if (r.scope) { var sc = document.createElement("span"); sc.textContent = String(r.scope); li.appendChild(sc); }
        rxList.appendChild(li);
      });
      rxText.textContent = shown.length ? "Showing " + Math.min(12, shown.length) + " of " + shown.length + " matching entries (" + rxItems.length + " in the catalog)." : "No catalog entries match.";
    };
    var fill = function (select, values) {
      values.sort().forEach(function (v) { var o = document.createElement("option"); o.value = v; o.textContent = STATUS_LABEL[v] || v; select.appendChild(o); });
    };
    fetch("/research-catalog.json").then(function (r) { if (!r.ok) throw new Error(); return r.json(); }).then(function (d) {
      if (!d || !Array.isArray(d.research)) throw new Error();
      rxItems = d.research.filter(function (r) { return r && typeof r === "object"; });
      var uniq = function (key) { var s = {}; rxItems.forEach(function (r) { if (typeof r[key] === "string") s[r[key]] = true; }); return Object.keys(s); };
      fill(rxTrack, uniq("track")); fill(rxStatus, uniq("record_status"));
      [rxTrack, rxStatus].forEach(function (s) { s.addEventListener("change", drawRx); });
      rxSearch.addEventListener("input", drawRx);
      drawRx();
      var snap = $("rx-snapshot");
      if (snap) snap.textContent = "Catalog snapshot: " + (typeof d.snapshot === "string" ? d.snapshot : "not recorded") + ". Entries are submissions or merged references, not acceptances.";
    }).catch(function () { rxText.textContent = "The research catalog did not load. Open the research library instead."; });
    fetch("/contributors.json").then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      var n = $("fellow-contrib-count");
      if (n && d && Array.isArray(d.contributors)) n.textContent = d.contributors.length + " public contributor accounts";
    }).catch(function () {});
  }
})();
