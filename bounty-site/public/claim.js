(function () {
  "use strict";
  var c = window.claims, el = c.el;
  var gate = { eligible: false };
  var buttons = [];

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
    var submit = el("button", { className: "btn", textContent: slot.claim ? "Update claim" : "Submit claim", disabled: slot.requires_repo_support !== false && !gate.eligible });
    buttons.push({ button: submit, required: slot.requires_repo_support !== false });
    var f = el("form", {}, [
      field("address", "Your Solana address", "text", old.address),
      field("address_again", "Paste it again", "text"),
      el("fieldset", {}, [el("legend", { textContent: "Paid in" }), asset("SOL"), asset("USDC")]),
      field("email", "Email for updates (optional)", "email", old.email),
      el("label", { className: "check" }, [el("input", { type: "checkbox", name: "public_receipt", checked: !!old.public_receipt }),
        " You may link the payment receipt from the GitHub issue"]),
      el("p", { className: "hint", textContent: "Payments on Solana are public. A linked receipt lets anyone connect your GitHub name to this wallet." }),
      submit,
    ]);
    f.onsubmit = function (e) {
      e.preventDefault();
      if (slot.requires_repo_support !== false && !gate.eligible) return c.say("Please star and fork Solizardking/Crust on GitHub before claiming.");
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

  function item(ok, label, href, linkText) {
    return el("li", { className: ok ? "done" : "todo" }, [
      el("span", { className: "mark", textContent: ok ? "✅" : "⬜", ariaHidden: "true" }),
      " " + label + " ",
      el("a", { href: href, target: "_blank", rel: "noopener noreferrer", textContent: linkText }),
      el("span", { className: "sr", textContent: ok ? " (done)" : " (not yet)" }),
    ]);
  }

  var checklistBox = null;
  function checklist(g) {
    gate = g || { starred: false, forked: false, eligible: false };
    var recheck = el("button", { className: "btn quiet", type: "button", textContent: "Re-check GitHub" });
    recheck.onclick = function () {
      recheck.disabled = true;
      recheck.textContent = "Checking…";
      c.api("/api/claims/me?refresh=1").then(function (me) {
        renderChecklist(me.github_checks);
        c.say(me.github_checks && me.github_checks.eligible ? "Thanks! Your star and fork are verified." : "Not verified yet. GitHub can take a few seconds to show a new star or fork.");
      }).catch(function (e) { recheck.disabled = false; recheck.textContent = "Re-check GitHub"; c.say(e.message); });
    };
    return el("section", { className: "card checklist" }, [
      el("h2", { textContent: "Before you claim" }),
      el("p", { className: "hint", textContent: "For slots whose published terms require it, star and fork Solizardking/Crust with this GitHub account. Other slots retain their original terms." }),
      el("ul", {}, [
        item(!!gate.starred, "Star Solizardking/Crust", "https://github.com/Solizardking/Crust", "Open the repo"),
        item(!!gate.forked, "Fork Solizardking/Crust", "https://github.com/Solizardking/Crust/fork", "Fork it"),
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

  function share(url) {
    return el("section", { className: "card share" }, [
      el("h2", { textContent: "Claim submitted" }),
      el("p", { className: "hint", textContent: "Thanks! Share it on X if you like. The post never includes your wallet address." }),
      el("a", { className: "cta share-btn", href: url, target: "_blank", rel: "noopener noreferrer", textContent: "Share on X" }),
    ]);
  }

  function load(message) {
    return c.api("/api/claims/me").then(function (me) {
      c.say(message);
      if (!me.open) return c.show(el("p", { textContent: "Claiming here is not open yet. Until it is, DM @crustlanguage on X." }));
      if (!me.user) return c.show(
        el("p", { textContent: "Sign in with the GitHub account your bounty was accepted for. We only see your public profile." }),
        el("a", { className: "cta", href: "/auth/login", textContent: "Sign in with GitHub" }));
      c.account(me.user.login);
      buttons = [];
      var parts = [];
      if (me.share_url) parts.push(share(me.share_url));
      var canClaim = me.slots.some(function (s) { return s.requires_repo_support !== false && s.status === "accepted" && !(s.claim && s.claim.status === "approved"); });
      if (canClaim) { checklistBox = checklist(me.github_checks); parts.push(checklistBox); }
      parts = parts.concat(me.slots.map(card));
      if (!me.slots.length) parts.push(el("p", { textContent: "No bounty is assigned to this GitHub account." }));
      if (me.contact_email) parts.push(el("p", { className: "hint" }, ["Questions about a claim: ", el("a", { href: "mailto:" + me.contact_email, textContent: me.contact_email })]));
      if (me.user.owner) parts.push(el("p", {}, [el("a", { href: "/review", textContent: "Review claims" })]));
      c.show.apply(null, parts);
    });
  }
  load(new URLSearchParams(location.search).has("error") ? "Sign-in did not finish. Please try again." : "")
    .catch(function (e) { c.show(); c.say(e.message); });
})();
