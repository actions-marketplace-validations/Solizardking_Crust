// Shared by /claim and /review. Page text is always set with textContent.
(function () {
  "use strict";
  function el(tag, props, children) {
    var e = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { e[k] = props[k]; });
    (children || []).forEach(function (c) { e.append(c); });
    return e;
  }
  function api(path, body) {
    return fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.error || "Something went wrong. Please try again.");
          return j;
        });
      });
  }
  var $ = function (id) { return document.getElementById(id); };
  function show() { $("content").replaceChildren.apply($("content"), arguments); }
  function say(text) { $("message").textContent = text || ""; }
  function account(login) {
    var out = el("button", { className: "btn quiet", textContent: "Sign out" });
    out.onclick = function () { api("/auth/logout", {}).then(function () { location.reload(); }, function (e) { say(e.message); }); };
    $("account").replaceChildren("@" + login, out);
  }
  function details(rows) {
    var dl = el("dl");
    rows.forEach(function (r) { dl.append(el("dt", { textContent: r[0] }), el("dd", { textContent: r[1] })); });
    return dl;
  }
  var ODD = "This does not look like an ordinary wallet address. It may be a token account or a program address, and money sent there could be lost.";
  window.claims = { el: el, api: api, show: show, say: say, account: account, details: details, ODD: ODD };
})();
