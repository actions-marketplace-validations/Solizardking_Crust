import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf8");

test("board and claim pages state the preserved Dec 30 / Dec 31 commitments and the 100-accepted universal gate", () => {
  const app = read("../public/app.js");
  assert.doesNotMatch(app, /"Payout deadline " \+ d\.payout_deadline/);
  assert.match(app, /original 2026-12-30/);
  assert.match(app, /commitments preserved on their original schedule/);
  assert.match(app, /universal claims at crust\.trade\/claim require owner approval/);
  for (const page of ["../public/claim.html", "../public/index.html", "../public/contribute.html"]) {
    const html = read(page);
    assert.match(html, /original 2026-12-30 or 2026-12-31 payout deadline keep/, page);
    assert.doesNotMatch(html, /nothing is paid/, page);
  }
  assert.match(read("../public/claim.html"), /100 accepted bounties/);
});

test("ledger keeps the original global payout_deadline field and per-slot deadlines", () => {
  const ledger = JSON.parse(read("../data/ledger.json"));
  assert.equal(ledger.payout_deadline, "2026-12-30");
  const accepted = ledger.slots.filter((s) => s.status === "accepted");
  assert.ok(accepted.some((s) => s.deadline === "2026-12-30"));
  assert.ok(accepted.some((s) => s.deadline === "2026-12-31"));
});

test("payout cohorts honor an explicit payout_due over a later deadline (Codex P2 on #719)", () => {
  const app = read("../public/app.js");
  const solSrc = app.match(/function sol\(x\) \{[^\n]*\}/)[0];
  const start = app.indexOf("function payoutSchedule(d)");
  const end = app.indexOf("\n  function render()", start);
  assert.ok(start > 0 && end > start);
  const payoutSchedule = new Function(solSrc + "\n" + app.slice(start, end) + "\nreturn payoutSchedule;")();
  const synthetic = payoutSchedule({ slots: [
    { status: "accepted", reward_sol: 0.25, deadline: "2026-12-30" },
    { status: "accepted", reward_sol: 0.25, deadline: "2026-12-31" },
    { status: "accepted", reward_sol: 0.25, deadline: "2027-01-06", payout_due: "2026-12-30" },
    { status: "accepted", reward_sol: 0.25, deadline: "2027-01-06" },
    { status: "active", reward_sol: 0.25, deadline: "2027-01-06", payout_due: "2026-12-30" },
  ] });
  assert.match(synthetic, /original 2026-12-30 \(2 accepted, 0\.50 SOL\)/);
  assert.match(synthetic, /2026-12-31 \(1 accepted, 0\.25 SOL\)/);

  const ledger = JSON.parse(read("../data/ledger.json"));
  const accepted = ledger.slots.filter((s) => s.status === "accepted");
  const date = (s) => s.payout_due || s.deadline;
  const early = accepted.filter((s) => date(s) === "2026-12-30");
  // crust-svm-2 keeps the 2026-12-30 payout date stated when it was activated.
  assert.ok(early.some((s) => s.slot_id === "crust-svm-2"));
  // The owner set crust-305-2 to its 2027-01-06 deadline on 2026-12-28.
  assert.equal(date(accepted.find((s) => s.slot_id === "crust-305-2")), "2027-01-06");
  const sum = (rows) => rows.reduce((n, s) => n + (Number(s.reward_sol) || 0), 0).toFixed(2);
  const live = payoutSchedule({ slots: ledger.slots });
  assert.ok(live.includes("original 2026-12-30 (" + early.length + " accepted, " + sum(early) + " SOL)"), live);
});
