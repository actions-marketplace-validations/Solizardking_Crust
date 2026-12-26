// TEST ONLY. Local fictional fair launch math. No network calls, no accounts, no transactions.
// Mirrors examples/fair-launch/reference.py with BigInt so u64 values stay exact.
(function () {
  "use strict";
  var U64_MAX = (1n << 64n) - 1n;

  function parseU64(text) {
    var t = String(text).trim();
    if (!/^(0|[1-9][0-9]*)$/.test(t)) { return null; }
    var n = BigInt(t);
    return n <= U64_MAX ? n : null;
  }

  function refused(reason) {
    return { status: "refused", reason: reason };
  }

  // Same rules as reference.py allocate().
  function allocate(input) {
    var supply = parseU64(input.supply);
    var feeBps = parseU64(input.fee_bps);
    var cap = parseU64(input.participant_cap);
    var maxParticipants = parseU64(input.max_participants);
    var requests = [];
    for (var i = 0; i < input.requests.length; i++) {
      var r = parseU64(input.requests[i]);
      if (r === null) { return refused("invalid_u64"); }
      requests.push(r);
    }
    if (supply === null || feeBps === null || cap === null || maxParticipants === null) {
      return refused("invalid_u64");
    }
    if (feeBps > 10000n) { return refused("fee_bps_above_10000"); }
    if (maxParticipants === 0n) { return refused("max_participants_zero"); }
    if (BigInt(requests.length) > maxParticipants) { return refused("too_many_participants"); }

    var fee = supply * feeBps / 10000n;
    var distributable = supply - fee;
    var capped = requests.map(function (r) { return r < cap ? r : cap; });
    var total = capped.reduce(function (a, b) { return a + b; }, 0n);
    if (total > U64_MAX) { return refused("total_capped_above_u64"); }
    var mode, allocations;
    if (total === 0n) {
      mode = "no_demand";
      allocations = capped.map(function () { return 0n; });
    } else if (total <= distributable) {
      mode = total === distributable ? "exact_fill" : "undersubscribed";
      allocations = capped.slice();
    } else {
      mode = "oversubscribed";
      allocations = capped.map(function (c) { return distributable * c / total; });
    }
    var allocated = allocations.reduce(function (a, b) { return a + b; }, 0n);
    return {
      status: "accepted", reason: null, mode: mode, fee: fee, distributable: distributable,
      requests: requests, capped_requests: capped, total_capped: total, allocations: allocations,
      allocated_sum: allocated, unallocated: distributable - allocated, supply: supply
    };
  }

  var REASONS = {
    invalid_u64: "Every value must be a whole number from 0 to 18446744073709551615, written without leading zeros.",
    fee_bps_above_10000: "The fee cannot be more than 10000 basis points (100%).",
    max_participants_zero: "The maximum number of participants must be at least 1.",
    too_many_participants: "There are more participant requests than the maximum number of participants.",
    total_capped_above_u64: "The capped requests add up to more than 18446744073709551615, which does not fit in one u64 total."
  };
  var MODES = {
    no_demand: "No demand: every capped request is 0, so nothing is allocated and everything distributable stays unallocated.",
    undersubscribed: "Undersubscribed: everyone gets their capped request, and the unsold part stays unallocated.",
    exact_fill: "Exact fill: the capped requests add up to exactly the distributable amount.",
    oversubscribed: "Oversubscribed: each participant gets a pro-rata share, rounded down; the rounding dust stays unallocated."
  };
  var PRESETS = {
    undersubscribed: { supply: "1000000", fee_bps: "250", participant_cap: "100000", max_participants: "10", requests: "100000, 200000, 50000" },
    oversubscribed: { supply: "1000", fee_bps: "100", participant_cap: "900", max_participants: "4", requests: "700, 500, 333, 1" },
    too_many: { supply: "10000", fee_bps: "0", participant_cap: "1000", max_participants: "2", requests: "10, 20, 30" },
    large: { supply: "18446744073709551615", fee_bps: "30", participant_cap: "18446744073709551615", max_participants: "4", requests: "18446744073709551615, 18446744073709551614, 9223372036854775808, 1" }
  };

  function why(result, i) {
    if (result.mode === "oversubscribed") { return "pro-rata floor share"; }
    if (result.mode === "no_demand") { return "no demand"; }
    return result.capped_requests[i] < result.requests[i] ? "limited by the cap" : "full capped request";
  }

  function render() {
    var input = {
      supply: document.getElementById("supply").value,
      fee_bps: document.getElementById("fee_bps").value,
      participant_cap: document.getElementById("participant_cap").value,
      max_participants: document.getElementById("max_participants").value,
      requests: document.getElementById("requests").value.split(/[\s,]+/).filter(function (s) { return s.length > 0; })
    };
    var result = allocate(input);
    var summary = document.getElementById("summary");
    var rows = document.getElementById("rows");
    var totals = document.getElementById("totals");
    rows.textContent = "";
    totals.textContent = "";
    if (result.status === "refused") {
      summary.textContent = "Refused: " + REASONS[result.reason];
      summary.className = "refused";
      return;
    }
    summary.className = "";
    summary.textContent = MODES[result.mode];
    for (var i = 0; i < result.allocations.length; i++) {
      var tr = document.createElement("tr");
      [String(i + 1), result.requests[i].toString(), result.capped_requests[i].toString(),
        result.allocations[i].toString(), why(result, i)].forEach(function (v) {
        var td = document.createElement("td");
        td.textContent = v;
        tr.appendChild(td);
      });
      rows.appendChild(tr);
    }
    var conserved = result.fee + result.allocated_sum + result.unallocated === result.supply;
    [["Fictional supply", result.supply], ["Fee", result.fee], ["Distributable", result.distributable],
      ["Total after caps", result.total_capped], ["Allocated", result.allocated_sum],
      ["Unallocated (recorded)", result.unallocated],
      ["Conservation: fee + allocated + unallocated = supply", conserved ? "holds" : "DOES NOT HOLD"]
    ].forEach(function (pair) {
      var dt = document.createElement("dt");
      dt.textContent = pair[0];
      var dd = document.createElement("dd");
      dd.textContent = pair[1].toString();
      totals.appendChild(dt);
      totals.appendChild(dd);
    });
  }

  function start() {
    ["supply", "fee_bps", "participant_cap", "max_participants", "requests"].forEach(function (id) {
      document.getElementById(id).addEventListener("input", render);
    });
    Array.prototype.forEach.call(document.querySelectorAll("button[data-preset]"), function (b) {
      b.addEventListener("click", function () {
        var p = PRESETS[b.getAttribute("data-preset")];
        Object.keys(p).forEach(function (k) { document.getElementById(k).value = p[k]; });
        render();
      });
    });
    render();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
  }
  if (typeof module !== "undefined" && module.exports) { module.exports = { allocate: allocate }; }
}());
