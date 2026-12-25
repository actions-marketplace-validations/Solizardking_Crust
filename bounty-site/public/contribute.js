// contribute.crust.trade. Page text is always set with textContent.
(function () {
  "use strict";
  var c = window.claims, el = c.el, $ = function (id) { return document.getElementById(id); };
  var KINDS = [["paid", "paid"], ["accepted", "accepted"], ["active", "active"], ["conditional", "requested"]];
  var board = null, me = null, fresh = false, connected = false;

  function out(href, text, className) {
    return el("a", { href: href, className: className || "", textContent: text || "", target: "_blank", rel: "noopener noreferrer" });
  }
  function sol(x) { return (Number(x) || 0).toFixed(2) + " SOL"; }

  function renderBoard(data, people) {
    ["open", "active", "accepted", "paid"].forEach(function (k) {
      $("k-" + k).textContent = data.totals[k + "_slots"];
      $("k-" + k + "-sol").textContent = sol(data.totals[k + "_sol"]);
    });
    fresh = String(data.source).indexOf("github:") === 0;
    live();
    $("synced").textContent = (fresh ? "Checked against GitHub " : "GitHub could not be reached. Saved copy, last tried ") + new Date(data.last_sync).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    var open = data.slots.filter(function (s) { return s.status === "open"; });
    $("open-list").replaceChildren.apply($("open-list"), open.length ? open.map(function (s) {
      var a = out(s.issue_url, "", "card slot");
      a.append(el("h3", { textContent: s.title }), el("span", { className: "fine", textContent: s.slot_id + " · " + s.reward_label }));
      return a;
    }) : [el("p", { className: "fine", textContent: "Every slot is taken right now. New ones appear here as soon as they open." })]);
    $("people-list").replaceChildren.apply($("people-list"), people.contributors.map(function (p) {
      var a = out("https://github.com/" + p.github, "@" + p.github);
      a.append(el("span", { className: "fine", textContent: KINDS.filter(function (k) { return p[k[0]]; }).map(function (k) { return p[k[0]] + " " + k[1]; }).join(" · ") }));
      return el("li", { className: me && me.user && me.user.login.toLowerCase() === p.github.toLowerCase() ? "me" : "" }, [a]);
    }));
  }

  function renderMe() {
    if (!me.open) return c.show(el("p", { className: "fine", textContent: "Sign-in is not available right now. The board below still works." }));
    if (!me.user) {
      return c.show(
        el("p", { textContent: "Sign in to see your slots, their status and what is left to do." }),
        el("a", { className: "btn primary", href: "/auth/login?to=contribute", textContent: "Sign in with GitHub" }),
        el("p", { className: "fine", textContent: "We ask GitHub for no permissions and only see your public profile." }));
    }
    c.account(me.user.login);
    var g = me.github_checks || {};
    function check(ok, text, href) { return el("li", {}, [(ok ? "✓ " : "○ "), ok ? text + ": done" : out(href, text)]); }
    var parts = me.slots.some(function (s) { return s.status !== "paid" && s.requires_repo_support !== false; }) ? [
      el("p", { className: "fine", textContent: "Needed to claim at least one of your slots:" }), el("ul", { className: "checks" }, [
      check(g.starred, "Star Solizardking/Crust", "https://github.com/Solizardking/Crust"),
      check(g.forked, "Fork Solizardking/Crust", "https://github.com/Solizardking/Crust/fork")])] : [];
    if (me.slots.length) {
      parts.push(el("ul", { className: "mine" }, me.slots.map(function (s) {
        var full = board && board.slots.find(function (x) { return x.slot_id === s.slot_id; });
        var kind = full && full.stage === "activation_requested" && s.status === "active" ? "conditional" : s.status;
        var chip = el("span", { className: "chip", textContent: kind === "conditional" ? "requested" : kind });
        chip.dataset.kind = kind;
        return el("li", {}, [chip, full ? out(full.issue_url, s.title) : s.title, el("span", { className: "fine", textContent: s.slot_id + " · " + s.reward })]);
      })));
      if (me.slots.some(function (s) { return s.status === "accepted"; })) parts.push(el("a", { className: "btn primary", href: "/claim", textContent: "Submit or check your payout address" }));
    } else {
      parts.push(el("p", { textContent: "No slot is assigned to this account yet." }), el("a", { className: "btn primary", href: "#open", textContent: "Find an open slot" }));
    }
    c.show.apply(null, parts);
  }

  function loadBoard() {
    return Promise.all([c.api("/api/bounties"), c.api("/api/contributors")]).then(function (r) {
      board = r[0];
      renderBoard(r[0], r[1]);
    });
  }
  // Green only when the page is connected and the server is reading the ledger from GitHub.
  function live() {
    $("live").dataset.state = connected && fresh ? "live" : "offline";
    $("live-text").textContent = !connected ? "Connecting" : fresh ? "Live" : "Cached";
  }

  if (new URLSearchParams(location.search).has("error")) c.say("Sign-in did not finish. Please try again.");
  Promise.allSettled([c.api("/api/claims/me"), loadBoard()]).then(function (r) {
    if (r[1].status === "rejected") $("open-list").replaceChildren(el("p", { className: "fine", textContent: "The board could not be loaded. Please reload the page." }));
    if (r[0].status === "rejected") { c.show(); return c.say(r[0].reason.message); }
    me = r[0].value;
    renderMe();
    if (me.user && board) return loadBoard();
  }).catch(function (e) { c.say(e.message); });

  var events = new EventSource("/api/events");
  events.addEventListener("hello", function () { connected = true; live(); });
  events.addEventListener("update", function () { loadBoard().then(function () { if (me) renderMe(); }).catch(function () {}); });
  events.onerror = function () { connected = false; live(); };
})();
