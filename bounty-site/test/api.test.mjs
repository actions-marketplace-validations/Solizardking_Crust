import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createServer, createBoard, computeTotals } from "../server.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LEDGER = path.join(HERE, "..", "data", "ledger.json");
let server, base, board;

before(async () => {
  // Remote disabled: serve the bundled ledger copy only, no network.
  board = createBoard({ ledgerPath: LEDGER, remote: false, ttlMs: 60000 });
  server = createServer({ board, refreshLimit: 3 });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  base = "http://127.0.0.1:" + server.address().port;
});
after(() => new Promise((r) => server.close(r)));

test("computeTotals splits the pool by status", () => {
  const t = computeTotals([
    { status: "open", reward_sol: 0.25 },
    { status: "active", reward_sol: 0.25 },
    { status: "accepted", reward_sol: 0.25 },
    { status: "paid", reward_sol: 0.25 },
  ]);
  assert.equal(t.total_sol, 1);
  assert.equal(t.available_sol, 0.25);
  assert.equal(t.paid_sol, 0.25);
  assert.equal(t.committed_unpaid_sol, 0.75);
});

test("GET /api/health", async () => {
  const r = await fetch(base + "/api/health");
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.status, "ok");
  assert.ok(j.last_sync);
  assert.match(j.source, /^local:/);
  assert.ok(j.slots >= 12);
});

test("GET /api/bounties returns totals and every slot", async () => {
  const r = await fetch(base + "/api/bounties");
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.slots.length, j.totals.slots);
  assert.ok(j.totals.slots >= 12);
  const sum = j.totals.open_sol + j.totals.active_sol + j.totals.accepted_sol + j.totals.paid_sol;
  assert.ok(Math.abs(sum - j.totals.total_sol) < 1e-9);
  for (const s of j.slots) {
    assert.ok(s.slot_id && s.issue && s.status);
    if (s.issue_repo && s.issue_repo !== "Solizardking/Crust") {
      assert.equal(s.issue_url, "https://github.com/" + s.issue_repo + "/issues/" + s.issue);
    } else {
      assert.match(s.issue_url, /^https:\/\/github\.com\/Solizardking\/Crust\/issues\/\d+$/);
    }
  }
});

test("GET /api/bounties filters by status and issue", async () => {
  for (const st of ["open", "active", "accepted", "paid"]) {
    const j = await (await fetch(base + "/api/bounties?status=" + st)).json();
    assert.ok(j.slots.every((s) => s.status === st), st);
    assert.equal(j.slots.length, j.totals[st + "_slots"]);
  }
  const j = await (await fetch(base + "/api/bounties?issue=235")).json();
  assert.equal(j.slots.length, 3);
  assert.ok(j.slots.every((s) => s.issue === 235));
  const both = await (await fetch(base + "/api/bounties?issue=235&status=accepted")).json();
  assert.equal(both.slots.length, 3);
  assert.equal((await fetch(base + "/api/bounties?status=bogus")).status, 400);
  assert.equal((await fetch(base + "/api/bounties?issue=abc")).status, 400);
});

test("GET /api/bounties/:slotId", async () => {
  const r = await fetch(base + "/api/bounties/crust-250-t2?comments=0");
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.slot.slot_id, "crust-250-t2");
  assert.equal(j.slot.issue, 250);
  assert.equal(j.slot.contributor, "chenyiheng162-byte");
  assert.equal((await fetch(base + "/api/bounties/does-not-exist?comments=0")).status, 404);
});

test("GET /api/events streams SSE hello", async () => {
  const ctrl = new AbortController();
  const r = await fetch(base + "/api/events", { signal: ctrl.signal });
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /text\/event-stream/);
  const reader = r.body.getReader();
  const { value } = await reader.read();
  const text = new TextDecoder().decode(value);
  assert.match(text, /event: hello/);
  assert.match(text, /"totals"/);
  ctrl.abort();
});

test("SSE pushes an update event when the board changes", async () => {
  const ctrl = new AbortController();
  const r = await fetch(base + "/api/events", { signal: ctrl.signal });
  const reader = r.body.getReader();
  await reader.read(); // hello
  const before = board.state.ledger;
  const mutated = JSON.parse(JSON.stringify(before));
  mutated.slots[0].note = "changed for test";
  board.state.ledger = mutated;
  // publish through a refresh by swapping the local file is heavy; call refresh path via internals:
  const orig = board.refresh;
  // Simulate a changed publish by invoking refresh after pointing at mutated ledger through state hash compare.
  const changed = new Promise(async (resolve) => {
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value);
      if (buf.includes("event: update")) return resolve(buf);
    }
  });
  // trigger: temporarily make refresh see different content
  board.state.hash = "force-different";
  board.state.lastSync = null;
  await orig();
  const timeout = new Promise((_, rej) => setTimeout(() => rej(new Error("no update event")), 3000));
  const buf = await Promise.race([changed, timeout]);
  assert.match(buf, /event: update/);
  ctrl.abort();
});

test("POST /api/refresh is rate-limited", async () => {
  const codes = [];
  for (let i = 0; i < 5; i++) codes.push((await fetch(base + "/api/refresh", { method: "POST" })).status);
  assert.deepEqual(codes.slice(0, 3), [200, 200, 200]);
  assert.equal(codes[3], 429);
});

test("frontend and static assets", async () => {
  const r = await fetch(base + "/");
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /text\/html/);
  const html = await r.text();
  assert.match(html, /Available to earn/);
  assert.match(html, /How it works/);
  for (const p of ["/terminal", "/terminal/"]) {
    const r = await fetch(base + p, { redirect: "manual" });
    assert.deepEqual([r.status, r.headers.get("location")], [302, "https://crust.trade/terminal"]);
  }
  for (const p of ["/claim.css", "/styles.css", "/app.js", "/favicon.svg", "/crust-logomark.svg", "/fonts/inter.woff2"]) {
    assert.equal((await fetch(base + p)).status, 200, p);
  }
  assert.equal((await fetch(base + "/api/nope")).status, 404);
  assert.ok([403, 404].includes((await fetch(base + "/..%2fserver.mjs")).status));
});

test("remote failure preserves the last good board and labels it cached", async () => {
  let mode = "ok";
  const slot = { slot_id: "fresh-1", issue: 1, status: "open", reward_sol: 0.25 };
  const ledger = { slots: [slot], updated_at: "2026-12-25T17:50:00Z" };
  const live = createBoard({ ledgerPath: LEDGER, remote: true, fetch: async () => {
    if (mode === "fail") throw new Error("offline");
    return new Response(JSON.stringify(ledger), {status: 200});
  }});
  await live.refresh();
  assert.match(live.state.source, /^github:/);
  const last = live.state.lastRemoteSync;
  mode = "fail";
  await live.refresh();
  assert.match(live.state.source, /^cached:github:/);
  assert.deepEqual(live.state.ledger, ledger);
  assert.equal(live.state.lastRemoteSync, last);
  assert.ok(live.state.lastError);
  mode = "ok";
  await live.refresh();
  assert.match(live.state.source, /^github:/);
  assert.equal(live.state.lastError, null);
});
