import { claimWindow } from "./claim-window.mjs";
// Private payout claims for accepted bounties. No payments, no wallet connection.
//
// A winner signs in with GitHub, and the account ID must equal the slot's contributor_id in the
// ledger. Addresses and emails live only in one encrypted file, and are never logged.
import { createCipheriv, createDecipheriv, createHash, hkdfSync, randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
const DAY = 86400000;
const KEEP_AFTER_PAID = 30 * DAY;
const SESSION_MS = 3600000;
const LOGIN_MS = 600000;
const REPO = "Solizardking/Crust";
const CHECK_CACHE_MS = 30000;
const MAX_PAGES = 5;
const REQUIRED = ["SITE_URL", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "CLAIMS_KEY", "CLAIMS_OWNER_ID", "CLAIMS_DIR"];

export class ClaimError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// ---- addresses ----

function base58Bytes(text) {
  let n = 0n;
  for (const c of text) {
    const i = ALPHABET.indexOf(c);
    if (i < 0) return null;
    n = n * 58n + BigInt(i);
  }
  const hex = n ? n.toString(16) : "";
  const zeros = text.match(/^1*/)[0].length;
  return Buffer.concat([Buffer.alloc(zeros), Buffer.from(hex.length % 2 ? "0" + hex : hex, "hex")]);
}

const P = 2n ** 255n - 19n;
const mod = (x) => ((x % P) + P) % P;
function power(b, e) {
  let r = 1n;
  for (b = mod(b); e; e >>= 1n, b = mod(b * b)) if (e & 1n) r = mod(r * b);
  return r;
}
const D = mod(-121665n * power(121666n, P - 2n));

/** An ordinary wallet is a point on the ed25519 curve. Program and token accounts usually are not. */
export function isOnCurve(bytes) {
  const le = Buffer.from(bytes).reverse();
  le[0] &= 0x7f;
  const y = BigInt("0x" + le.toString("hex"));
  if (y >= P) return false;
  const y2 = mod(y * y);
  const x2 = mod((y2 - 1n) * power(D * y2 + 1n, P - 2n));
  return x2 === 0n || power(x2, (P - 1n) / 2n) === 1n;
}

export function checkAddress(text) {
  const bytes = typeof text === "string" && text.length >= 32 && text.length <= 44 ? base58Bytes(text) : null;
  if (!bytes || bytes.length !== 32 || bytes.every((b) => b === 0)) throw new ClaimError(400, "That is not a Solana address.");
  return { address: text, ordinary_wallet: isOnCurve(bytes) };
}

// ---- encryption ----

function parseKey(text) {
  const key = /^[0-9a-f]{64}$/i.test(text) ? Buffer.from(text, "hex") : null;
  if (!key) throw new Error("CLAIMS_KEY must be 64 hex characters");
  return key;
}

function sealer(master, purpose) {
  const key = Buffer.from(hkdfSync("sha256", master, "", "crust-claims/" + purpose, 32));
  const aad = Buffer.from(purpose);
  return {
    seal(value) {
      const iv = randomBytes(12);
      const c = createCipheriv("aes-256-gcm", key, iv).setAAD(aad);
      const body = Buffer.concat([c.update(JSON.stringify(value), "utf8"), c.final()]);
      return Buffer.concat([iv, c.getAuthTag(), body]).toString("base64url");
    },
    open(text) {
      const raw = Buffer.from(text, "base64url");
      const d = createDecipheriv("aes-256-gcm", key, raw.subarray(0, 12), { authTagLength: 16 }).setAAD(aad).setAuthTag(raw.subarray(12, 28));
      return JSON.parse(Buffer.concat([d.update(raw.subarray(28)), d.final()]).toString("utf8"));
    },
  };
}

// ---- GitHub star and fork checks ----

const ghHeaders = (token) => ({
  Accept: "application/vnd.github+json", "User-Agent": "crust-bounty-site", "X-GitHub-Api-Version": "2022-11-28",
  ...(token ? { Authorization: "Bearer " + token } : {}),
});
const lower = (x) => String(x || "").toLowerCase();

/** Text for the winner's "Share on X" post. It names slots and rewards, never the payout address. */
export function shareText(slots) {
  const issues = [...new Set(slots.map((s) => "#" + s.issue))];
  const sol = slots.reduce((sum, s) => sum + (Number(s.reward_sol) || 0), 0);
  const amount = sol ? Math.round(sol * 1000) / 1000 + " SOL — " : "";
  const many = slots.length > 1;
  return "Just claimed my @crustlanguage " + (many ? "bounties" : "bounty") + " on Crust (" + amount + issues.join(", ") +
    ")! Verified Solana programs in Crust.\n\nhttps://bounty.crust.trade";
}
export const shareUrl = (slots) => "https://x.com/intent/tweet?text=" + encodeURIComponent(shareText(slots));

// ---- service ----

const sha = (text) => createHash("sha256").update(text).digest("base64url");
const digest = (c) => sha(JSON.stringify([c.slot_id, c.github_id, c.address, c.asset, c.email, c.public_receipt]));

function readBody(req) {
  return new Promise((resolve, reject) => {
    const parts = [];
    let size = 0;
    req.on("data", (d) => {
      size += d.length;
      if (size <= 4096) parts.push(d);
    });
    req.on("error", reject);
    req.on("end", () => {
      try {
        if (size > 4096) throw new ClaimError(413, "Request too large.");
        const body = JSON.parse(Buffer.concat(parts).toString("utf8"));
        if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error();
        resolve(body);
      } catch (err) {
        reject(err instanceof ClaimError ? err : new ClaimError(400, "Bad request."));
      }
    });
  });
}

/** Returns { open, handle }. Claims stay closed unless every setting is present and valid. */
export function createClaims({ board, env = process.env, fetch = globalThis.fetch, now = Date.now, allowLocalLedger = false }) {
  const window = claimWindow(env);
  const missing = REQUIRED.filter((k) => !env[k]);
  if (missing.length) {
    if (missing.length < REQUIRED.length) console.error("claims are closed: missing " + missing.join(", "));
    return { open: false, handle: async () => false };
  }
  const site = new URL(env.SITE_URL).origin;
  // A second address for the same service. GitHub refuses a callback on it until the OAuth app's callback URL
  // is https://crust.trade/auth/callback, so sign-in stays on SITE_URL until CONTRIBUTE_LOGIN=1 says that is done.
  const contribute = "https://contribute.crust.trade";
  const onContribute = (req) => (req.headers.host || "").toLowerCase() === new URL(contribute).host;
  const native = env.CONTRIBUTE_LOGIN === "1";
  const originOf = (req) => (native && onContribute(req) ? contribute : site);
  const secure = site.startsWith("https://");
  if (!secure && !/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(site)) throw new Error("SITE_URL must be https");
  if (!/^\d+$/.test(env.CLAIMS_OWNER_ID)) throw new Error("CLAIMS_OWNER_ID must be a numeric GitHub account ID");
  const owner = Number(env.CLAIMS_OWNER_ID);
  const master = parseKey(env.CLAIMS_KEY);
  const store = sealer(master, "store");
  const sessions = sealer(master, "session");
  const logins = sealer(master, "login");
  const file = path.join(env.CLAIMS_DIR, "claims.enc");

  // A file that cannot be read stops the server, so it is never replaced by an empty one.
  fs.mkdirSync(env.CLAIMS_DIR, { recursive: true, mode: 0o700 });
  let claims = fs.existsSync(file) ? store.open(fs.readFileSync(file, "utf8")) : {};
  function save(next) {
    const tmp = file + ".tmp";
    const fd = fs.openSync(tmp, "w", 0o600);
    try {
      fs.writeSync(fd, store.seal(next));
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
    fs.renameSync(tmp, file);
    claims = next;
  }
  save(claims); // proves at start that the folder is writable

  async function slots() {
    await board.ensure();
    const { ledger, source } = board.state;
    // The bundled copy can be old, so only the ledger on GitHub decides who may claim.
    if (!ledger || (!allowLocalLedger && !String(source).startsWith("github:"))) {
      throw new ClaimError(503, "The bounty list could not be loaded from GitHub. Please try again in a few minutes.");
    }
    return ledger.slots;
  }

  function purge(all) {
    const old = all.filter((s) => s.status === "paid" && now() - Date.parse(s.paid_at) > KEEP_AFTER_PAID && claims[s.slot_id]);
    if (!old.length) return;
    const next = { ...claims };
    for (const s of old) delete next[s.slot_id];
    save(next);
  }

  const cookieName = (name) => (secure ? "__Host-" : "") + name;
  const setCookie = (name, value, ms) =>
    `${cookieName(name)}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${Math.floor(ms / 1000)}${secure ? "; Secure" : ""}`;
  function unseal(box, req, name) {
    const found = (req.headers.cookie || "").split(/;\s*/).find((c) => c.startsWith(cookieName(name) + "="));
    if (!found) return null;
    try {
      const value = box.open(found.slice(cookieName(name).length + 1));
      return value.exp > now() ? value : null;
    } catch {
      return null;
    }
  }

  const redirect = (res, to, cookies = []) => {
    res.writeHead(302, { Location: to, "Cache-Control": "no-store", "Set-Cookie": cookies });
    res.end();
  };
  const json = (res, status, body, headers = {}) => {
    res.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...headers });
    res.end(JSON.stringify(body));
  };

  function login(req, res, url) {
    const want = url.searchParams.get("to");
    const to = want === "review" || want === "contribute" ? "/" + want : "/claim";
    if (onContribute(req) && !native) return redirect(res, site + "/auth/login?to=" + to.slice(1));
    const state = randomBytes(24).toString("base64url");
    const verifier = randomBytes(32).toString("base64url");
    const q = new URLSearchParams({
      client_id: env.GITHUB_CLIENT_ID, redirect_uri: originOf(req) + "/auth/callback", state,
      code_challenge: sha(verifier), code_challenge_method: "S256",
    });
    redirect(res, "https://github.com/login/oauth/authorize?" + q, [
      setCookie("login", logins.seal({ state, verifier, to, exp: now() + LOGIN_MS }), LOGIN_MS)]);
  }

  async function callback(req, res, url) {
    const pending = unseal(logins, req, "login");
    const clear = setCookie("login", "", 0);
    const code = url.searchParams.get("code");
    const failed = (pending?.to === "/contribute" ? pending.to : "/claim") + "?error=signin";
    if (!pending || !code || url.searchParams.get("state") !== pending.state) return redirect(res, failed, [clear]);
    try {
      const headers = { Accept: "application/json", "User-Agent": "crust-bounty-site" };
      const t = await fetch("https://github.com/login/oauth/access_token", {
        method: "POST", headers: { ...headers, "Content-Type": "application/json" }, signal: AbortSignal.timeout(10000),
        body: JSON.stringify({ client_id: env.GITHUB_CLIENT_ID, client_secret: env.GITHUB_CLIENT_SECRET, code,
          redirect_uri: originOf(req) + "/auth/callback", code_verifier: pending.verifier }),
      });
      const { access_token: token } = await t.json();
      if (!token) throw new Error("no token");
      const u = await fetch("https://api.github.com/user", {
        headers: { ...headers, Authorization: "Bearer " + token }, signal: AbortSignal.timeout(10000) });
      const user = await u.json();
      if (!u.ok || !Number.isSafeInteger(user.id) || typeof user.login !== "string") throw new Error("no user");
      // The token is kept, encrypted, in the HttpOnly session cookie for an hour. It has no scopes (public data
      // only) and is used to check that the account starred and forked Solizardking/Crust. It is never sent to the page.
      const session = sessions.seal({ id: user.id, login: user.login, token: String(token), exp: now() + SESSION_MS });
      return redirect(res, pending.to, [clear, setCookie("session", session, SESSION_MS)]);
    } catch {
      return redirect(res, failed, [clear]);
    }
  }

  const checks = new Map(); // user id -> { at, result }

  async function gh(url, token) {
    try {
      return await fetch(url, { headers: ghHeaders(token), signal: AbortSignal.timeout(8000) });
    } catch {
      return null;
    }
  }

  async function starred(user) {
    if (user.token) {
      const r = await gh("https://api.github.com/user/starred/" + REPO, user.token);
      if (r && r.status === 204) return true;
      if (r && r.status === 404) return false;
    }
    // Fallback: the public list of starred repositories (also for sessions made before the token was kept).
    for (let page = 1; page <= MAX_PAGES; page++) {
      const r = await gh("https://api.github.com/users/" + encodeURIComponent(user.login) + "/starred?per_page=100&page=" + page, null);
      if (!r || !r.ok) return false;
      const list = await r.json().catch(() => null);
      if (!Array.isArray(list)) return false;
      if (list.some((x) => lower(x?.full_name) === lower(REPO))) return true;
      if (list.length < 100) return false;
    }
    return false;
  }

  async function forked(user) {
    const r = await gh("https://api.github.com/repos/" + encodeURIComponent(user.login) + "/Crust", user.token);
    if (r && r.ok) {
      const repo = await r.json().catch(() => null);
      if (repo?.fork === true && lower(repo.parent?.full_name) === lower(REPO)) return true;
    }
    // Fallback for a renamed fork: look through the forks of Solizardking/Crust for this account.
    for (let page = 1; page <= MAX_PAGES; page++) {
      const f = await gh("https://api.github.com/repos/" + REPO + "/forks?per_page=100&page=" + page, user.token);
      if (!f || !f.ok) return false;
      const list = await f.json().catch(() => null);
      if (!Array.isArray(list)) return false;
      if (list.some((x) => x?.owner?.id === user.id)) return true;
      if (list.length < 100) return false;
    }
    return false;
  }

  async function githubChecks(user, refresh) {
    const hit = checks.get(user.id);
    if (!refresh && hit && now() - hit.at < CHECK_CACHE_MS) return hit.result;
    const [star, fork] = await Promise.all([starred(user), forked(user)]);
    const result = { starred: star, forked: fork, eligible: star && fork, checked_at: new Date(now()).toISOString() };
    if (checks.size > 5000) checks.clear();
    checks.set(user.id, { at: now(), result });
    return result;
  }

  function gateMessage(g) {
    const missing = [!g.starred && "star", !g.forked && "fork"].filter(Boolean).join(" and ");
    return "Please " + missing + " " + REPO + " on GitHub before claiming, then press Re-check GitHub.";
  }

  const requiresRepoSupport = (slot) => slot.claim_require_star_and_fork !== false;
  const own = (slot, user) => Number.isSafeInteger(slot.contributor_id) && slot.contributor_id === user.id;
  const current = (slot) => {
    const c = claims[slot.slot_id];
    return c && c.github_id === slot.contributor_id ? c : null;
  };

  // Same rule as /api/bounties: universal cutover needs 100 accepted (or later paid) bounties.
  const cutover = (all) => {
    const accepted = all.filter((s) => s.status === "accepted" || s.status === "paid").length;
    return { universal_claims_threshold: 100, accepted_for_cutover: accepted, universal_claims_open: accepted >= 100 && window.universal };
  };

  async function me(res, user, refresh) {
    if (!user) {
      let extra = {};
      try { extra = { claim_form_available: true, ...cutover(await slots()) }; } catch {}
      return json(res, 200, { open: true, user: null, ...extra });
    }
    const all = await slots();
    purge(all);
    const mine = all.filter((s) => own(s, user));
    const claimed = mine.filter((s) => current(s));
    json(res, 200, {
      open: true,
      claim_form_available: true,
      ...cutover(all),
      user: { login: user.login, owner: user.id === owner },
      github_checks: await githubChecks(user, refresh),
      share_url: claimed.length ? shareUrl(claimed) : null,
      contact_email: mine.some((s) => s.status === "accepted") ? env.CLAIMS_EMAIL || null : null,
      slots: mine.map((s) => ({
        slot_id: s.slot_id, issue: s.issue, title: s.title, status: s.status, reward: s.reward_label, requires_repo_support: requiresRepoSupport(s),
        star_terms: requiresRepoSupport(s) ? "required_by_published_slot_terms" : "optional_under_original_slot_terms", claim: current(s), claim_window_open: window.allows(user.id) && (!window.universal || cutover(all).universal_claims_open) })),
    });
  }

  async function submit(req, res, user, slotId) {
    const body = await readBody(req);
    const all = await slots();
    const slot = all.find((s) => s.slot_id === slotId);
    if (!slot || !own(slot, user)) throw new ClaimError(403, "This slot was not accepted for your GitHub account.");
    if (slot.status !== "accepted") throw new ClaimError(409, "This slot is not accepted and waiting for payment.");
    if (!window.allows(user.id) || (window.universal && !cutover(all).universal_claims_open)) throw new ClaimError(409, "Your claim window has not been opened by the maintainer.");
    if (current(slot)?.status === "approved") throw new ClaimError(409, "This claim is already approved. Ask the maintainer to reopen it.");
    // A claim that is already waiting for review is not replaced by a second submission.
    if (current(slot)?.status === "submitted") throw new ClaimError(409, "A claim for this slot is already submitted and waiting for review. Nothing was changed.");
    if (requiresRepoSupport(slot)) {
      const gate = await githubChecks(user, false);
      const fresh = gate.eligible ? gate : await githubChecks(user, true);
      if (!fresh.eligible) throw new ClaimError(403, gateMessage(fresh));
    }
    const { address, ordinary_wallet } = checkAddress(body.address);
    if (body.address_again !== address) throw new ClaimError(400, "The two addresses do not match.");
    if (body.asset !== "SOL" && body.asset !== "USDC") throw new ClaimError(400, "Choose SOL or USDC.");
    const email = body.email || null;
    if (email !== null && (typeof email !== "string" || email.length > 254 || !/^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/.test(email))) {
      throw new ClaimError(400, "That email address does not look right.");
    }
    if (typeof body.public_receipt !== "boolean") throw new ClaimError(400, "Choose whether the receipt may be linked publicly.");
    const claim = { slot_id: slotId, github_id: user.id, login: user.login, address, ordinary_wallet, asset: body.asset, email,
      public_receipt: body.public_receipt, status: "submitted", submitted_at: new Date(now()).toISOString() };
    save({ ...claims, [slotId]: claim });
    json(res, 200, { claim });
  }

  async function review(res) {
    const all = await slots();
    purge(all);
    json(res, 200, {
      claims: Object.values(claims).map((c) => {
        const slot = all.find((s) => s.slot_id === c.slot_id);
        return { ...c, digest: digest(c), reward: slot?.reward_label ?? null, issue: slot?.issue ?? null, title: slot?.title ?? null,
          slot_status: slot?.status ?? "missing", payable: !!slot && slot.status === "accepted" && !!current(slot) };
      }),
      waiting: all.filter((s) => s.status === "accepted" && !current(s))
        .map((s) => ({ slot_id: s.slot_id, contributor: s.contributor, can_claim: Number.isSafeInteger(s.contributor_id) })),
    });
  }

  async function decide(req, res, slotId) {
    const body = await readBody(req);
    const all = await slots();
    const slot = all.find((s) => s.slot_id === slotId);
    const claim = slot && current(slot);
    if (!claim) throw new ClaimError(404, "No current claim for this slot.");
    if (body.digest !== digest(claim)) throw new ClaimError(409, "The claim changed since you opened this page. Reload and check it again.");
    if (body.action === "approve") {
      if (slot.status !== "accepted") throw new ClaimError(409, "This slot is not accepted and waiting for payment.");
    } else if (body.action !== "reopen") throw new ClaimError(400, "Bad request.");
    const next = { ...claim, status: body.action === "approve" ? "approved" : "reopened", reviewed_at: new Date(now()).toISOString() };
    save({ ...claims, [slotId]: next });
    json(res, 200, { status: next.status });
  }

  /** Handles /auth/* and the private API. Returns false for any other path. */
  async function handle(req, res, url) {
    const p = url.pathname;
    if (!p.startsWith("/auth/") && !p.startsWith("/api/claims/") && !p.startsWith("/api/review/")) return false;
    try {
      const get = req.method === "GET";
      if (get && p === "/auth/login") return login(req, res, url), true;
      if (get && p === "/auth/callback") return await callback(req, res, url), true;
      const user = unseal(sessions, req, "session");
      if (get && p === "/api/claims/me") return await me(res, user, url.searchParams.get("refresh") === "1"), true;
      // Another site cannot send this Origin, so it cannot act with a visitor's cookie.
      if (req.method === "POST" && req.headers.origin !== originOf(req)) throw new ClaimError(403, "Wrong origin.");
      if (req.method === "POST" && p === "/auth/logout") return json(res, 200, {}, { "Set-Cookie": setCookie("session", "", 0) }), true;
      if (!user) throw new ClaimError(401, "Sign in with GitHub first.");
      const claimed = p.match(/^\/api\/claims\/([A-Za-z0-9._-]{1,80})$/);
      if (req.method === "POST" && claimed) return await submit(req, res, user, claimed[1]), true;
      if (p.startsWith("/api/review/")) {
        if (user.id !== owner) throw new ClaimError(403, "Only the maintainer can open this page.");
        if (get && p === "/api/review/claims") return await review(res), true;
        const m = p.match(/^\/api\/review\/claims\/([A-Za-z0-9._-]{1,80})$/);
        if (req.method === "POST" && m) return await decide(req, res, m[1]), true;
      }
      throw new ClaimError(404, "Not found.");
    } catch (err) {
      if (!(err instanceof ClaimError)) console.error("claims request failed: " + (err?.code || err?.name || "error"));
      json(res, err instanceof ClaimError ? err.status : 500, { error: err instanceof ClaimError ? err.message : "Something went wrong. Nothing was saved." });
      return true;
    }
  }

  return { open: true, universalOwnerOpen: window.universal, handle, purge: async () => purge(await slots()) };
}
