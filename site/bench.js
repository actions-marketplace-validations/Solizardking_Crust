/* Live benchmarks. Everything is read from the public GitHub repository, in the browser:
   the benchmark-data branch, committed receipts, BENCHMARK.md and the Actions API. */
(function () {
  "use strict";
  var REPO = "Solizardking/Crust", WEB = "https://github.com/" + REPO, API = "https://api.github.com/repos/" + REPO;
  var RAW = "https://raw.githubusercontent.com/" + REPO + "/", LOOP = ".github/workflows/benchmark-loop.yml";
  var POLL = 120e3;  // GitHub allows 60 anonymous API calls an hour
  var $ = function (id) { return document.getElementById(id); };
  var NS = "http://www.w3.org/2000/svg";
  var ICON = { ok: "M2.5 6.5 5 9l4.5-6", bad: "M3 3l6 6M9 3l-6 6", warn: "M6 2.5v4M6 9v.2", wait: "M6 3v3l2 1.5" };
  var latest = null, history = null, runs = null, jobs = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function svg(tag, attrs, text) {
    var node = document.createElementNS(NS, tag);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (text != null) node.textContent = text;
    return node;
  }
  function chip(kind, text) {
    var node = el("span", "chip " + kind), icon = svg("svg", { viewBox: "0 0 12 12", "aria-hidden": "true" });
    icon.appendChild(svg("path", { d: ICON[kind], fill: "none", stroke: "currentColor", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    node.appendChild(icon); node.appendChild(document.createTextNode(text));
    return node;
  }
  function link(href, text, cls) {
    var a = el("a", cls, text);
    if (/^https:\/\//.test(href)) a.href = href;
    return a;
  }
  function n(x, digits) { return x.toLocaleString("en-US", { maximumFractionDigits: digits == null ? 2 : digits }); }
  function short(x) { return x >= 1e6 ? n(x / 1e6, 1) + "M" : x >= 1e4 ? n(x / 1e3, 0) + "K" : n(x, 0); }
  function plural(x, unit) { return n(x, 0) + " " + unit + (x === 1 ? "" : "s"); }
  function pretty(name) { return name.charAt(0).toUpperCase() + name.slice(1); }
  function sum(lanes, key) { return Object.keys(lanes).reduce(function (s, k) { return s + lanes[k][key]; }, 0); }
  function ago(date) {
    var m = Math.max(0, Math.round((Date.now() - new Date(date)) / 6e4));
    return m < 1 ? "just now" : m < 60 ? plural(m, "minute") + " ago" : m < 2880 ? plural(Math.round(m / 60), "hour") + " ago" : plural(Math.round(m / 1440), "day") + " ago";
  }
  function when(date) { return new Date(date).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); }
  function table(head, rows) {
    var t = el("table"), tr = el("tr"), body = el("tbody");
    head.forEach(function (h) { tr.appendChild(el("th", h[1], h[0])); });
    t.appendChild(el("thead")).appendChild(tr);
    rows.forEach(function (cells) {
      var r = el("tr");
      cells.forEach(function (c, i) {
        var td = el("td", head[i][1]);
        if (c && c.nodeType) td.appendChild(c); else td.textContent = c;
        r.appendChild(td);
      });
      body.appendChild(r);
    });
    t.appendChild(body);
    return t;
  }
  function fill(node, child) { node.textContent = ""; node.appendChild(child); }
  function problem(node, what) { fill(node, el("p", "problem", what + " could not be loaded from GitHub. Reload the page to try again.")); }

  /* reading GitHub */
  function get(url, headers) {
    return fetch(url, { headers: headers || {}, credentials: "omit", referrerPolicy: "no-referrer" }).then(function (r) {
      if (r.ok) return r;
      var e = new Error("HTTP " + r.status);
      if ((r.status === 403 || r.status === 429) && r.headers.get("X-RateLimit-Remaining") === "0") e.reset = Number(r.headers.get("X-RateLimit-Reset")) * 1000;
      throw e;
    });
  }
  function json(url, headers) { return get(url, headers).then(function (r) { return r.json(); }); }
  function file(path) { return json(RAW + "main/" + path); }
  function feed(name, fresh) {
    // The API copy is current. The raw copy can be five minutes old, but costs no API calls.
    return fresh ? json(API + "/contents/" + name + "?ref=benchmark-data", { Accept: "application/vnd.github.raw+json" })
      : json(RAW + "benchmark-data/" + name);
  }

  /* latest run */
  function nextRun() {
    var d = new Date(); d.setUTCMinutes(17, 0, 0);
    while (d.getTime() <= Date.now() || d.getUTCHours() % 6) d.setTime(d.getTime() + 36e5);
    var m = Math.round((d - Date.now()) / 6e4);
    return m < 60 ? "in " + plural(m, "minute") : "in " + Math.floor(m / 60) + " h " + (m % 60) + " min";
  }
  function showRun() {
    if (!latest) return;
    var active = (runs || []).filter(function (r) { return r.path === LOOP && r.head_branch === "main" && r.status !== "completed"; })[0];
    var facts = $("run-facts"), text = $("run-text");
    function fact(name, value) {
      var d = el("div"), dd = el("dd");
      d.appendChild(el("dt", "", name));
      if (value.nodeType) dd.appendChild(value); else dd.textContent = value;
      d.appendChild(dd); facts.appendChild(d);
    }
    facts.textContent = "";
    fill($("run-chip"), active ? chip("wait", "Running now") : latest.passed ? chip("ok", "Passed") : chip("bad", "Failed"));
    $("progress").hidden = !active;
    if (active) {
      var list = jobs && jobs.id === active.id ? jobs.list : [], done = list.filter(function (j) { return j.status === "completed"; }).length;
      $("progress-bar").style.width = (list.length ? 100 * done / list.length : 4) + "%";
      $("run-big").textContent = "Run " + active.run_number + " is in progress";
      text.textContent = (list.length ? done + " of " + plural(list.length, "job") + " finished so far. " : "") + "The numbers below are from run " + latest.run.run_number + ".";
    } else {
      $("run-big").textContent = n(latest.transactions, 0) + " transactions";
      text.textContent = plural(sum(latest.load, "mismatches"), "wrong result") + " across " + plural(latest.shards, "parallel job") + ", " + ago(latest.run.date) + ".";
      if (latest.regressions.length) text.textContent += " " + latest.regressions.join(". ") + ".";
    }
    fact("Run", link(WEB + "/actions/runs/" + latest.run.run_id, "#" + latest.run.run_number));
    fact("Commit", link(WEB + "/commit/" + latest.run.commit, latest.run.commit.slice(0, 7), "mono"));
    fact("Replays each second", n(sum(latest.load, "per_second"), 0));
    fact("Next scheduled run", nextRun());
  }

  /* trends */
  var tip = $("tip");
  function trend(title, unit, value, digits) {
    var data = history.runs.map(function (r) { return { run: r, y: value(r) }; }).filter(function (d) { return d.y != null; });
    var box = el("div", "card chart"), now = el("p", "now"), last = data[data.length - 1];
    box.appendChild(el("h3", "", title));
    now.appendChild(el("b", "", digits == null ? short(last.y) : n(last.y, digits)));
    now.appendChild(document.createTextNode(unit + " in run " + last.run.run_number));
    box.appendChild(now);
    var W = 560, H = 190, L = 44, R = 12, T = 8, B = 24, top = Math.max.apply(null, data.map(function (d) { return d.y; }));
    var unitStep = Math.pow(10, Math.floor(Math.log10(top))) / 2;
    var tick = [0.5, 1, 2, 4, 5, 10].map(function (m) { return m * unitStep; }).filter(function (s) { return top / s <= 4; })[0];
    var max = Math.ceil(top / tick) * tick;
    var x = function (i) { return data.length < 2 ? (L + W - R) / 2 : L + (W - L - R) * i / (data.length - 1); };
    var y = function (v) { return T + (H - T - B) * (1 - v / max); };
    var chart = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", tabindex: 0, "aria-label": title + ", " + data.length + " runs, latest " + n(last.y) + " " + unit + ". Use the arrow keys to read each run." });
    for (var v = 0; v <= max + tick / 2; v += tick) {
      chart.appendChild(svg("line", { "class": "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }));
      chart.appendChild(svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, max >= 1e6 ? n(v / 1e6, 1) + "M" : n(v, 0)));
    }
    chart.appendChild(svg("text", { x: x(0), y: H - 4 }, "run " + data[0].run.run_number));
    if (data.length > 1) chart.appendChild(svg("text", { x: W - R, y: H - 4, "text-anchor": "end" }, "run " + last.run.run_number));
    chart.appendChild(svg("path", { "class": "line", d: data.map(function (d, i) { return (i ? "L" : "M") + x(i).toFixed(1) + " " + y(d.y).toFixed(1); }).join("") }));
    var cross = svg("line", { "class": "cross", y1: T, y2: H - B, visibility: "hidden" }), dot = svg("circle", { "class": "dot", r: 5, cx: x(data.length - 1), cy: y(last.y) });
    chart.appendChild(cross); chart.appendChild(dot); box.appendChild(chart);
    var at = data.length - 1;
    function read(i) {
      at = Math.max(0, Math.min(data.length - 1, i));
      var d = data[at], r = chart.getBoundingClientRect(), px = r.left + x(at) / W * r.width;
      cross.setAttribute("x1", x(at)); cross.setAttribute("x2", x(at)); cross.setAttribute("visibility", "visible");
      dot.setAttribute("cx", x(at)); dot.setAttribute("cy", y(d.y));
      tip.textContent = ""; tip.appendChild(el("b", "", n(d.y) + " " + unit));
      tip.appendChild(document.createTextNode("Run " + d.run.run_number + ", " + d.run.commit.slice(0, 7) + (d.run.passed ? "" : ", failed") + "\n" + when(d.run.date)));
      tip.hidden = false;
      tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, px + 12)) + "px";
      tip.style.top = Math.max(8, r.top + y(d.y) / H * r.height - tip.offsetHeight - 12) + "px";
    }
    function leave() {
      tip.hidden = true; at = data.length - 1; cross.setAttribute("visibility", "hidden");
      dot.setAttribute("cx", x(at)); dot.setAttribute("cy", y(last.y));
    }
    chart.addEventListener("pointermove", function (e) {
      var r = chart.getBoundingClientRect();
      read(Math.round(((e.clientX - r.left) / r.width * W - L) / (W - L - R) * (data.length - 1)));
    });
    chart.addEventListener("pointerleave", leave); chart.addEventListener("blur", leave);
    chart.addEventListener("focus", function () { if (chart.matches(":focus-visible")) read(at); });
    chart.addEventListener("keydown", function (e) {
      var to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: data.length - 1 }[e.key];
      if (to != null) { e.preventDefault(); read(to); }
    });
    return box;
  }
  function showHistory() {
    var charts = $("charts"), lane = function (name, key) { return function (r) { return r.load[name] ? r.load[name][key] : null; }; };
    charts.textContent = "";
    charts.appendChild(trend("Finance, all 14 operations", "mean CU", lane("finance-full", "cu_mean"), 2));
    charts.appendChild(trend("Draft AMM, random pools", "mean CU", lane("draft-amm", "cu_mean"), 2));
    charts.appendChild(trend("Finance, most expensive transaction", "CU", lane("finance-full", "cu_max"), 0));
    charts.appendChild(trend("Load", "transactions", function (r) { return r.transactions; }));
    fill($("history"), table([["Run"], ["Commit"], ["Finished"], ["Result"], ["Transactions", "num"], ["Wrong", "num"], ["Finance CU", "num"], ["AMM CU", "num"]],
      history.runs.slice().reverse().map(function (r) {
        return [link(WEB + "/actions/runs/" + r.run_id, "#" + r.run_number), link(WEB + "/commit/" + r.commit, r.commit.slice(0, 7), "mono"), when(r.date),
          r.passed ? chip("ok", "Passed") : chip("bad", "Failed"), n(r.transactions, 0), n(r.wrong_results, 0),
          r.load["finance-full"] ? n(r.load["finance-full"].cu_mean) : "–", r.load["draft-amm"] ? n(r.load["draft-amm"].cu_mean) : "–"];
      })));
  }

  /* compiled programs */
  function showTargets(base) {
    var names = Object.keys(latest.targets).sort(function (a, b) { return latest.targets[b].elf_bytes - latest.targets[a].elf_bytes; });
    fill($("targets"), table([["Program"], ["Bytes", "num"], ["Against baseline"], ["Mean CU", "num"], ["Max CU", "num"], ["Compile", "num"], ["Smaller version found"], ["SHA-256", "sha"]], names.map(function (name) {
      var t = latest.targets[name], b = base && base.targets[name], c = t.candidate, d = b ? t.elf_bytes - b.elf_bytes : null;
      return [el("b", "", name), n(t.elf_bytes, 0), d == null ? "no baseline" : d === 0 ? "same" : n(Math.abs(d), 0) + (d < 0 ? " smaller" : " larger"),
        t.fixed ? n(t.fixed.cu_mean) : "–", t.fixed ? n(t.fixed.cu_max) : "–", n(t.compile_ms, 0) + " ms",
        !c ? "no" : c.verdict === "candidate" ? n(c.saved_bytes, 0) + " bytes less, for review" : c.verdict, t.elf_sha256.slice(0, 8) + "…" + t.elf_sha256.slice(-4)];
    })));
  }

  /* head to head: rows are [name, [crust, rival, ...], own scale?] */
  function block(title, series, rows, note, receipt, wide) {
    var box = el("article", "card block" + (wide ? " wide" : "")), top = el("div", "top"), legend = el("div", "legend"), list = el("div", "rows"), foot = el("p", "fine", note + " ");
    var most = function (r) { return Math.max.apply(null, r[1].filter(function (v) { return v != null; })); };
    var shared = Math.max.apply(null, rows.map(most));
    top.appendChild(el("h3", "", title));
    series.forEach(function (s, i) { var k = el("span"); k.appendChild(el("i", "s" + i)); k.appendChild(document.createTextNode(s)); legend.appendChild(k); });
    top.appendChild(legend); box.appendChild(top);
    rows.forEach(function (r) {
      var line = el("div"), set = el("div", "set"), a = r[1][0], b = r[1].slice(1).filter(function (v) { return v != null; })[0], max = r[2] ? most(r) : shared;
      line.appendChild(el("span", "name", r[0]));
      r[1].forEach(function (v, i) {
        if (v == null) return;
        var bar = el("div", "meter"), track = el("span"), mark = el("i", "s" + i), text = el("span", "", n(v));
        mark.style.width = 100 * v / max + "%"; bar.title = series[i] + ": " + n(v);
        text.insertBefore(el("span", "vh", series[i] + " "), text.firstChild);
        track.appendChild(mark); bar.appendChild(track); bar.appendChild(text); set.appendChild(bar);
      });
      line.appendChild(set);
      var p = Math.round(100 * Math.abs(1 - a / b));
      line.appendChild(el("span", "diff" + (b - a > 0.005 ? " win" : ""), Math.abs(a - b) < 0.005 ? "tied" : (p < 1 ? "<1" : a < b && p > 99 ? ">99" : p) + "% " + (a < b ? "lower" : "higher")));
      list.appendChild(line);
    });
    box.appendChild(list); foot.appendChild(link(WEB + "/blob/main/" + receipt, "Source")); box.appendChild(foot);
    return box;
  }
  function pool(v) { return ["500K", "5M", "50M", "500M", "5B", "50B", "500B", "5T"][Math.round(Math.log10(v / 5e5))] + " a side"; }
  var REMATCH = "native/receipts/finance-full-14-op-rematch.json", PINOCCHIO = "benchmarks/ctc1-pinocchio/README.md";
  var BLOCKS = [
    { wide: true, files: [REMATCH], draw: function (d) {
      var ops = d.accepted.per_operation, m = d.accepted.mean_cu, names = Object.keys(ops).sort(function (a, b) { return ops[a].opcode - ops[b].opcode; });
      var lose = names.filter(function (k) { return ops[k].crust.mean - ops[k].rootbit.mean > 0.005; }).length;
      return block("Finance suite against Rootbit 3.5", ["Crust", "Rootbit 3.5"], [["All 14, equal weight", [m.crust, m.rootbit]]].concat(names.map(function (k) { return [k, [ops[k].crust.mean, ops[k].rootbit.mean]]; })),
        "10,000 accepted inputs for each operation. Both programs were frozen before the seed was drawn. Rootbit is lower on " + lose + " operations and has the smaller program. Crust ran both sides, and Rootbit has not endorsed the result.", REMATCH, true);
    } },
    { files: ["native/receipts/draft-amm-rivals.json"], draw: function (d) {
      return block("Draft AMM by pool size", ["Crust", "Rootbit 3.5 candidate", "Rattle 0.4"], d.pools.map(function (p) { return [pool(p.size), [p.crust.mean_cu, p.rootbit.mean_cu, p.rattle.mean_cu]]; }),
        "100 swaps at each size. Percentages are against Rootbit. One program on one VM, not a comparison of whole languages.", "native/receipts/draft-amm-rivals.json");
    } },
    { files: ["native/receipts/wide-expr-bench.json"], draw: function (d) {
      var rows = Object.keys(d.shapes).filter(function (k) { return d.shapes[k].everyday.baseline; }).map(function (k) { var s = d.shapes[k].everyday; return [pretty(k), [s.current, s.baseline]]; });
      return block("Common calculations, now and before", ["Now", "Before"], rows, "Everyday amounts, against an earlier Crust compiler. Very large amounts gain less, and two of them gain nothing. Arithmetic only.", "native/receipts/wide-expr-bench.json");
    } },
    { files: ["native/receipts/finance-full-14-op-progress.json"], draw: function (d) {
      var ops = d.per_operation, rows = Object.keys(ops).filter(function (k) { return Math.abs(ops[k].after - ops[k].before) > 0.005; }).map(function (k) { return [k, [ops[k].after, ops[k].before]]; });
      return block("One compiler change", ["Now", "Before"], [["All 14, equal weight", [d.after.mean_cu, d.before.mean_cu]]].concat(rows), "The finance program on the same 140,000 inputs. Operations that did not change are left out.", "native/receipts/finance-full-14-op-progress.json");
    } },
    { files: ["ml/receipts/boros-comparison.json"], draw: function (d) {
      var label = { matmul: "Matrix product ", training: "20 training steps ", autodiff: "Reverse mode " };
      return block("Machine-learning kernels, in microseconds", ["Crust", "Fastest of PyTorch, NumPy and Candle"], Object.keys(d.same_host).sort().map(function (k) {
        var r = d.same_host[k], i = k.lastIndexOf("_"), rivals = ["candle", "numpy", "pytorch"].filter(function (f) { return r.others[f]; }).map(function (f) { return r.others[f]; });
        return [label[k.slice(0, i)] + k.slice(i + 1).replace(/x/g, "×") + (r.exact ? "" : " *"), [r.crust_us, Math.min.apply(null, rivals)], true];
      }), "Median of " + d.rounds + " rounds on one CPU thread. Each row has its own scale. Rows marked * use fused arithmetic checked by tolerance. With exact arithmetic, NumPy is faster on the 64×64×64 product.", "ml/receipts/boros-comparison.json");
    } },
    { files: [], draw: function () {
      return block("Token transfer against Pinocchio", ["Crust", "Pinocchio 0.10.2"], [["Accepted transfer", [95, 127]], ["Refused transfer, median", [90, 120]]], "147 cases for each build. One narrow program, not a comparison of whole frameworks.", PINOCCHIO);
    } },
    { files: ["native/receipts/draft-amm-same-vm.json", REMATCH], draw: function (amm, fin) {
      var p = amm.programs;
      return block("Program size, in bytes", ["Crust", "Rival"], [["Finance: Rootbit 3.5", [fin.crust.elf_bytes, fin.rootbit.elf_bytes]], ["AMM: Rootbit 3.5", [p.crust.elf_bytes, p.rootbit.elf_bytes]], ["AMM: Rattle 0.4", [p.crust.elf_bytes, p.rattle.elf_bytes]], ["Transfer: Pinocchio", [880, 1688]]],
        "Rootbit's programs are smaller on both workloads it shares with Crust.", "BENCHMARK.md");
    } }
  ];
  function showBlocks() {
    BLOCKS.forEach(function (b) {
      var slot = el("div", "card block" + (b.wide ? " wide" : ""));
      slot.appendChild(el("p", "fine", "Loading.")); $("blocks").appendChild(slot);
      Promise.all(b.files.map(file)).then(function (data) { slot.replaceWith(b.draw.apply(b, data)); }).catch(function () { problem(slot, b.files[0].split("/").pop()); });
    });
  }

  /* protocol checks */
  function showProtocols() {
    var R = "native/receipts/";
    Promise.all([R + "x402-release.json", R + "raydium-exact-in.json", R + "token-2022-payout.json", R + "agent-permit.json", "verify/receipts/finance-proofs.json"].map(file)).then(function (d) {
      var row = function (name, paths, size, also, doc) { return [el("b", "", name), n(paths, 0), n(size, 0), also, link(WEB + "/blob/main/" + doc, "What is covered")]; };
      var cases = function (r) { return r.runtimes[0].cases.length + " replay cases"; }, fin = d[4].results;
      fill($("protocols"), table([["Program"], ["Paths", "num"], ["Bytes", "num"], ["Also checked"], ["Scope"]], [
        row("x402 escrow release", d[0].binary_proof.result.paths, d[0].binary.bytes, d[0].rules_proof.obligations + " rules proved in Lean, " + cases(d[0]), "docs/x402-release.md"),
        row("Raydium exact-in quote", d[1].binary_proof.result.paths, d[1].binary[0].bytes, n(d[1].runtimes[0].outcomes.accepted, 0) + " accepted quotes equal to Raydium's own code", "docs/raydium-quote.md"),
        row("Token-2022 payout splitter", d[2].binary_proof.result.paths, d[2].binary[0].bytes, "Rules proved in Lean, " + cases(d[2]), "docs/token-2022-payout.md"),
        row("Metaplex agent permissions", d[3].binary_proof.result.paths, d[3].binary[0].bytes, "Rules proved in Lean, " + cases(d[3]), "docs/agent-permit.md"),
        row("Finance, two operations", fin.reduce(function (s, r) { return s + r.paths; }, 0), d[4].elf_bytes, pretty(fin.map(function (r) { return r.name.toLowerCase(); }).join(", ")), "docs/verify-artifact.md")
      ]));
    }).catch(function () { problem($("protocols"), "The protocol receipts"); });
  }
  function showTrading() {
    var R = "native/receipts/";
    Promise.all([R + "swap-route.json", R + "rise-margin.json", R + "meteora-dlmm-vectors.json"].map(file)).then(function (d) {
      var route = d[0].programs, rise = d[1].programs, meteora = d[2].full_run;
      var total = function (tally) { return Object.keys(tally).reduce(function (s, k) { return s + tally[k]; }, 0); };
      var row = function (name, what, p, with_, doc) {
        return [el("b", "", name), what, p.binary_proof.status === "proved" ? chip("ok", "Proved") : chip("bad", "Not proved"), with_, n(p.bytes, 0), n(p.everyday_compute_units.mean, 0), link(WEB + "/blob/main/docs/" + doc, "What is covered")];
      };
      var client = "Meteora's client, " + n(meteora.cases, 0) + " swaps across both quotes. No output differed";
      var integers = function (p) { return "Big-integer reference, " + n(total(p.replay), 0) + " cases, all the same"; };
      var phoenix = function (p) {
        var off = p.beside_rise["Rise one lower"] || 0;
        return "Phoenix's Rise code, " + n(total(p.beside_rise), 0) + " cases, " + (off ? off + " where Rise is one lower" : "all the same");
      };
      fill($("trading-table"), table([["Program"], ["What it checks"], ["Bytes equal source"], ["Compared with"], ["Bytes", "num"], ["Mean CU", "num"], ["Scope"]], [
        row("Meteora, sell X", "Output of a swap inside one price bin", route.dlmm_sell_x, client, "swap-route.md"),
        row("Meteora, sell Y", "The other direction", route.dlmm_sell_y, client, "swap-route.md"),
        row("Round trip", "Raydium, then Meteora, with at least the profit you set", route.round_trip, integers(route.round_trip), "swap-route.md"),
        row("Settlement", "What left and what arrived, after any swap", route.settle_swap, integers(route.settle_swap), "swap-route.md"),
        row("Phoenix margin", "Collateral needed to open a position", rise.rise_margin, phoenix(rise.rise_margin), "rise-margin.md"),
        row("Phoenix open", "Enough collateral, with your own buffer", rise.rise_open, phoenix(rise.rise_open), "rise-margin.md"),
        row("Phoenix health", "Distance above the liquidation line", rise.rise_health, phoenix(rise.rise_health), "rise-margin.md"),
        row("Phoenix bid", "Margin for one resting bid", rise.rise_bid, phoenix(rise.rise_bid), "rise-margin.md"),
        row("Phoenix leverage", "Most leverage allowed between two size tiers", rise.rise_leverage, phoenix(rise.rise_leverage), "rise-margin.md")
      ]));
    }).catch(function () { problem($("trading-table"), "The trading receipts"); });
  }
  function showWorkflows() {
    var seen = {}, list = [];
    runs.forEach(function (r) { if (/^\.github\/workflows\//.test(r.path) && !seen[r.path]) { seen[r.path] = 1; list.push(r); } });
    list.sort(function (a, b) { return (b.path === LOOP) - (a.path === LOOP) || a.name.localeCompare(b.name); });
    fill($("workflows"), table([["Workflow"], ["Result"], ["Branch"], ["Started"], ["Run"]], list.map(function (r) {
      var c = r.status !== "completed" ? chip("wait", "Running") : r.conclusion === "success" ? chip("ok", "Passed") : r.conclusion === "failure" ? chip("bad", "Failed") : chip("warn", pretty(String(r.conclusion).replace(/_/g, " ")));
      return [el("b", "", r.name), c, r.head_branch, ago(r.run_started_at), link(WEB + "/actions/runs/" + r.id, "#" + r.run_number)];
    })));
  }

  /* BENCHMARK.md, built as DOM nodes so nothing in the file can run */
  function inline(node, text) {
    var re = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]*)\]\(([^)\s]+)\)/g, at = 0, m;
    while ((m = re.exec(text))) {
      node.appendChild(document.createTextNode(text.slice(at, m.index))); at = re.lastIndex;
      if (m[1] != null) node.appendChild(el("code", "", m[1]));
      else if (m[2] != null) inline(node.appendChild(el("strong")), m[2]);
      else inline(node.appendChild(link(/^https:\/\//.test(m[4]) ? m[4] : WEB + "/blob/main/" + (m[4].charAt(0) === "#" ? "BENCHMARK.md" : "") + m[4], "")), m[3]);
    }
    node.appendChild(document.createTextNode(text.slice(at)));
    return node;
  }
  function markdown(source) {
    var out = document.createDocumentFragment(), lines = source.replace(/\r/g, "").split("\n"), i = 0, m;
    var cells = function (l) { return l.trim().replace(/^\||\|$/g, "").split("|").map(function (c) { return c.trim(); }); };
    while (i < lines.length) {
      var l = lines[i];
      if ((m = /^\s*<img\s[^>]*src="([^"]+)"[^>]*alt="([^"]*)"/.exec(l))) {
        var img = el("img"); img.loading = "lazy"; img.alt = m[2]; img.src = "benchmarks/" + m[1].split("/").pop().replace(/\.png$/, ".webp");
        out.appendChild(img); i++;
      } else if (!l.trim() || /^\s*</.test(l)) i++;
      else if (/^```/.test(l)) {
        var code = [];
        for (i++; i < lines.length && !/^```/.test(lines[i]); i++) code.push(lines[i]);
        i++; out.appendChild(el("pre", "", code.join("\n")));
      } else if ((m = /^(#{1,4}) (.*)/.exec(l))) {
        if (m[1].length > 1) out.appendChild(inline(el(m[1].length === 2 ? "h3" : "h4"), m[2]));
        i++;
      } else if (/^\|/.test(l) && /^\|[\s:|-]+$/.test(lines[i + 1] || "")) {
        var head = cells(l), align = cells(lines[i + 1]).map(function (c) { return /:$/.test(c) ? "num" : ""; }), rows = [], box = el("div", "scroll");
        for (i += 2; i < lines.length && /^\|/.test(lines[i]); i++) rows.push(cells(lines[i]).map(function (c) { return inline(el("span"), c); }));
        box.appendChild(table(head.map(function (h, k) { return [h, align[k]]; }), rows)); out.appendChild(box);
      } else if ((m = /^(-|\d+\.) /.exec(l))) {
        var list = el(m[1] === "-" ? "ul" : "ol");
        while (i < lines.length && (m = /^(?:-|\d+\.) (.*)/.exec(lines[i]))) {
          var item = m[1];
          for (i++; i < lines.length && /^\s+\S/.test(lines[i]); i++) item += " " + lines[i].trim();
          list.appendChild(inline(el("li"), item));
        }
        out.appendChild(list);
      } else {
        var para = [lines[i++].trim()];
        for (; i < lines.length && lines[i].trim() && !/^(#{1,4} |\||```|- |\d+\. |\s*<)/.test(lines[i]); i++) para.push(lines[i].trim());
        out.appendChild(inline(el("p"), para.join(" ")));
      }
    }
    return out;
  }

  /* start, then keep watching */
  function loadFeed(fresh) {
    return Promise.all([feed("latest.json", fresh), feed("history.json", fresh)]).then(function (d) {
      latest = d[0]; history = d[1]; showRun(); showHistory();
      return file("benchmarks/loop/baseline.json").then(showTargets, function () { showTargets(null); });
    });
  }
  function watch() {
    if (document.hidden) return void setTimeout(watch, 5e3);
    var wait = POLL;
    json(API + "/actions/runs?per_page=100").then(function (d) {
      runs = d.workflow_runs; showWorkflows();
      var loop = runs.filter(function (r) { return r.path === LOOP && r.head_branch === "main"; }), work = [];
      var active = loop.filter(function (r) { return r.status !== "completed"; })[0], done = loop.filter(function (r) { return r.status === "completed" && r.conclusion !== "cancelled"; })[0];
      if (active) work.push(json(API + "/actions/runs/" + active.id + "/jobs?per_page=100").then(function (j) { jobs = { id: active.id, list: j.jobs }; }));
      if (latest && done && done.run_number > latest.run.run_number) work.push(loadFeed(true));
      return Promise.all(work);
    }).catch(function (e) {
      if (e.reset) wait = Math.max(POLL, e.reset - Date.now() + 5e3);
      if (!runs) fill($("workflows"), el("p", "problem", e.reset ? "GitHub's hourly limit for your network is used up. Workflow results return at " + when(e.reset) + "." : "Workflow results could not be loaded from GitHub. Reload the page to try again."));
    }).then(function () { showRun(); setTimeout(watch, wait); });
  }
  showBlocks(); showTrading(); showProtocols();
  get(RAW + "main/BENCHMARK.md").then(function (r) { return r.text(); }).then(function (t) { fill($("doc"), markdown(t)); }).catch(function () { problem($("doc"), "BENCHMARK.md"); });
  loadFeed(false).catch(function () {
    $("run-big").textContent = "No live data";
    $("run-text").textContent = "The benchmark feed could not be loaded from GitHub. Reload the page to try again.";
    ["charts", "history", "targets"].forEach(function (id) { problem($(id), "The benchmark feed"); });
  }).then(watch);
})();
