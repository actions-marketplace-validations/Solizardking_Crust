import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createServer } from "../server.mjs";
import { createClaims, checkAddress, shareText, shareUrl } from "../claims.mjs";
import vm from "node:vm";

// Fake GitHub for the star and fork checks. gh: { starred, forked, starStatus, forkStatus, renamedFork, calls }
export function fakeGithub(url, opt, gh, who) {
  (gh.calls ||= []).push(url);
  const u = new URL(url);
  if (u.pathname === "/user/starred/Solizardking/Crust") {
    if (gh.starStatus) return new Response(null, { status: gh.starStatus });
    return new Response(null, { status: gh.starred === false ? 404 : 204 });
  }
  if (u.pathname.startsWith("/users/")) {
    const starred = gh.publicStarred ?? gh.starred !== false;
    return Response.json(starred ? [{ full_name: "other/repo" }, { full_name: "Solizardking/Crust" }] : [{ full_name: "other/repo" }]);
  }
  if (/^\/repos\/[^/]+\/Crust$/.test(u.pathname) && !u.pathname.startsWith("/repos/Solizardking/")) {
    if (gh.renamedFork || gh.forked === false) return Response.json({ message: "Not Found" }, { status: 404 });
    if (gh.sameNameNotFork) return Response.json({ fork: false });
    return Response.json({ fork: true, parent: { full_name: "solizardking/crust" } });
  }
  if (u.pathname === "/repos/Solizardking/Crust/forks") {
    return Response.json(gh.renamedFork && gh.forked !== false ? [{ owner: { id: 99 } }, { owner: { id: who } }] : [{ owner: { id: 99 } }]);
  }
  throw new Error("unexpected GitHub call " + url);
}

// Public, well-known addresses. No real claimant data.
const WALLET = "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"; // devnet USDC mint, an ordinary key
const OTHER = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v";
const OWNER = 1, WINNER = 2, STRANGER = 3;

function slot(id, status, contributor_id) {
  return { slot_id: id, issue: 9, title: "T " + id, status, contributor: "winner", contributor_id, reward_sol: 0.25, reward_label: "0.25 SOL" };
}

async function start(t, { slots, dir, time, source = "github:x@main", gh = {} } = {}) {
  dir ||= fs.mkdtempSync(path.join(os.tmpdir(), "claims-"));
  slots ||= [slot("a", "accepted", WINNER), slot("b", "active", WINNER), slot("c", "accepted", undefined)];
  const board = { state: { ledger: { slots }, source }, ensure: async () => {}, refresh: async () => {}, listeners: new Set() };
  const env = { CLAIMS_DIR: dir, CLAIMS_KEY: "ab".repeat(32), CLAIMS_OWNER_ID: String(OWNER), GITHUB_CLIENT_ID: "cid", GITHUB_CLIENT_SECRET: "sec",
    CLAIMS_ALLOWED_CONTRIBUTOR_IDS: String(WINNER), CLAIMS_EMAIL: "claims@example.com", SITE_URL: "http://127.0.0.1:1" };
  let who = null;
  const github = async (url, opt) => {
    if (url.endsWith("/access_token")) {
      const b = JSON.parse(opt.body);
      assert.ok(b.code_verifier && b.client_secret === "sec");
      return Response.json(b.code === "good" ? { access_token: "tok-secret" } : { error: "bad" });
    }
    if (!new URL(url).pathname.startsWith("/users/")) assert.equal(opt.headers.Authorization, "Bearer tok-secret");
    else assert.equal(opt.headers.Authorization, undefined);
    if (url === "https://api.github.com/user") return Response.json({ id: who, login: "user" + who });
    return fakeGithub(url, opt, gh, who);
  };
  const clock = time || { now: Date.now() };
  const claims = createClaims({ board, env, fetch: github, now: () => clock.now });
  const server = createServer({ board, claims });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  const go = (p, o = {}) => fetch(base + p, { redirect: "manual", ...o });
  async function signIn(id, { code = "good", state } = {}) {
    who = id;
    const l = await go("/auth/login");
    const cookie = l.headers.get("set-cookie").split(";")[0];
    const q = new URL(l.headers.get("location")).searchParams;
    assert.equal(q.get("scope"), null);
    const cb = await go("/auth/callback?code=" + code + "&state=" + (state || q.get("state")), { headers: { cookie } });
    const session = cb.headers.getSetCookie().find((c) => c.startsWith("session="));
    return { cookie: session && session.split(";")[0], cb };
  }
  const post = (p, cookie, body, origin = env.SITE_URL) =>
    go(p, { method: "POST", headers: { cookie, origin, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  return { go, post, signIn, dir, slots, clock, board, claims, env };
}
const good = { address: WALLET, address_again: WALLET, asset: "SOL", email: "", public_receipt: false };

test("claims stay closed when nothing is configured", async (t) => {
  const board = { state: { ledger: { slots: [] } }, ensure: async () => {}, listeners: new Set() };
  const server = createServer({ board, claims: createClaims({ board, env: {} }) });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  assert.deepEqual(await (await fetch(base + "/api/claims/me")).json(), { open: false });
  assert.equal((await fetch(base + "/auth/login")).status, 503);
  assert.equal((await fetch(base + "/api/review/claims")).status, 404);
  assert.match(await (await fetch(base + "/claim")).text(), /claim\.js/);
});

test("sign-in needs a matching state and a good code", async (t) => {
  const s = await start(t);
  assert.equal((await s.signIn(WINNER, { state: "forged" })).cookie, undefined);
  assert.equal((await s.signIn(WINNER, { code: "bad" })).cookie, undefined);
  assert.equal((await s.go("/auth/callback?code=good&state=x")).headers.get("location"), "/claim?error=signin");
  const { cookie, cb } = await s.signIn(WINNER);
  assert.match(cb.headers.getSetCookie().join("\n"), /session=.*HttpOnly; SameSite=Lax/);
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie } })).json()).user.login, "user2");
  const forged = cookie.slice(0, -4) + "AAAA";
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie: forged } })).json()).user, null);
  s.clock.now += 3600001;
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie } })).json()).user, null);
});

test("only the accepted account can claim, and only an accepted slot", async (t) => {
  const s = await start(t);
  const winner = (await s.signIn(WINNER)).cookie, stranger = (await s.signIn(STRANGER)).cookie, owner = (await s.signIn(OWNER)).cookie;
  assert.equal((await s.post("/api/claims/a", "", good)).status, 401);
  assert.equal((await s.post("/api/claims/a", stranger, good)).status, 403);
  assert.equal((await s.post("/api/claims/a", owner, good)).status, 403);
  assert.equal((await s.post("/api/claims/c", winner, good)).status, 403); // no contributor_id
  assert.equal((await s.post("/api/claims/none", winner, good)).status, 403);
  assert.equal((await s.post("/api/claims/b", winner, good)).status, 409); // active, not accepted
  assert.equal((await s.post("/api/claims/a", winner, good, "https://evil.example")).status, 403);
  assert.equal((await s.post("/api/claims/a", winner, good)).status, 200);
  const me = await (await s.go("/api/claims/me", { headers: { cookie: stranger } })).json();
  assert.deepEqual(me.slots, []);
  assert.equal(me.contact_email, null);
});

test("bad claims are refused", async (t) => {
  const s = await start(t);
  const { cookie } = await s.signIn(WINNER);
  for (const bad of [{ address: "0xabc", address_again: "0xabc" }, { address_again: OTHER }, { asset: "BTC" }, { email: "nope" },
    { public_receipt: "yes" }, { address: "1".repeat(32), address_again: "1".repeat(32) }, { address: WALLET + "x".repeat(5000) }]) {
    assert.ok([400, 413].includes((await s.post("/api/claims/a", cookie, { ...good, ...bad })).status), JSON.stringify(bad).slice(0, 80));
  }
  assert.equal(checkAddress(WALLET).ordinary_wallet, true);
  // The associated token program's address is a program ID; this one is off the curve (a program-derived address).
  assert.equal(checkAddress("5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1").ordinary_wallet, false);
});

test("only the owner reviews, and an approved address is locked", async (t) => {
  const s = await start(t);
  const winner = (await s.signIn(WINNER)).cookie, owner = (await s.signIn(OWNER)).cookie;
  await s.post("/api/claims/a", winner, { ...good, email: "w@example.com" });
  assert.equal((await s.go("/api/review/claims", { headers: { cookie: winner } })).status, 403);
  assert.equal((await s.go("/api/review/claims")).status, 401);
  const list = async () => (await (await s.go("/api/review/claims", { headers: { cookie: owner } })).json());
  const seen = (await list()).claims[0];
  assert.equal(seen.address, WALLET);
  assert.equal((await list()).waiting[0].can_claim, false);
  assert.equal((await s.post("/api/review/claims/a", winner, { action: "approve", digest: seen.digest })).status, 403);
  // A second submission while the claim waits for review is a duplicate: refused, nothing overwritten.
  assert.equal((await s.post("/api/claims/a", winner, { ...good, address: OTHER, address_again: OTHER })).status, 409);
  assert.equal((await list()).claims[0].address, WALLET);
  // The winner can change the address only after the maintainer reopens the claim.
  assert.equal((await s.post("/api/review/claims/a", owner, { action: "reopen", digest: seen.digest })).status, 200);
  assert.equal((await s.post("/api/claims/a", winner, { ...good, address: OTHER, address_again: OTHER })).status, 200);
  assert.equal((await s.post("/api/review/claims/a", owner, { action: "approve", digest: seen.digest })).status, 409);
  const now = (await list()).claims[0];
  assert.equal((await s.post("/api/review/claims/a", owner, { action: "approve", digest: now.digest })).status, 200);
  assert.equal((await s.post("/api/claims/a", winner, good)).status, 409);
  assert.equal((await s.post("/api/review/claims/a", owner, { action: "reopen", digest: now.digest })).status, 200);
  assert.equal((await s.post("/api/claims/a", winner, good)).status, 200);
});

test("the file is encrypted, survives a restart, and a damaged one is never replaced", async (t) => {
  const s = await start(t);
  const { cookie } = await s.signIn(WINNER);
  await s.post("/api/claims/a", cookie, { ...good, email: "w@example.com" });
  const file = path.join(s.dir, "claims.enc");
  const raw = fs.readFileSync(file, "utf8");
  for (const text of [WALLET, "w@example.com", "user2"]) {
    assert.ok(!raw.includes(text) && !Buffer.from(raw, "base64url").includes(text));
  }
  const again = await start(t, { dir: s.dir });
  const me = await (await again.go("/api/claims/me", { headers: { cookie } })).json();
  assert.equal(me.slots[0].claim.address, WALLET);
  const before = fs.readFileSync(file, "utf8"); // a restart writes the file again with a new nonce
  assert.throws(() => createClaims({ board: s.board, env: { ...s.env, CLAIMS_KEY: "cd".repeat(32) } }));
  assert.equal(fs.readFileSync(file, "utf8"), before);
});

test("nothing private is public, and paid claims are deleted after 30 days", async (t) => {
  const s = await start(t);
  const { cookie } = await s.signIn(WINNER);
  await s.post("/api/claims/a", cookie, { ...good, email: "w@example.com" });
  const open = await (await s.go("/api/bounties")).text();
  assert.ok(!open.includes(WALLET) && !open.includes("example.com"));
  Object.assign(s.slots[0], { status: "paid", paid_at: new Date(s.clock.now).toISOString() });
  const claim = async () => {
    await s.claims.purge();
    const c = (await s.signIn(WINNER)).cookie;
    return (await (await s.go("/api/claims/me", { headers: { cookie: c } })).json()).slots[0].claim;
  };
  s.clock.now += 29 * 86400000;
  assert.ok(await claim());
  s.clock.now += 2 * 86400000;
  assert.equal(await claim(), null);
});

test("a reassigned slot hides the old claim, and an old bundled ledger cannot be used", async (t) => {
  const s = await start(t);
  const { cookie } = await s.signIn(WINNER);
  await s.post("/api/claims/a", cookie, good);
  s.slots[0].contributor_id = STRANGER;
  const owner = (await s.signIn(OWNER)).cookie, next = (await s.signIn(STRANGER)).cookie;
  assert.equal((await (await s.go("/api/review/claims", { headers: { cookie: owner } })).json()).claims[0].payable, false);
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie: next } })).json()).slots[0].claim, null);
  s.board.state.source = "local:data/ledger.json";
  assert.equal((await s.post("/api/claims/a", next, good)).status, 503);
});

test("star and fork checks: both missing, star only, fork only, both present", async (t) => {
  for (const [starred, forked] of [[false, false], [true, false], [false, true], [true, true]]) {
    const s = await start(t, { gh: { starred, forked } });
    const { cookie } = await s.signIn(WINNER);
    const me = await (await s.go("/api/claims/me", { headers: { cookie } })).json();
    assert.deepEqual([me.github_checks.starred, me.github_checks.forked, me.github_checks.eligible], [starred, forked, starred && forked]);
    assert.ok(!Number.isNaN(Date.parse(me.github_checks.checked_at)));
    assert.ok(!JSON.stringify(me).includes("tok-secret"));
    const r = await s.post("/api/claims/a", cookie, good);
    if (starred && forked) assert.equal(r.status, 200);
    else {
      assert.equal(r.status, 403);
      const msg = (await r.json()).error;
      assert.match(msg, /Solizardking\/Crust/);
      assert.equal(/star/.test(msg), !starred);
      assert.equal(/fork/.test(msg), !forked);
    }
  }
});

test("a renamed fork is found in the fork list, and a same-name repo that is not a fork does not count", async (t) => {
  const s = await start(t, { gh: { renamedFork: true } });
  const { cookie } = await s.signIn(WINNER);
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie } })).json()).github_checks.forked, true);
  const s2 = await start(t, { gh: { sameNameNotFork: true } });
  const c2 = (await s2.signIn(WINNER)).cookie;
  assert.equal((await (await s2.go("/api/claims/me", { headers: { cookie: c2 } })).json()).github_checks.forked, false);
});

test("when the star endpoint refuses the token, the public starred list is used", async (t) => {
  const s = await start(t, { gh: { starStatus: 403, publicStarred: true } });
  const { cookie } = await s.signIn(WINNER);
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie } })).json()).github_checks.starred, true);
});

test("checks are cached briefly, and refresh=1 re-checks right away", async (t) => {
  const gh = { starred: false, forked: true };
  const s = await start(t, { gh });
  const { cookie } = await s.signIn(WINNER);
  const get = async (q = "") => (await (await s.go("/api/claims/me" + q, { headers: { cookie } })).json()).github_checks;
  assert.equal((await get()).starred, false);
  gh.starred = true;
  assert.equal((await get()).starred, false);
  assert.equal((await get("?refresh=1")).starred, true);
  // A cached refusal does not block a claim once the user has starred and forked.
  gh.starred = false;
  s.clock.now += 31000;
  await get();
  gh.starred = true;
  assert.equal((await s.post("/api/claims/a", cookie, good)).status, 200);
});

test("the session cookie holds the token encrypted and stays small", async (t) => {
  const s = await start(t);
  const { cookie } = await s.signIn(WINNER);
  assert.ok(!cookie.includes("tok-secret"));
  assert.ok(cookie.length < 1024, "cookie length " + cookie.length);
});

test("Share on X names the slots and reward, tags @crustlanguage, and never includes the address", async (t) => {
  const one = shareText([{ issue: 235, reward_sol: 0.25, address: WALLET }]);
  assert.equal(one, "Just claimed my @crustlanguage bounty on Crust (0.25 SOL — #235)! Verified Solana programs in Crust.\n\nhttps://bounty.crust.trade");
  const many = shareText([{ issue: 235, reward_sol: 0.25 }, { issue: 243, reward_sol: 0.25 }]);
  assert.match(many, /bounties on Crust \(0\.5 SOL — #235, #243\)/);
  assert.ok(shareUrl([{ issue: 235, reward_sol: 0.25 }]).startsWith("https://x.com/intent/tweet?text="));

  const s = await start(t, { slots: [
    { slot_id: "a", issue: 235, title: "A", status: "accepted", contributor_id: WINNER, reward_sol: 0.25, reward_label: "0.25 SOL" },
    { slot_id: "d", issue: 243, title: "D", status: "accepted", contributor_id: WINNER, reward_sol: 0.25, reward_label: "0.25 SOL" }] });
  const { cookie } = await s.signIn(WINNER);
  assert.equal((await (await s.go("/api/claims/me", { headers: { cookie } })).json()).share_url, null);
  await s.post("/api/claims/a", cookie, { ...good, email: "w@example.com" });
  let me = await (await s.go("/api/claims/me", { headers: { cookie } })).json();
  let text = new URL(me.share_url).searchParams.get("text");
  assert.match(text, /@crustlanguage/);
  assert.match(text, /#235/);
  assert.ok(!text.includes(WALLET) && !me.share_url.includes(WALLET) && !text.includes("example.com"));
  await s.post("/api/claims/d", cookie, good);
  me = await (await s.go("/api/claims/me", { headers: { cookie } })).json();
  text = new URL(me.share_url).searchParams.get("text");
  assert.match(text, /#235, #243/);
  assert.ok(!text.includes(WALLET));
});

test("the claim page scripts have no inline handlers and link to X safely", async () => {
  const js = fs.readFileSync(new URL("../public/claim.js", import.meta.url), "utf8");
  const html = fs.readFileSync(new URL("../public/claim.html", import.meta.url), "utf8");
  assert.match(js, /Re-check GitHub/);
  assert.match(js, /\/api\/claims\/me\?refresh=1/);
  assert.match(js, /Share on X/);
  assert.match(js, /noopener noreferrer/);
  assert.ok(!/\son[a-z]+=/i.test(html));
  assert.ok(!/<script(?![^>]*src=)/i.test(html));
  new vm.Script(js);
});

test("original exempt slot retains claim eligibility and new slot keeps published star and fork terms", async (t) => {
  const s = await start(t, { slots: [
    { ...slot("legacy", "accepted", WINNER), claim_require_star_and_fork: false },
    slot("new", "accepted", WINNER),
    { ...slot("other", "accepted", STRANGER), claim_require_star_and_fork: false },
    { ...slot("active", "active", WINNER), claim_require_star_and_fork: false }
  ], gh: { starred: false, forked: false } });
  const { cookie } = await s.signIn(WINNER);
  const me = await (await s.go("/api/claims/me", { headers: { cookie } })).json();
  assert.equal(me.slots.find(x => x.slot_id === "legacy").requires_repo_support, false);
  assert.equal(me.slots.find(x => x.slot_id === "new").requires_repo_support, true);
  assert.equal((await s.post("/api/claims/legacy", cookie, good)).status, 200);
  assert.equal((await s.post("/api/claims/new", cookie, good)).status, 403);
  assert.equal((await s.post("/api/claims/other", cookie, good)).status, 403);
  assert.equal((await s.post("/api/claims/active", cookie, good)).status, 409);
});
