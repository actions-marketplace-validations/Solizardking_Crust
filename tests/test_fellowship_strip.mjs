// Fellowship strip state tests. Run: node --test tests/test_fellowship_strip.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
require("../site/clawd.js");
const { summarizeBoard } = globalThis.CrustFellowship;
const ledger = JSON.parse(readFileSync(new URL("../bounties/ledger.json", import.meta.url), "utf8"));

const NOW = Date.parse("2026-12-26T07:00:00Z");
function board(overrides = {}) {
  const slots = [];
  const plan = { open: 4, active: 37, accepted: 70, paid: 0 };
  let n = 0;
  for (const [status, count] of Object.entries(plan)) {
    for (let i = 0; i < count; i++) slots.push({ slot_id: "S-" + (++n), title: "Slot " + n, status, reward_label: n % 2 ? "0.25 SOL" : "0.25 SOL (or USDC equivalent)", issue_url: "https://github.com/Solizardking/Crust/issues/" + (600 + n) });
  }
  return { live: true, as_of: "2026-12-26T06:31:48.962Z", slots, counts: { ...plan }, ...overrides };
}

test("fresh: live board with a recent timestamp", () => {
  const s = summarizeBoard(board(), NOW);
  assert.equal(s.state, "fresh");
  assert.deepEqual(s.counts, { open: 4, active: 37, accepted: 70, paid: 0 });
  assert.equal(s.funded, 111);
  assert.equal(s.sol, 27.75);
  assert.equal(s.open.length, 4);
  assert.deepEqual(s.milestone, { accepted: 70, target: 100, reached: false });
});

test("fresh counts match the committed canonical ledger", () => {
  const tally = { open: 0, active: 0, accepted: 0, paid: 0 };
  for (const slot of ledger.slots) tally[slot.status]++;
  const sol = Math.round(ledger.slots.reduce((a, s) => a + s.reward_sol, 0) * 100) / 100;
  const s = summarizeBoard(board({ slots: ledger.slots.map((x) => ({ slot_id: x.slot_id, title: x.title, status: x.status, reward_label: x.reward_label, issue_url: "https://github.com/Solizardking/Crust/issues/1" })), counts: tally }), NOW);
  assert.equal(s.state, "fresh");
  assert.deepEqual(s.counts, tally);
  assert.equal(s.funded, ledger.slots.length);
  assert.equal(s.sol, sol);
});

test("stale: live flag set but refresh older than 24 hours", () => {
  const s = summarizeBoard(board({ as_of: "2026-12-24T06:00:00Z" }), NOW);
  assert.equal(s.state, "stale");
  assert.equal(s.funded, 111);
});

test("stale: live flag set but refresh time missing", () => {
  const s = summarizeBoard(board({ as_of: "" }), NOW);
  assert.equal(s.state, "stale");
});

test("offline fallback: server reports the last-deploy ledger (live: false)", () => {
  const s = summarizeBoard(board({ live: false }), NOW);
  assert.equal(s.state, "snapshot");
  assert.equal(s.counts.accepted, 70);
});

test("missing live flag is treated as a snapshot, not fresh", () => {
  const b = board(); delete b.live;
  assert.equal(summarizeBoard(b, NOW).state, "snapshot");
});

test("malformed JSON payload shapes are invalid", () => {
  for (const bad of [null, undefined, "text", 42, [], {}, { slots: "nope" }]) {
    assert.equal(summarizeBoard(bad, NOW).state, "invalid");
  }
  assert.throws(() => JSON.parse("{not json"));
});

test("missing status on a slot is invalid, never counted as open", () => {
  const b = board();
  delete b.slots[0].status;
  const s = summarizeBoard(b, NOW);
  assert.equal(s.state, "invalid");
  assert.equal(s.counts, null);
  const c = board();
  c.slots[1].status = "conditional";
  assert.equal(summarizeBoard(c, NOW).state, "invalid");
});

test("count-sum validation: reported counts must match slot statuses", () => {
  const b = board({ counts: { open: 5, active: 37, accepted: 70, paid: 0 } });
  const s = summarizeBoard(b, NOW);
  assert.equal(s.state, "invalid");
  assert.ok(s.problems.some((p) => p.startsWith("count mismatch")));
  const m = board(); delete m.counts.paid;
  assert.equal(summarizeBoard(m, NOW).state, "invalid");
});

test("count-sum validation: derived statuses always sum to funded slots", () => {
  const s = summarizeBoard(board(), NOW);
  const c = s.counts;
  assert.equal(c.open + c.active + c.accepted + c.paid, s.funded);
});

test("duplicate slot ids are invalid", () => {
  const b = board();
  b.slots[1].slot_id = b.slots[0].slot_id;
  assert.equal(summarizeBoard(b, NOW).state, "invalid");
});

test("only open slots become cards, and unsafe issue links are dropped", () => {
  const b = board();
  b.slots[0].issue_url = "javascript:alert(1)";
  const s = summarizeBoard(b, NOW);
  assert.ok(s.open.every((x) => x.slot_id));
  assert.equal(s.open[0].issue_url, "");
  assert.equal(s.open.length, 4);
});

test("milestone reaching 100 does not change paid or claim state", () => {
  const b = board();
  for (const s of b.slots) if (s.status === "active") s.status = "accepted";
  b.counts = { open: 4, active: 0, accepted: 107, paid: 0 };
  const s = summarizeBoard(b, NOW);
  assert.equal(s.milestone.reached, true);
  assert.equal(s.counts.paid, 0);
});

test("unknown reward label leaves SOL committed unavailable instead of guessing", () => {
  const b = board();
  b.slots[3].reward_label = "TBD";
  assert.equal(summarizeBoard(b, NOW).sol, null);
});

test("homepage keeps one bounty pipeline and the fellowship markup", () => {
  const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
  const js = readFileSync(new URL("../site/clawd.js", import.meta.url), "utf8") + readFileSync(new URL("../site/home.js", import.meta.url), "utf8");
  assert.equal((js.match(/api\("\/api\/site\/bounties"\)/g) || []).length, 1);
  assert.ok(!/bounty\.crust\.trade\/api/.test(js));
  for (const id of ["slots", "slots-count", "fellow-fresh", "m-funded", "m-accepted", "m-active", "m-open", "m-paid", "m-sol", "fellow-milestone", "fellow-observed"]) {
    assert.equal((html.match(new RegExp(' id="' + id + '"', "g")) || []).length, 1, id);
  }
  const ids = [...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
  assert.equal(new Set(ids).size, ids.length, "duplicate ids");
  const anchors = [...html.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]);
  for (const a of anchors) assert.ok(ids.includes(a), "broken anchor #" + a);
  assert.ok(html.includes("Read https://crust.trade/SKILL.md and https://crust.trade/bounty.md. Connect to https://crust.trade/mcp if supported. Help me select one suitable open bounty or build my first checked Crust program. Ask before installing software or using my GitHub identity to post. Wait for maintainer activation before starting paid work."));
  assert.ok(!/Download the Crust Bot/.test(html));
});
