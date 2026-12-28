// bounty.crust.trade: live Crust bounty board (backend + static frontend).
// Zero runtime dependencies; Node.js 20+.
import http from "node:http";
import { readFile, stat } from "node:fs/promises";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createClaims } from "./claims.mjs";
import { listContributors, renderBoardSvg } from "./contributors.mjs";
import { createClaimVerifier, parseClaimQuery, renderClaimBadgeSvg } from "./verify-claim.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = path.join(HERE, "public");
const STATUSES = ["open", "active", "accepted", "paid"];

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".json": "application/json; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
};

export function computeTotals(slots) {
  const t = { slots: slots.length, total_sol: 0 };
  for (const s of slots) t.total_sol += Number(s.reward_sol) || 0;
  for (const st of STATUSES) {
    const g = slots.filter((s) => s.status === st);
    t[st + "_slots"] = g.length;
    t[st + "_sol"] = round(g.reduce((a, s) => a + (Number(s.reward_sol) || 0), 0));
  }
  t.total_sol = round(t.total_sol);
  t.available_sol = t.open_sol;
  t.available_slots = t.open_slots;
  t.committed_unpaid_sol = round(t.total_sol - t.paid_sol);
  return t;
}
const round = (x) => Math.round(x * 1e9) / 1e9;

// Universal payout cutover: the owner's goal is that payout claims open for everyone once 100
// bounties are accepted. Paid slots were accepted first, so they still count toward the goal.
// This is separate from whether the private claim form is configured and reachable.
export const UNIVERSAL_CLAIMS_THRESHOLD = 100;
export function claimsCutover(slots, formAvailable, ownerOpen = false) {
  const accepted = slots.filter((s) => s.status === "accepted" || s.status === "paid").length;
  const reached = accepted >= UNIVERSAL_CLAIMS_THRESHOLD;
  const opened = reached && ownerOpen === true;
  return {
    claim_form_available: !!formAvailable,
    universal_claims_threshold: UNIVERSAL_CLAIMS_THRESHOLD,
    accepted_for_cutover: accepted,
    universal_claims_open: opened,
    // Legacy field. It used to mirror form availability, which read as "claims are open for everyone".
    // It now means the universal cutover: the form is available AND 100 accepted bounties are reached.
    claims_open: !!formAvailable && opened,
    claims_open_meaning: "claims_open is true only when the claim form is available and at least " +
      UNIVERSAL_CLAIMS_THRESHOLD + " bounties are accepted and the owner explicitly opens universal claims. " +
      "claim_form_available says whether the private claim form is configured. Submitting a claim is not a payment.",
  };
}

function validateLedger(ledger) {
  if (!ledger || !Array.isArray(ledger.slots)) throw new Error("ledger has no slots array");
  for (const s of ledger.slots) {
    if (!s.slot_id || !STATUSES.includes(s.status)) throw new Error("ledger slot invalid: " + (s.slot_id || "?"));
  }
  return ledger;
}

export function createBoard(opts = {}) {
  const repo = opts.repo || process.env.GITHUB_REPO || "Solizardking/Crust";
  const ref = opts.ref || process.env.GITHUB_REF_NAME_LEDGER || process.env.LEDGER_REF || "main";
  const token = opts.token ?? process.env.GITHUB_TOKEN ?? "";
  const ledgerPath = opts.ledgerPath || process.env.LEDGER_PATH || "";
  const remoteEnabled = opts.remote ?? (process.env.LEDGER_REMOTE !== "0");
  const ttlMs = Number(opts.ttlMs ?? process.env.SYNC_INTERVAL_MS ?? 60000);
  const fetchImpl = opts.fetch || globalThis.fetch;
  const localCandidates = ledgerPath
    ? [ledgerPath]
    : [path.resolve(HERE, "..", "bounties", "ledger.json"), path.join(HERE, "data", "ledger.json")];

  const state = {
    ledger: null,
    source: null,
    etag: null,
    lastSync: null,
    lastError: null,
    lastRemoteSync: null,
    lastAttempt: null,
    hash: null,
    inflight: null,
  };
  const listeners = new Set();

  async function readLocal() {
    let lastErr;
    for (const p of localCandidates) {
      try {
        const text = await readFile(p, "utf8");
        return { ledger: validateLedger(JSON.parse(text)), path: p };
      } catch (err) {
        lastErr = err;
      }
    }
    throw lastErr || new Error("no local ledger");
  }

  async function fetchRemote() {
    const url = "https://api.github.com/repos/" + repo + "/contents/bounties/ledger.json?ref=" + encodeURIComponent(ref);
    const headers = { Accept: "application/vnd.github.raw+json", "User-Agent": "crust-bounty-site" };
    if (token) headers.Authorization = "Bearer " + token;
    if (state.etag && state.source && state.source.startsWith("github:")) headers["If-None-Match"] = state.etag;
    const res = await fetchImpl(url, { headers, signal: AbortSignal.timeout(15000) });
    if (res.status === 304) return { notModified: true };
    if (!res.ok) throw new Error("GitHub ledger fetch failed: HTTP " + res.status);
    const text = await res.text();
    return { ledger: validateLedger(JSON.parse(text)), etag: res.headers.get("etag") };
  }

  function publish(ledger, source) {
    const hash = createHash("sha256").update(JSON.stringify({ slots: ledger.slots, issues: ledger.issues })).digest("hex");
    const changed = state.hash !== null && (hash !== state.hash || source !== state.source);
    state.ledger = ledger;
    state.source = source;
    state.hash = hash;
    state.lastSync = new Date().toISOString();
    if (changed) {
      const payload = JSON.stringify({ type: "update", at: state.lastSync, source, totals: computeTotals(ledger.slots) });
      for (const fn of listeners) fn(payload);
    }
  }

  async function refresh() {
    if (state.inflight) return state.inflight;
    state.inflight = (async () => {
      state.lastAttempt = new Date().toISOString();
      let remoteErr = null;
      if (remoteEnabled) {
        try {
          const r = await fetchRemote();
          if (r.notModified) {
            state.lastSync = new Date().toISOString();
            state.lastRemoteSync = state.lastSync;
            state.lastError = null;
            return state;
          }
          state.etag = r.etag;
          state.lastError = null;
          publish(r.ledger, "github:" + repo + "@" + ref);
          state.lastRemoteSync = state.lastSync;
          return state;
        } catch (err) {
          remoteErr = err;
        }
      }
      if (remoteErr && state.lastRemoteSync && state.ledger) {
        state.lastError = String(remoteErr.message || remoteErr);
        state.source = "cached:github:" + repo + "@" + ref;
        return state;
      }
      try {
        const local = await readLocal();
        state.lastError = remoteErr ? String(remoteErr.message || remoteErr) : null;
        publish(local.ledger, "local:" + path.relative(path.resolve(HERE, ".."), local.path));
      } catch (err) {
        state.lastError = String(err.message || err) + (remoteErr ? "; " + remoteErr.message : "");
        if (!state.ledger) throw err;
      }
      return state;
    })().finally(() => {
      state.inflight = null;
    });
    return state.inflight;
  }

  async function ensure() {
    if (!state.ledger || !state.lastAttempt || Date.now() - Date.parse(state.lastAttempt) > ttlMs) await refresh();
    return state;
  }

  return { state, refresh, ensure, listeners, repo, ref, ttlMs };
}

// Slots on another repository carry "issue_repo" (and optionally "issue_url"); their GitHub
// metadata lives under "<issue_repo>#<number>" in ledger.issues.
function slotRepo(slot, ledger) {
  return slot.issue_repo || ledger.repo || "Solizardking/Crust";
}
function slotIssueKey(slot, ledger) {
  const repo = slotRepo(slot, ledger);
  return repo.toLowerCase() === (ledger.repo || "Solizardking/Crust").toLowerCase() ? String(slot.issue) : repo + "#" + slot.issue;
}
function slotIssueUrl(slot, ledger) {
  if (typeof slot.issue_url === "string" && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/issues\/\d+$/.test(slot.issue_url)) return slot.issue_url;
  return "https://github.com/" + slotRepo(slot, ledger) + "/issues/" + slot.issue;
}

function slotView(slot, ledger) {
  const issue = (ledger.issues || {})[slotIssueKey(slot, ledger)] || null;
  return {
    ...slot,
    issue_url: slotIssueUrl(slot, ledger),
    receipt_url: slot.status === "paid" && slot.tx_signature ? "https://solscan.io/tx/" + slot.tx_signature : null,
    github: issue,
  };
}

function securityHeaders(res) {
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "strict-origin-when-cross-origin");
  res.setHeader("X-Frame-Options", "DENY");
  res.setHeader(
    "Content-Security-Policy",
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
  );
}

function sendJson(req, res, code, body, extra = {}) {
  const text = JSON.stringify(body, null, 2) + "\n";
  const etag = '"' + createHash("sha1").update(text).digest("hex") + '"';
  res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-cache", ETag: etag, ...extra });
  res.end(req.method === "HEAD" ? undefined : text);
}

function sendSvg(req, res, code, svg, extra = {}) {
  const etag = '"' + createHash("sha1").update(svg).digest("hex") + '"';
  res.writeHead(code, { "Content-Type": "image/svg+xml; charset=utf-8", "Cache-Control": "no-cache", ETag: etag, ...extra });
  res.end(req.method === "HEAD" ? undefined : svg);
}

const CONTRIBUTE_HOST = "contribute.crust.trade";
const isContributeHost = (req) => (req.headers.host || "").split(":")[0].toLowerCase() === CONTRIBUTE_HOST;

function clientIp(req) {
  return (req.headers["x-forwarded-for"] || "").toString().split(",")[0].trim() || req.socket.remoteAddress || "?";
}

export function createServer(opts = {}) {
  const board = opts.board || createBoard(opts);
  const claims = opts.claims || createClaims({ board });
  const token = opts.token ?? process.env.GITHUB_TOKEN ?? "";
  const fetchImpl = opts.fetch || globalThis.fetch;
  const claimVerifier =
    opts.claimVerifier ||
    createClaimVerifier({
      fetch: fetchImpl,
      token,
      repo: board.repo || process.env.GITHUB_REPO || "Solizardking/Crust",
      cacheTtlMs: opts.verifyCacheMs,
      maintainers: opts.maintainers,
    });
  const refreshLimit = Number(opts.refreshLimit ?? process.env.REFRESH_RATE_LIMIT ?? 6);
  const refreshWindowMs = Number(opts.refreshWindowMs ?? 60000);
  const verifyLimit = Number(opts.verifyLimit ?? process.env.VERIFY_RATE_LIMIT ?? 15);
  const verifyWindowMs = Number(opts.verifyWindowMs ?? 60000);
  const hits = new Map();
  const verifyHits = new Map();
  const commentCache = new Map();

  function checkRateLimit(bucket, ip, limit, windowMs) {
    const now = Date.now();
    const arr = (bucket.get(ip) || []).filter((t) => now - t < windowMs);
    if (arr.length >= limit) {
      bucket.set(ip, arr);
      return true;
    }
    arr.push(now);
    bucket.set(ip, arr);
    return false;
  }

  async function recentComments(issue, issueRepo) {
    const repo = issueRepo || board.repo;
    const key = repo + "#" + String(issue);
    const c = commentCache.get(key);
    if (c && Date.now() - c.at < 60000) return c.value;
    const headers = { Accept: "application/vnd.github+json", "User-Agent": "crust-bounty-site" };
    if (token) headers.Authorization = "Bearer " + token;
    let value;
    try {
      const res = await fetchImpl(
        "https://api.github.com/repos/" + repo + "/issues/" + issue + "/comments?per_page=100",
        { headers, signal: AbortSignal.timeout(10000) }
      );
      if (!res.ok) throw new Error("HTTP " + res.status);
      const all = await res.json();
      value = {
        available: true,
        count: all.length,
        recent: all.slice(-5).map((m) => ({
          author: m.user && m.user.login,
          created_at: m.created_at,
          url: m.html_url,
          excerpt: String(m.body || "").replace(/\s+/g, " ").slice(0, 240),
        })),
      };
    } catch (err) {
      value = { available: false, reason: String(err.message || err) };
    }
    commentCache.set(key, { at: Date.now(), value });
    return value;
  }

  const server = http.createServer(async (req, res) => {
    securityHeaders(res);
    const url = new URL(req.url || "/", "http://localhost");
    const p = url.pathname;
    try {
      if (await claims.handle(req, res, url)) return;
      if (p === "/api/claims/me") return sendJson(req, res, 200, { open: false });
      if (p.startsWith("/auth/")) return sendJson(req, res, 503, { error: "claims are not open" });
      if (p === "/api/health" && (req.method === "GET" || req.method === "HEAD")) {
        try {
          await board.ensure();
        } catch {}
        const ok = !!board.state.ledger;
        return sendJson(req, res, ok ? 200 : 503, {
          status: ok ? "ok" : "degraded",
          last_sync: board.state.lastSync,
          source: board.state.source,
          last_error: board.state.lastError,
          last_remote_sync: board.state.lastRemoteSync,
          last_attempt: board.state.lastAttempt,
          fresh: String(board.state.source).startsWith("github:") && !board.state.lastError,
          slots: ok ? board.state.ledger.slots.length : 0,
          sse_clients: board.listeners.size,
        });
      }

      if ((p === "/api/verify-claim" || p === "/api/verify-claim.svg") && (req.method === "GET" || req.method === "HEAD")) {
        const wantsSvg = p === "/api/verify-claim.svg" || (url.searchParams.get("format") || "").trim().toLowerCase() === "svg";
        if (checkRateLimit(verifyHits, clientIp(req), verifyLimit, verifyWindowMs)) {
          if (wantsSvg) {
            return sendSvg(req, res, 429, renderClaimBadgeSvg({ errors: ["rate limited"] }), { "Retry-After": "60" });
          }
          return sendJson(req, res, 429, { error: "too many verification requests" }, { "Retry-After": "60" });
        }
        await board.ensure();
        const parsed = parseClaimQuery(url.searchParams, board.state.ledger);
        if (!parsed.ok) {
          if (wantsSvg) {
            return sendSvg(req, res, parsed.status, renderClaimBadgeSvg({ errors: [parsed.error] }));
          }
          const body = { error: parsed.error };
          if (parsed.slot_id) body.slot_id = parsed.slot_id;
          return sendJson(req, res, parsed.status, body);
        }
        const report = await claimVerifier.verify({
          repo: board.repo || (board.state.ledger && board.state.ledger.repo) || "Solizardking/Crust",
          pr: parsed.params.pr,
          slot_id: parsed.params.slot_id,
          issue: parsed.params.issue,
          user: parsed.params.user,
          ledger: board.state.ledger,
          refresh: parsed.params.refresh,
        });
        if (wantsSvg) {
          return sendSvg(req, res, 200, renderClaimBadgeSvg(report));
        }
        return sendJson(req, res, 200, report);
      }

      if (p === "/api/bounties" && (req.method === "GET" || req.method === "HEAD")) {
        await board.ensure();
        const ledger = board.state.ledger;
        const status = url.searchParams.get("status");
        const issue = url.searchParams.get("issue");
        if (status && !STATUSES.includes(status)) return sendJson(req, res, 400, { error: "status must be one of " + STATUSES.join(", ") });
        if (issue && !/^\d+$/.test(issue)) return sendJson(req, res, 400, { error: "issue must be a number" });
        let slots = ledger.slots;
        if (status) slots = slots.filter((s) => s.status === status);
        if (issue) slots = slots.filter((s) => String(s.issue) === issue);
        return sendJson(req, res, 200, {
          repo: ledger.repo,
          ...claimsCutover(ledger.slots, claims.open, claims.universalOwnerOpen),
          site: ledger.site,
          payout_deadline: ledger.payout_deadline,
          payout_channel: ledger.payout_channel,
          reward_note: ledger.reward_note,
          ledger_updated_at: ledger.updated_at,
          last_remote_sync: board.state.lastRemoteSync,
          last_attempt: board.state.lastAttempt,
          fresh: String(board.state.source).startsWith("github:") && !board.state.lastError,
          synced_at: ledger.synced_at,
          last_sync: board.state.lastSync,
          source: board.state.source,
          totals: computeTotals(ledger.slots),
          filter: { status: status || null, issue: issue ? Number(issue) : null, matched: slots.length },
          issues: ledger.issues || {},
          slots: slots.map((s) => slotView(s, ledger)),
        });
      }

      if (p === "/api/contributors" && (req.method === "GET" || req.method === "HEAD")) {
        await board.ensure();
        const contributors = listContributors(board.state.ledger);
        return sendJson(req, res, 200, { last_sync: board.state.lastSync, source: board.state.source, count: contributors.length, contributors });
      }

      // The README embeds this. GitHub's image proxy keeps a copy unless it is told not to.
      if (p === "/api/board.svg" && (req.method === "GET" || req.method === "HEAD")) {
        await board.ensure();
        const { ledger, source, lastSync } = board.state;
        const svg = renderBoardSvg({ ledger, totals: computeTotals(ledger.slots), lastSync, live: String(source).startsWith("github:") && !board.state.lastError });
        return sendSvg(req, res, 200, svg, { "Cache-Control": "no-cache, no-store, max-age=0, must-revalidate" });
      }

      const m = p.match(/^\/api\/bounties\/([A-Za-z0-9._-]{1,80})$/);
      if (m && (req.method === "GET" || req.method === "HEAD")) {
        await board.ensure();
        const ledger = board.state.ledger;
        const slot = ledger.slots.find((s) => s.slot_id === m[1]);
        if (!slot) return sendJson(req, res, 404, { error: "unknown slot", slot_id: m[1] });
        const comments = url.searchParams.get("comments") === "0" ? null : await recentComments(slot.issue, slotRepo(slot, ledger));
        return sendJson(req, res, 200, { slot: slotView(slot, ledger), comments });
      }

      if (p === "/api/events" && req.method === "GET") {
        res.writeHead(200, {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-cache, no-transform",
          Connection: "keep-alive",
          "X-Accel-Buffering": "no",
        });
        await board.ensure().catch(() => {});
        const hello = { type: "hello", at: board.state.lastSync, source: board.state.source, totals: board.state.ledger ? computeTotals(board.state.ledger.slots) : null };
        res.write("event: hello\ndata: " + JSON.stringify(hello) + "\n\n");
        const fn = (payload) => res.write("event: update\ndata: " + payload + "\n\n");
        board.listeners.add(fn);
        const ping = setInterval(() => res.write(": ping " + Date.now() + "\n\n"), 25000);
        req.on("close", () => {
          clearInterval(ping);
          board.listeners.delete(fn);
        });
        return;
      }

      if (p === "/api/refresh" && req.method === "POST") {
        if (checkRateLimit(hits, clientIp(req), refreshLimit, refreshWindowMs)) {
          return sendJson(req, res, 429, { error: "too many refresh requests" }, { "Retry-After": "60" });
        }
        await board.refresh();
        return sendJson(req, res, 200, {
          status: board.state.ledger ? "ok" : "degraded",
          last_sync: board.state.lastSync,
          source: board.state.source,
          totals: board.state.ledger ? computeTotals(board.state.ledger.slots) : null,
        });
      }

      if (p.startsWith("/api/")) return sendJson(req, res, 404, { error: "not found" });

      if (req.method !== "GET" && req.method !== "HEAD") {
        res.writeHead(405, { Allow: "GET, HEAD" });
        return res.end();
      }
      // The terminal's sign-in cookie belongs to crust.trade, so it can only run there.
      if (p === "/terminal" || p === "/terminal/") {
        res.writeHead(302, { Location: "https://crust.trade/terminal", "Cache-Control": "no-cache" });
        return res.end();
      }
      let rel = decodeURIComponent(p);
      if (rel === "/" && isContributeHost(req)) rel = "/contribute";
      if (rel === "/claim" || rel === "/review" || rel === "/contribute") rel += ".html";
      if (rel === "/" || !path.extname(rel)) rel = "/index.html";
      const file = path.normalize(path.join(PUBLIC_DIR, rel));
      if (!file.startsWith(PUBLIC_DIR + path.sep)) {
        res.writeHead(403);
        return res.end();
      }
      try {
        const st = await stat(file);
        if (!st.isFile()) throw new Error("not a file");
        const body = await readFile(file);
        res.writeHead(200, {
          "Content-Type": MIME[path.extname(file)] || "application/octet-stream",
          "Cache-Control": file.endsWith(".html") ? "no-cache" : "public, max-age=300",
        });
        return res.end(req.method === "HEAD" ? undefined : body);
      } catch {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        return res.end("Not found\n");
      }
    } catch (err) {
      return sendJson(req, res, 500, { error: "internal error", detail: String(err.message || err) });
    }
  });

  server.board = board;
  server.claims = claims;
  server.claimVerifier = claimVerifier;
  return server;
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (isMain) {
  const port = Number(process.env.PORT || 3000);
  const host = process.env.HOST || "0.0.0.0";
  const board = createBoard();
  const server = createServer({ board });
  const poll = setInterval(() => board.refresh().then(() => server.claims.purge?.()).catch(() => {}), Math.max(15000, board.ttlMs));
  poll.unref();
  server.listen(port, host, () => {
    console.log("crust bounty board listening on http://" + host + ":" + port + " (repo " + board.repo + "@" + board.ref + ")");
  });
  const stop = () => {
    clearInterval(poll);
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 3000).unref();
  };
  process.on("SIGTERM", stop);
  process.on("SIGINT", stop);
}
