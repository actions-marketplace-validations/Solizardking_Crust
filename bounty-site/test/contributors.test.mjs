import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createClaims } from "../claims.mjs";
import { listContributors, renderBoardSvg } from "../contributors.mjs";
import { computeTotals, createBoard, createServer } from "../server.mjs";

const ROOT = new URL("../../", import.meta.url);
const read = (p) => JSON.parse(fs.readFileSync(new URL(p, ROOT), "utf8"));
const card = (slots, more = {}) => renderBoardSvg({ ledger: { slots, updated_at: "2026-12-24T19:38:00Z" }, totals: computeTotals(slots), lastSync: "2026-12-24T19:40:00Z", live: true, ...more });
const slot = (i, contributor, status = "active", more = {}) => ({ slot_id: "s" + i, issue: i, title: "T", status, contributor, reward_sol: 0.25, ...more });

async function listen(t, server) {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => server.close());
  return "http://127.0.0.1:" + server.address().port;
}

test("the card and the public directory name the same people with the same counts", () => {
  // Built here from today's ledger, because the committed directory can be a sync behind.
  const built = JSON.parse(execFileSync("python3", ["-c", "import json, build_contributors as b; print(json.dumps(b.build()))"], { cwd: fileURLToPath(new URL("scripts/", ROOT)) }));
  const count = (c) => c.bounties.reduce((n, b) => ({ ...n, [b.status]: (n[b.status] || 0) + 1 }), {});
  const directory = Object.fromEntries(built.contributors.filter((c) => c.bounties.length).map((c) => [c.github, count(c)]));
  const mine = Object.fromEntries(listContributors(read("bounties/ledger.json")).map((p) =>
    [p.github, Object.fromEntries(["paid", "accepted", "active", "conditional"].filter((k) => p[k]).map((k) => [k, p[k]]))]));
  assert.deepEqual(mine, directory);
});

test("open slots, bad names and private repositories are never listed", () => {
  const slots = [slot(1, "Ann"), slot(2, "ann", "accepted"), slot(3, null, "open"), slot(4, "<b>x"), slot(5, "Bob", "active", { issue_repo: "Solizardking/secret" }),
    slot(6, "Cy", "active", { stage: "activation_requested" })];
  assert.deepEqual(listContributors({ slots }), [
    { github: "Ann", slots: 2, paid: 0, accepted: 1, active: 1, conditional: 0 },
    { github: "Cy", slots: 1, paid: 0, accepted: 0, active: 0, conditional: 1 }]);
});

test("the card works inside GitHub's image proxy and says when it is a cached copy", () => {
  const svg = card([slot(1, "Ann", "accepted")]);
  assert.match(svg, />@Ann</);
  assert.match(svg, />LIVE</);
  assert.doesNotMatch(svg, /<style|<script|<image|<foreignObject|href=|url\((?!#)/);
  assert.match(card([slot(1, "Ann")], { live: false }), />CACHED</);
  assert.match(card([]), /No slot has been taken yet/);
  const many = card(Array.from({ length: 40 }, (_, i) => slot(i, "user" + i)));
  assert.match(many, />\+9 more</);
  assert.equal(many.match(/>@user/g).length, 31);
});

test("the card, the JSON and the page are served, and the card is never stored", async (t) => {
  const base = await listen(t, createServer({ board: createBoard({ remote: false }), claims: createClaims({ board: null, env: {} }) }));
  const r = await fetch(base + "/api/board.svg");
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /^image\/svg\+xml/);
  assert.match(r.headers.get("cache-control"), /no-store/);
  const people = await (await fetch(base + "/api/contributors")).json();
  assert.equal(people.count, people.contributors.length);
  assert.match(await (await fetch(base + "/contribute")).text(), /Contribute to Crust/);
  for (const p of ["/contribute.css", "/contribute.js"]) assert.equal((await fetch(base + p)).status, 200, p);
});

// fetch() does not let a test set Host.
const get = (base, p, headers = {}, method = "GET") => new Promise((resolve, reject) => {
  const req = http.request(base + p, { headers, method }, (res) => {
    let body = "";
    res.on("data", (d) => (body += d)).on("end", () => resolve({ status: res.statusCode, headers: res.headers, body }));
  });
  req.on("error", reject).end();
});
const HOST = { host: "contribute.crust.trade" };

function withClaims(more) {
  const board = createBoard({ remote: false });
  const env = { CLAIMS_DIR: fs.mkdtempSync(path.join(os.tmpdir(), "contribute-")), CLAIMS_KEY: "ab".repeat(32), CLAIMS_OWNER_ID: "1",
    GITHUB_CLIENT_ID: "cid", GITHUB_CLIENT_SECRET: "sec", SITE_URL: "https://bounty.crust.trade", ...more };
  const sent = [];
  const github = async (url, opt) => {
    if (!url.endsWith("/access_token")) return Response.json({ id: 2, login: "ann" });
    sent.push(JSON.parse(opt.body).redirect_uri);
    return Response.json({ access_token: "tok" });
  };
  return { sent, server: createServer({ board, claims: createClaims({ board, env, fetch: github, allowLocalLedger: true }) }) };
}

test("contribute.crust.trade opens its own page and hands sign-in to the main site", async (t) => {
  const base = await listen(t, withClaims().server);
  assert.match((await get(base, "/", HOST)).body, /Contribute to Crust/);
  assert.match((await get(base, "/", { host: "bounty.crust.trade" })).body, /Live Crust/);
  const r = await get(base, "/auth/login?to=contribute", HOST);
  assert.equal(r.status, 302);
  assert.equal(r.headers.location, "https://bounty.crust.trade/auth/login?to=contribute");
  assert.equal((await get(base, "/auth/login?to=https://evil.example", HOST)).headers.location, "https://bounty.crust.trade/auth/login?to=claim");
});

test("with CONTRIBUTE_LOGIN=1 the whole sign-in stays on contribute.crust.trade", async (t) => {
  const { server, sent } = withClaims({ CONTRIBUTE_LOGIN: "1" });
  const base = await listen(t, server);
  const login = await get(base, "/auth/login?to=contribute", HOST);
  const q = new URL(login.headers.location).searchParams;
  assert.equal(q.get("redirect_uri"), "https://contribute.crust.trade/auth/callback");
  const cookie = login.headers["set-cookie"][0].split(";")[0];
  const back = await get(base, "/auth/callback?code=x&state=" + q.get("state"), { ...HOST, cookie });
  assert.equal(back.headers.location, "/contribute");
  assert.deepEqual(sent, ["https://contribute.crust.trade/auth/callback"]);
  const session = back.headers["set-cookie"].find((x) => x.startsWith("__Host-session=")).split(";")[0];
  const bad = await get(base, "/auth/callback?code=x&state=wrong", { ...HOST, cookie });
  assert.equal(bad.headers.location, "/contribute?error=signin");
  const out = (origin) => get(base, "/auth/logout", { ...HOST, cookie: session, origin }, "POST");
  assert.equal((await out("https://contribute.crust.trade")).status, 200);
  assert.equal((await out("https://bounty.crust.trade")).status, 403);
  // Any other host name keeps using the main site's callback.
  const other = await get(base, "/auth/login", { host: "evil.example" });
  assert.equal(new URL(other.headers.location).searchParams.get("redirect_uri"), "https://bounty.crust.trade/auth/callback");
});
