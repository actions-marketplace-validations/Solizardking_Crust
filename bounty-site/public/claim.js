(function () {
  "use strict";
  var c = window.claims, el = c.el;

  function summary(claim) {
    return c.details([["Address", claim.address], ["Paid in", claim.asset], ["Email", claim.email || "None"],
      ["Public receipt", claim.public_receipt ? "Yes" : "No"]]);
  }

  function form(slot) {
    var old = slot.claim || {};
    function field(name, label, type, value) {
      var input = el("input", { type: type, name: name, value: value || "", autocomplete: "off", spellcheck: false, required: type === "text" });
      return el("label", {}, [label, input]);
    }
    function asset(name) {
      return el("label", {}, [el("input", { type: "radio", name: "asset", value: name, required: true, checked: old.asset === name }), " " + name]);
    }
    var f = el("form", {}, [
      field("address", "Your Solana address", "text", old.address),
      field("address_again", "Paste it again", "text"),
      el("fieldset", {}, [el("legend", { textContent: "Paid in" }), asset("SOL"), asset("USDC")]),
      field("email", "Email for updates (optional)", "email", old.email),
      el("label", { className: "check" }, [el("input", { type: "checkbox", name: "public_receipt", checked: !!old.public_receipt }),
        " You may link the payment receipt from the GitHub issue"]),
      el("p", { className: "hint", textContent: "Payments on Solana are public. A linked receipt lets anyone connect your GitHub name to this wallet." }),
      el("button", { className: "btn", textContent: slot.claim ? "Update claim" : "Submit claim" }),
    ]);
    f.onsubmit = function (e) {
      e.preventDefault();
      var d = new FormData(f);
      c.api("/api/claims/" + encodeURIComponent(slot.slot_id), {
        address: d.get("address").trim(), address_again: d.get("address_again").trim(), asset: d.get("asset"),
        email: d.get("email").trim(), public_receipt: d.has("public_receipt"),
      }).then(function () { return load("Claim saved. The maintainer will review it."); }).catch(function (err) { c.say(err.message); window.scrollTo(0, 0); });
    };
    return f;
  }

  function card(slot) {
    var box = el("section", { className: "card" }, [
      el("h3", { textContent: slot.title }), el("p", { className: "stage", textContent: "Issue #" + slot.issue + " · " + slot.reward })]);
    if (slot.claim) box.append(summary(slot.claim));
    if (slot.claim && !slot.claim.ordinary_wallet) box.append(el("p", { className: "warn", textContent: c.ODD }));
    if (slot.status === "paid") box.append(el("p", { textContent: "Paid." }));
    else if (slot.status !== "accepted") box.append(el("p", { textContent: "You can claim this once your work is accepted." }));
    else if (slot.claim && slot.claim.status === "approved") box.append(el("p", { textContent: "Approved and waiting for payment. The address is now locked." }));
    else {
      if (slot.claim) box.append(el("p", { textContent: slot.claim.status === "reopened" ? "The maintainer reopened this claim. Please check it and submit it again." : "Waiting for review. You can still change it." }));
      box.append(form(slot));
    }
    return box;
  }

  function load(message) {
    return c.api("/api/claims/me").then(function (me) {
      c.say(message);
      if (!me.open) return c.show(el("p", { textContent: "Claiming here is not open yet. Until it is, DM @crustlanguage on X." }));
      if (!me.user) return c.show(
        el("p", { textContent: "Sign in with the GitHub account your bounty was accepted for. We only see your public profile." }),
        el("a", { className: "cta", href: "/auth/login", textContent: "Sign in with GitHub" }));
      c.account(me.user.login);
      var parts = me.slots.map(card);
      if (!parts.length) parts.push(el("p", { textContent: "No bounty is assigned to this GitHub account." }));
      if (me.contact_email) parts.push(el("p", { className: "hint" }, ["Questions about a claim: ", el("a", { href: "mailto:" + me.contact_email, textContent: me.contact_email })]));
      if (me.user.owner) parts.push(el("p", {}, [el("a", { href: "/review", textContent: "Review claims" })]));
      c.show.apply(null, parts);
    });
  }
  load(new URLSearchParams(location.search).has("error") ? "Sign-in did not finish. Please try again." : "")
    .catch(function (e) { c.show(); c.say(e.message); });
})();
