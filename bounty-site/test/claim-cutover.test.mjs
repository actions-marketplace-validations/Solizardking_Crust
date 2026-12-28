// Claim-cutover states for the #604 design. Local only: fictional GitHub accounts and
// fictional addresses, a fake GitHub, and a temporary claims folder. No production calls.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createServer, createBoard, claimsCutover } from "../server.mjs";
import { createClaims } from "../claims.mjs";


// Fake GitHub for star and fork checks (same shape as the claims tests).
function fakeGithub(url, opt, gh, who) {
  const u = new URL(url);
  if (u.pathname === "/user/starred/Solizardking/Crust") return new Response(null, { status: gh.starred === false ? 404 : 204 });
  if (u.pathname.startsWith("/users/")) return Response.json(gh.starred === false ? [] : [{ full_name: "Solizardking/Crust" }]);
  if (/^\/repos\/[^/]+\/Crust$/.test(u.pathname) && !u.pathname.startsWith("/repos/Solizardking/")) {
    return gh.forked === false ? Response.json({ message: "Not Found" }, { status: 404 }) : Response.json({ fork: true, parent: { full_name: "Solizardking/Crust" } });
  }
  if (u.pathname === "/repos/Solizardking/Crust/forks") return Response.json([]);
  throw new Error("unexpected GitHub call " + url);
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LEDGER = path.join(HERE, "..", "data", "ledger.json");

// Fictional 32-byte base58 strings (not anyone's wallet).
const FICTIONAL_ADDRESS = "Fict1111111111111111111111111111111111111111";
const FICTIONAL_OTHER = "Fict2222222222222222222222222222222222222222";
const OWNER = 900001, LEGACY = 900002, PROSPECTIVE = 900003, STRANGER = 900004, NOT_STARRED = 900005;

function slot(id, status, contributor_id, extra = {}) {
  return { slot_id: id, issue: 1, title: "Fictional " + id, status, contributor: "fictional-" + contributor_id,
    contributor_id, reward_sol: 0.25, reward_label: "0.25 SOL", ...extra };
}

// 64 accepted fictional slots, like the live board count, all belonging to nobody in these tests.
const filler = (n, status = "accepted") => Array.from({ length: n }, (_, i) => slot("filler-" + status + "-" + i, status, 800000 + i));

async function start(t, { slots, configured = true, gh = {}, source = "github:fictional@main", allowed = [LEGACY, PROSPECTIVE, NOT_STARRED, STRANGER] } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "cutover-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const board = { state: { ledger: { slots }, source }, ensure: async () => {}, refresh: async () => {}, listeners: new Set() };
  const env = configured ? { CLAIMS_DIR: dir, CLAIMS_KEY: "cd".repeat(32), CLAIMS_OWNER_ID: String(OWNER),
    CLAIMS_ALLOWED_CONTRIBUTOR_IDS: allowed.join(","), GITHUB_CLIENT_ID: "cid", GITHUB_CLIENT_SECRET: "sec", SITE_URL: "http://127.0.0.1:1" } : {};
  let who = null;
  const github = async (url, opt) => {
    if (url.endsWith("/access_token")) return Response.json({ access_token: "tok-fictional" });
    if (url === "https://api.github.com/user") return Response.json({ id: who, login: "fictional" + who });
    const perUser = gh[who] || gh;
    return fakeGithub(url, opt, perUser, who);
  };
  const claims = createClaims({ board, env, fetch: github });
  const server = createServer({ board, claims });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => new Promise((r) => server.close(r)));
  const base = "http://127.0.0.1:" + server.address().port;
  const go = (p, o = {}) => fetch(base + p, { redirect: "manual", ...o });
  async function signIn(id) {
    who = id;
    const l = await go("/auth/login");
    if (l.status !== 302) return { status: l.status, cookie: "" };
    const cookie = l.headers.get("set-cookie").split(";")[0];
    const q = new URL(l.headers.get("location")).searchParams;
    const cb = await go("/auth/callback?code=good&state=" + q.get("state"), { headers: { cookie } });
    const session = cb.headers.getSetCookie().find((c) => c.startsWith("session="));
    return { status: cb.status, cookie: session ? session.split(";")[0] : "" };
  }
  const post = (p, cookie, body) =>
    go(p, { method: "POST", headers: { cookie, origin: env.SITE_URL || "http://127.0.0.1:1", "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const review = async () => {
    const owner = (await signIn(OWNER)).cookie;
    return (await go("/api/review/claims", { headers: { cookie: owner } })).json();
  };
  return { go, post, signIn, review, claims, dir };
}

const good = { address: FICTIONAL_ADDRESS, address_again: FICTIONAL_ADDRESS, asset: "SOL", email: "", public_receipt: false };

function boardSlots() {
  return [
    ...filler(60),
    slot("legacy-optional", "accepted", LEGACY, { claim_require_star_and_fork: false }),
    slot("prospective-required", "accepted", PROSPECTIVE, { claim_require_star_and_fork: true }),
    slot("prospective-unstarred", "accepted", NOT_STARRED, { claim_require_star_and_fork: true }),
    slot("still-active", "active", STRANGER),
  ];
}

test("cutover rule: claims_open needs the form AND 100 accepted; form availability is reported separately", () => {
  const at64 = claimsCutover(filler(64), true);
  assert.equal(at64.claim_form_available, true);
  assert.equal(at64.accepted_for_cutover, 64);
  assert.equal(at64.universal_claims_open, false);
  assert.equal(at64.claims_open, false);
  assert.equal(claimsCutover(filler(99), true).claims_open, false);
  assert.equal(claimsCutover([...filler(99), slot("p", "paid", 1)], true).claims_open, false); // owner has not opened
  assert.equal(claimsCutover(filler(100), true).claims_open, false);
  assert.equal(claimsCutover(filler(100), true, true).claims_open, true);
  const noForm = claimsCutover(filler(100), false, true);
  assert.equal(noForm.claim_form_available, false);
  assert.equal(noForm.claims_open, false);
});

test("bundled ledger: server matches ledger accepted count, payout channel is the automated claim form, original deadline kept", async (t) => {
  const ledger = JSON.parse(fs.readFileSync(LEDGER, "utf8"));
  const expectedAccepted = ledger.slots.filter((s) => s.status === "accepted").length;
  const expectedForCutover = ledger.slots.filter((s) => s.status === "accepted" || s.status === "paid").length;
  // Floor counts accepted + paid, matching the cutover rule, so paying out accepted slots never fails this test.
  assert.ok(expectedForCutover >= 66, `expected at least 66 accepted or paid slots, got ${expectedForCutover}`);
  assert.equal(ledger.payout_deadline, "2026-12-30");
  assert.match(ledger.payout_channel, /^https:\/\/crust\.trade\/claim/);
  assert.doesNotMatch(ledger.payout_channel, /DM @/);
  for (const s of ledger.slots) assert.doesNotMatch(s.note || "", /private DM|DM @/);
  const board = createBoard({ ledgerPath: LEDGER, remote: false, ttlMs: 60000 });
  const server = createServer({ board });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => new Promise((r) => server.close(r)));
  const j = await (await fetch("http://127.0.0.1:" + server.address().port + "/api/bounties")).json();
  assert.equal(j.totals.accepted_slots, expectedAccepted);
  assert.equal(j.claim_form_available, false); // claims not configured in this test process
  assert.equal(j.universal_claims_open, false);
  assert.equal(j.claims_open, false);
  assert.equal(j.universal_claims_threshold, 100);
  assert.equal(j.payout_deadline, "2026-12-30");
});

test("eligible: accepted fictional accounts can submit while the universal cutover is not reached", async (t) => {
  const s = await start(t, { slots: boardSlots(), gh: { [LEGACY]: { starred: false, forked: false }, [PROSPECTIVE]: { starred: true, forked: true } } });
  const api = await (await s.go("/api/bounties")).json();
  assert.equal(api.claim_form_available, true);
  assert.equal(api.accepted_for_cutover, 63);
  assert.equal(api.claims_open, false); // form available, but not universally open

  // Legacy slot whose original terms made stars and forks optional: eligible without them.
  const legacy = (await s.signIn(LEGACY)).cookie;
  const me = await (await s.go("/api/claims/me", { headers: { cookie: legacy } })).json();
  assert.equal(me.universal_claims_open, false);
  assert.equal(me.claim_form_available, true);
  const mine = me.slots.find((x) => x.slot_id === "legacy-optional");
  assert.equal(mine.requires_repo_support, false);
  assert.equal(mine.star_terms, "optional_under_original_slot_terms");
  const r1 = await s.post("/api/claims/legacy-optional", legacy, good);
  assert.equal(r1.status, 200);
  assert.equal((await r1.json()).claim.status, "submitted");

  // Prospective slot whose published terms require star and fork: eligible once both are present.
  const prospective = (await s.signIn(PROSPECTIVE)).cookie;
  const me2 = await (await s.go("/api/claims/me", { headers: { cookie: prospective } })).json();
  assert.equal(me2.slots.find((x) => x.slot_id === "prospective-required").star_terms, "required_by_published_slot_terms");
  assert.equal((await s.post("/api/claims/prospective-required", prospective, good)).status, 200);
});

test("rejected: not accepted, not the accepted account, or missing a required prospective star/fork", async (t) => {
  const s = await start(t, { slots: boardSlots(), gh: { [NOT_STARRED]: { starred: false, forked: true } } });
  const stranger = (await s.signIn(STRANGER)).cookie;
  assert.equal((await s.post("/api/claims/legacy-optional", stranger, good)).status, 403);
  assert.equal((await s.post("/api/claims/still-active", stranger, good)).status, 409); // own slot, but not accepted
  assert.equal((await s.post("/api/claims/legacy-optional", "", good)).status, 401);
  const unstarred = (await s.signIn(NOT_STARRED)).cookie;
  const r = await s.post("/api/claims/prospective-unstarred", unstarred, good);
  assert.equal(r.status, 403);
  assert.match((await r.json()).error, /star/);
  const bad = await s.post("/api/claims/legacy-optional", (await s.signIn(LEGACY)).cookie, { ...good, address: "not-an-address", address_again: "not-an-address" });
  assert.equal(bad.status, 400);
  assert.equal((await s.review()).claims.length, 0);
});

test("duplicate: a second submission for the same slot and account is refused and does not overwrite", async (t) => {
  const s = await start(t, { slots: boardSlots() });
  const legacy = (await s.signIn(LEGACY)).cookie;
  assert.equal((await s.post("/api/claims/legacy-optional", legacy, good)).status, 200);
  const before = fs.readFileSync(path.join(s.dir, "claims.enc"), "utf8");
  const again = await s.post("/api/claims/legacy-optional", legacy, { ...good, address: FICTIONAL_OTHER, address_again: FICTIONAL_OTHER, asset: "USDC" });
  assert.equal(again.status, 409);
  assert.match((await again.json()).error, /already submitted/);
  const same = await s.post("/api/claims/legacy-optional", legacy, good);
  assert.equal(same.status, 409);
  assert.equal(fs.readFileSync(path.join(s.dir, "claims.enc"), "utf8"), before);
  const stored = (await s.review()).claims;
  assert.equal(stored.length, 1);
  assert.equal(stored[0].address, FICTIONAL_ADDRESS);
  assert.equal(stored[0].asset, "SOL");
});

test("unavailable: claim form not configured, or ledger not loadable from GitHub", async (t) => {
  const off = await start(t, { slots: boardSlots(), configured: false });
  assert.equal(off.claims.open, false);
  assert.deepEqual(await (await off.go("/api/claims/me")).json(), { open: false });
  assert.equal((await off.go("/auth/login")).status, 503);
  const api = await (await off.go("/api/bounties")).json();
  assert.equal(api.claim_form_available, false);
  assert.equal(api.claims_open, false);

  const stale = await start(t, { slots: boardSlots(), source: "local:bundled" });
  const legacy = (await stale.signIn(LEGACY)).cookie;
  assert.equal((await stale.post("/api/claims/legacy-optional", legacy, good)).status, 503);
});


test("owner closed and cohort restrictions preserve accepted work", async (t) => {
 const s = await start(t, {slots: boardSlots(), allowed: []});
 const legacy=(await s.signIn(LEGACY)).cookie;
 const me=await (await s.go("/api/claims/me",{headers:{cookie:legacy}})).json();
 assert.equal(me.slots.find(x=>x.slot_id==="legacy-optional").claim_window_open,false);
 assert.equal((await s.post("/api/claims/legacy-optional",legacy,good)).status,409);
 assert.equal((await s.review()).claims.length,0);
});
