(function () {
  "use strict";
  var c = window.claims, el = c.el;

  function card(x) {
    var state = { submitted: "Waiting for your review", approved: "Approved, not marked paid", reopened: "Reopened, waiting for the winner" }[x.status];
    if (x.slot_status === "paid") state = "Paid";
    var box = el("section", { className: "card" }, [
      el("h3", { textContent: "@" + x.login + " · " + (x.reward || "unknown reward") }),
      el("p", { className: "stage", textContent: (x.title || x.slot_id) + (x.issue ? " · Issue #" + x.issue : "") }),
      el("p", { textContent: state }),
      c.details([["Address", x.address], ["Paid in", x.asset], ["Email", x.email || "None"], ["Public receipt", x.public_receipt ? "Yes" : "No, keep it private"],
        ["Submitted", new Date(x.submitted_at).toLocaleString()]])]);
    if (!x.ordinary_wallet) box.append(el("p", { className: "warn", textContent: c.ODD + " Ask the winner before you pay." }));
    if (!x.payable && x.slot_status !== "paid") box.append(el("p", { className: "warn", textContent: "Do not pay this. The slot is not accepted for this account now." }));
    var actions = el("div", { className: "actions" });
    function button(action, label, quiet) {
      var b = el("button", { className: quiet ? "btn quiet" : "btn", textContent: label });
      b.onclick = function () {
        b.disabled = true;
        c.api("/api/review/claims/" + encodeURIComponent(x.slot_id), { action: action, digest: x.digest })
          .then(function () { return load(); }).catch(function (e) { b.disabled = false; c.say(e.message); window.scrollTo(0, 0); });
      };
      actions.append(b);
    }
    if (x.payable && x.status === "submitted") button("approve", "Approve and lock address");
    if (x.payable && x.status !== "reopened") button("reopen", "Send back to the winner", true);
    if (actions.childNodes.length) box.append(actions);
    return box;
  }

  function load() {
    return c.api("/api/claims/me").then(function (me) {
      if (!me.open) return c.show(el("p", { textContent: "Claims are not set up on this server." }));
      if (!me.user) return c.show(el("a", { className: "cta", href: "/auth/login?to=review", textContent: "Sign in with GitHub" }));
      c.account(me.user.login);
      return c.api("/api/review/claims").then(function (r) {
        c.say("");
        var parts = r.claims.sort(function (a, b) { return a.submitted_at < b.submitted_at ? -1 : 1; }).map(card);
        if (!parts.length) parts.push(el("p", { textContent: "No claims yet." }));
        if (r.waiting.length) parts.push(el("h3", { textContent: "Accepted, not claimed yet" }), el("ul", {}, r.waiting.map(function (w) {
          return el("li", { textContent: "@" + w.contributor + " · " + w.slot_id + (w.can_claim ? "" : " · cannot claim until contributor_id is in the ledger") });
        })));
        c.show.apply(null, parts);
      });
    });
  }
  load().catch(function (e) { c.show(); c.say(e.message); });
})();
