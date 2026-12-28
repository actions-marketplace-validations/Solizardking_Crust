// The payout claim page. Page text is always set with textContent.
(function () {
  "use strict";
  var c = window.claims, el = c.el, REPO = "https://github.com/Solizardking/Crust";
  var gate = { eligible: false }, buttons = [], checklistBox = null;

  function p(text, className) { return el("p", { className: className || "", textContent: text }); }
  function out(href, text, className) {
    return el("a", { href: href, className: className || "", textContent: text, target: "_blank", rel: "noopener noreferrer" });
  }
  function chip(text, kind) { var e = el("span", { className: "chip", textContent: text }); e.dataset.kind = kind || ""; return e; }
  function say(text, good) {
    var m = document.getElementById("message");
    c.say(text);
    m.dataset.kind = good ? "ok" : "";
    if (text) m.scrollIntoView({ block: "center" });
  }

  function track(slot) {
    var at = slot.status === "paid" ? 4 : !slot.claim || slot.claim.status === "reopened" ? 1 : slot.claim.status === "approved" ? 3 : 2;
    return el("ol", { className: "track" }, ["Accepted", "Address sent", "Approved", "Paid"].map(function (name, i) {
      var state = i < at ? "done" : i === at ? "now" : "next", li = el("li", { textContent: state === "now" ? ["", "Send your address", "In review", "Payment next"][i] : name });
      li.dataset.state = state;
      li.append(el("span", { className: "vh", textContent: { done: " (done)", now: " (you are here)", next: " (later)" }[state] }));
      return li;
    }));
  }

  function form(slot) {
    var old = slot.claim || {}, required = slot.requires_repo_support !== false;
    function field(name, label, type, value, hint) {
      var input = el("input", { type: type, name: name, value: value || "", autocomplete: "off", spellcheck: false, required: type === "text" });
      return el("label", { className: "field" }, [label, input].concat(hint ? [el("span", { className: "fine", textContent: hint })] : []));
    }
    function asset(name) {
      return el("label", {}, [el("input", { type: "radio", name: "asset", value: name, required: true, checked: old.asset === name }), name]);
    }
    var submit = el("button", { className: "btn primary", textContent: slot.claim ? "Update claim" : "Submit claim", disabled: required && !gate.eligible });
    var error = p("", "error");
    error.setAttribute("role", "alert");
    buttons.push({ button: submit, required: required });
    var f = el("form", {}, [
      field("address", "Your Solana address", "text", old.address, "Use a wallet you control. Don't use an exchange deposit address."),
      field("address_again", "Paste it again", "text"),
      el("fieldset", {}, [el("legend", { textContent: "Get paid in" }), el("div", { className: "choices" }, [asset("SOL"), asset("USDC")])]),
      field("email", "Email for updates (optional)", "email", old.email),
      el("label", { className: "tick" }, [el("input", { type: "checkbox", name: "public_receipt", checked: !!old.public_receipt }),
        el("span", {}, ["You may link the payment receipt from the GitHub issue.",
          el("span", { className: "fine", textContent: " Solana payments are public, so a linked receipt lets anyone connect your GitHub name to this wallet." })])]),
      error, submit,
    ]);
    f.onsubmit = function (e) {
      e.preventDefault();
      if (required && !gate.eligible) { error.textContent = "Please star and fork Solizardking/Crust on GitHub before claiming."; return; }
      var d = new FormData(f), again = f.elements.address_again;
      var same = d.get("address").trim() === d.get("address_again").trim();
      again.setAttribute("aria-invalid", String(!same));
      error.textContent = same ? "" : "The two addresses do not match.";
      if (!same) return again.focus();
      submit.disabled = true;
      c.api("/api/claims/" + encodeURIComponent(slot.slot_id), {
        address: d.get("address").trim(), address_again: d.get("address_again").trim(), asset: d.get("asset"),
        email: d.get("email").trim(), public_receipt: d.has("public_receipt"),
      }).then(function () { return load("Claim saved. The maintainer will review it.", true); })
        .catch(function (err) { submit.disabled = required && !gate.eligible; error.textContent = err.message; });
    };
    return f;
  }

  function card(slot) {
    var claim = slot.claim, box = el("section", { className: "card panel" }, [
      el("div", { className: "panel-head" }, [
        el("div", {}, [el("h2", { textContent: slot.title }), el("span", { className: "fine", textContent: slot.slot_id + " · Issue #" + slot.issue })]),
        el("span", { className: "reward", textContent: slot.reward })])]);
    if (slot.status !== "accepted" && slot.status !== "paid") {
      box.append(chip(slot.status, slot.status), p("You can claim this once your work is accepted.", "fine"));
      return box;
    }
    box.append(track(slot));
    if (claim) box.append(c.details([["Address", claim.address], ["Pay in", claim.asset], ["Email", claim.email || "None"],
      ["Public receipt", claim.public_receipt ? "Yes" : "No"]]));
    if (claim && !claim.ordinary_wallet) box.append(p(c.ODD, "warn"));
    if (slot.status === "paid") box.append(p("Paid."));
    else if (claim && claim.status === "approved") box.append(p("Approved and waiting for payment. The address is now locked."));
    else if (claim && claim.status === "submitted") box.append(p("Waiting for review. A second submission is not accepted and does not change this claim. If it must change, ask the maintainer to reopen it."));
    else if (slot.claim_window_open !== true) box.append(p("Your claim window is not open yet. Accepted work stays accepted.", "fine"));
    else {
      if (claim) box.append(p("The maintainer reopened this claim. Please check it and submit it again."));
      box.append(form(slot));
    }
    return box;
  }

  function item(ok, label, href, linkText) {
    return el("li", {}, [chip(ok ? "Done" : "To do", ok ? "accepted" : "todo"), el("span", { textContent: label })].concat(ok ? [] : [out(href, linkText, "btn small")]));
  }

  function checklist(g) {
    gate = g || { starred: false, forked: false, eligible: false };
    var recheck = el("button", { className: "btn quiet", type: "button", textContent: "Re-check GitHub" });
    recheck.onclick = function () {
      recheck.disabled = true;
      recheck.textContent = "Checking…";
      c.api("/api/claims/me?refresh=1").then(function (me) {
        renderChecklist(me.github_checks);
        var ok = me.github_checks && me.github_checks.eligible;
        say(ok ? "Thanks! Your star and fork are verified." : "Not verified yet. GitHub can take a few seconds to show a new star or fork.", ok);
      }).catch(function (e) { recheck.disabled = false; recheck.textContent = "Re-check GitHub"; say(e.message); });
    };
    return el("section", { className: "card panel" }, [
      el("h2", { textContent: "Before you claim" }),
      p("At least one of your slots asks for a star and a fork from this GitHub account. Slots without that term don't need them.", "fine"),
      el("ul", { className: "todo" }, [
        item(!!gate.starred, "Star Solizardking/Crust", REPO, "Open the repo"),
        item(!!gate.forked, "Fork Solizardking/Crust", REPO + "/fork", "Fork it"),
      ]),
      recheck,
    ]);
  }

  function renderChecklist(g) {
    var next = checklist(g);
    if (checklistBox && checklistBox.parentNode) checklistBox.replaceWith(next);
    checklistBox = next;
    buttons.forEach(function (b) { b.button.disabled = b.required && !gate.eligible; });
  }

  function panel(title, parts) { return el("section", { className: "card panel" }, [el("h2", { textContent: title })].concat(parts)); }

  function load(message, good) {
    return c.api("/api/claims/me").then(function (me) {
      say(message, good);
      if (!me.open) return c.show(panel("The claim form is not available right now", [p("Accepted work stays accepted. Do not send a payout address by DM or post it publicly. The only claim channel is https://crust.trade/claim."), out("https://crust.trade/claim", "Claim page", "btn")]));
      if (!me.user) return c.show(panel("Sign in to continue", [
        p("Use the GitHub account your bounty was accepted for. That is how we know the claim is yours."),
        el("a", { className: "btn primary", href: "/auth/login", textContent: "Sign in with GitHub" }),
        p("We ask GitHub for no permissions and only see your public profile.", "fine")]));
      c.account(me.user.login);
      buttons = [];
      gate = me.github_checks || { eligible: false };
      var parts = [];
      if (me.share_url) parts.push(panel("Claim submitted", [
        p("Thanks! Share it on X if you like. The post never includes your wallet address.", "fine"), out(me.share_url, "Share on X", "btn")]));
      var needs = me.slots.some(function (s) { return s.requires_repo_support !== false && s.status === "accepted" && !(s.claim && s.claim.status === "approved"); });
      if (needs) { checklistBox = checklist(me.github_checks); parts.push(checklistBox); }
      var order = { accepted: 0, active: 1, paid: 2 };
      parts = parts.concat(me.slots.slice().sort(function (a, b) { return order[a.status] - order[b.status]; }).map(card));
      if (!me.slots.length) parts.push(panel("Nothing to claim yet", [p("No bounty is assigned to @" + me.user.login + ". If yours was accepted for another account, sign out and use that one."),
        el("a", { className: "btn", href: "/contribute", textContent: "Find an open slot" })]));
      if (me.contact_email) parts.push(el("p", { className: "fine" }, ["Questions about a claim: ", el("a", { href: "mailto:" + me.contact_email, textContent: me.contact_email })]));
      if (me.user.owner) parts.push(el("p", {}, [el("a", { className: "btn small", href: "/review", textContent: "Review claims" })]));
      c.show.apply(null, parts);
    });
  }
  load(new URLSearchParams(location.search).has("error") ? "Sign-in did not finish. Please try again." : "")
    .catch(function (e) { c.show(); say(e.message); });
})();
