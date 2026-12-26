// Pure Node.js 20+ four-gate bounty claim verifier and SVG badge renderer.
// Checks ONLY: fork, pr_from_fork, activated, signoff (never checks repository stars).
// Zero runtime dependencies.

const SCHEMA = "crust/bounty-claim-verification/v1";
const DEFAULT_REPO = "Solizardking/Crust";
const ALLOWED_ASSOCIATIONS = new Set(["OWNER", "MEMBER", "COLLABORATOR"]);
// Maintainer logins authorized to activate bounty slots by login alone,
// regardless of author_association (e.g. activations posted from the
// maintainer's second account). Seeded defaults; opts.maintainers adds more.
const MAINTAINER_LOGINS = new Set(["solizardking", "8bitsats"]);
const PER_PAGE = 100;
const MAX_PAGES = 20;
const DEFAULT_CACHE_TTL_MS = 30000;
const DEFAULT_CACHE_MAX = 500;
const REQUEST_TIMEOUT_MS = 12000;

const REPO_RE = /^[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+$/;
const SLOT_ID_RE = /^[A-Za-z0-9._-]{1,80}$/;
const USER_RE = /^[A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?$/;
const POS_INT_RE = /^[1-9]\d{0,8}$/;
const SIGNOFF_RE = /^Signed-off-by:\s+\S.*<[^<>\s@]+@[^<>\s@]+>\s*$/m;
const SLOT_MENTION_RE = /\bcrust-\d+-[A-Za-z0-9._-]+/gi;
const GITHUB_API_ORIGIN = "https://api.github.com";

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function escapeXml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sameText(a, b) {
  return typeof a === "string" && typeof b === "string" && a.toLowerCase() === b.toLowerCase();
}

function buildHeaders(token) {
  const headers = {
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "crust-bounty-site",
  };
  if (token) headers.Authorization = "Bearer " + token;
  return headers;
}

function safeApiPath(url) {
  try {
    const u = new URL(url);
    return u.pathname + (u.search || "");
  } catch {
    return String(url).slice(0, 120);
  }
}

function parseNextLink(linkHeader) {
  if (!linkHeader || typeof linkHeader !== "string") return null;
  const parts = linkHeader.split(/,(?=\s*<)/);
  for (const part of parts) {
    const m = part.match(/^\s*<([^>]+)>\s*(;.*)?$/);
    if (!m) continue;
    const target = m[1].trim();
    const params = m[2] || "";
    if (!/;\s*rel\s*=\s*(?:"(?:[^"]*\s)?next(?:\s[^"]*)?"|next(?:\s|;|$))/i.test(params)) continue;
    return target;
  }
  return null;
}

function formatHttpError(res, url) {
  const status = res.status;
  const target = safeApiPath(url);
  if (status === 403 || status === 429) {
    const remaining = res.headers && typeof res.headers.get === "function" ? res.headers.get("x-ratelimit-remaining") : null;
    const retryAfter = res.headers && typeof res.headers.get === "function" ? res.headers.get("retry-after") : null;
    const reset = res.headers && typeof res.headers.get === "function" ? res.headers.get("x-ratelimit-reset") : null;
    if (status === 429 || remaining === "0" || retryAfter) {
      const bits = ["GitHub API rate limit exceeded (HTTP " + status + ")"];
      if (retryAfter) bits.push("retry-after=" + retryAfter + "s");
      if (reset && /^\d+$/.test(reset.trim())) {
        bits.push("resets at " + new Date(Number(reset.trim()) * 1000).toISOString());
      }
      bits.push("on " + target);
      return bits.join(" ");
    }
  }
  return "GitHub API HTTP " + status + " for " + target;
}

async function fetchJson(url, ctx, { allow404 = false } = {}) {
  let u;
  try {
    u = new URL(url);
  } catch {
    throw new Error("Invalid GitHub API URL: " + safeApiPath(url));
  }
  if (u.origin !== GITHUB_API_ORIGIN) {
    throw new Error("Refusing to follow non-GitHub API URL origin: " + u.origin);
  }
  let res;
  try {
    res = await ctx.fetch(u.href, {
      headers: ctx.headers,
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch (err) {
    throw new Error("GitHub API network error for " + safeApiPath(u.href) + ": " + String(err.message || err));
  }
  if (allow404 && res.status === 404) {
    return { notFound: true, status: 404, data: null, nextUrl: null };
  }
  if (!res.ok) {
    throw new Error(formatHttpError(res, u.href));
  }
  let data;
  try {
    data = await res.json();
  } catch (err) {
    throw new Error("GitHub API JSON parse error for " + safeApiPath(u.href) + ": " + String(err.message || err));
  }
  const linkHeader = res.headers && typeof res.headers.get === "function" ? res.headers.get("link") : null;
  const nextUrl = parseNextLink(linkHeader);
  return { notFound: false, status: res.status, data, nextUrl };
}

async function fetchAllPages(initialUrl, ctx) {
  const items = [];
  const seen = new Set();
  let url = initialUrl;
  let pages = 0;

  while (url) {
    if (seen.has(url)) {
      throw new Error("Pagination loop detected for " + safeApiPath(initialUrl));
    }
    if (pages >= MAX_PAGES) {
      throw new Error("Pagination limit exceeded (max " + MAX_PAGES + " pages) for " + safeApiPath(initialUrl));
    }
    let parsed;
    try {
      parsed = new URL(url);
    } catch {
      throw new Error("Invalid pagination URL for " + safeApiPath(initialUrl));
    }
    if (parsed.origin !== GITHUB_API_ORIGIN) {
      throw new Error("Refusing to follow pagination link outside api.github.com: " + parsed.origin);
    }
    seen.add(url);
    pages += 1;
    const page = await fetchJson(parsed.href, ctx);
    if (!Array.isArray(page.data)) {
      throw new Error("Expected array response for " + safeApiPath(parsed.href));
    }
    for (const row of page.data) items.push(row);
    url = page.nextUrl;
  }

  return items;
}

function stripQuotedAndCode(text) {
  let s = String(text || "");
  // Strip fenced code blocks (backticks and tildes), including unclosed fences.
  s = s.replace(/```[\s\S]*?(?:```|$)/g, "\n");
  s = s.replace(/~~~[\s\S]*?(?:~~~|$)/g, "\n");
  // Strip Markdown blockquote lines.
  s = s.replace(/^[ \t]*>.*$/gm, "");
  return s;
}

function mentionsUser(text, userPattern) {
  const re = new RegExp("(?:^|[^A-Za-z0-9_-])@" + userPattern + "(?![A-Za-z0-9_-])", "i");
  return re.test(text);
}

/**
 * Determine whether a maintainer comment activates `user` (and optionally `slotId`).
 * Strips fenced code blocks and blockquotes, scopes slot mentions when `slotId` is given,
 * and rejects refusal or redirect-to-other phrasing directed at `@user`.
 */
export function isActivationForUser(body, user, slotId = null) {
  if (!user || !USER_RE.test(String(user))) return false;
  const cleaned = stripQuotedAndCode(body);
  if (!cleaned.trim()) return false;

  if (slotId) {
    const rawMentions = cleaned.match(SLOT_MENTION_RE) || [];
    const normalized = rawMentions
      .map((m) => m.replace(/[.,;:!?)\]]+$/, "").toLowerCase())
      .filter(Boolean);
    if (normalized.length > 0 && !normalized.includes(String(slotId).toLowerCase())) {
      return false;
    }
  }

  const escaped = escapeRegExp(user);
  const userBoundary = "@" + escaped + "(?![A-Za-z0-9_-])";

  // Allow optional Markdown emphasis and punctuation around activation phrases
  // (e.g. "**Activated, @TranDuy-eth** — you have the slot on #258").
  const optFmt = "[*_]*\\s*[,:—–-]?\\s*[*_]*";
  const negPrefix = "(?<!\\bnot\\s)(?<!\\bisn['’]t\\s)(?<!\\baren['’]t\\s)(?<!\\bwasn['’]t\\s)(?<!\\bhasn['’]t\\sbeen\\s)(?<!\\bhaven['’]t\\sbeen\\s)(?<!\\bnever\\s)(?<!\\bnot\\syet\\s)(?<!\\bcan['’]t\\s)(?<!\\bcannot\\s)(?<!\\bwon['’]t\\s)(?<!\\bdon['’]t\\s)";
  const positiveRes = [
    new RegExp(
      negPrefix + "\\bactivat(?:e|ed|ing)" + optFmt + "(?:(?:this|the)\\s+slot\\s+|slot\\s+[A-Za-z0-9._-]+\\s+|#\\d+\\s+)?for\\s+[*_]*" + userBoundary,
      "i"
    ),
    new RegExp(negPrefix + "\\bactivat(?:e|ed|ing)" + optFmt + userBoundary, "i"),
    new RegExp(
      "(?:^|[^A-Za-z0-9_-])" + userBoundary + "[*_]*\\s*(?:[,:—–-]\\s*)?(?:you(?:['’]re|\\s+are)|is|has\\s+been|was)\\s+(?:(?:now|officially|just|already)\\s+)?" +
        negPrefix + "[*_]*activated\\b",
      "i"
    ),
    new RegExp(
      "(?:^|[^A-Za-z0-9_-])" + userBoundary + "[*_]*\\s*[,:—–-]+\\s*[*_]*activated\\b",
      "i"
    ),
    new RegExp(
      negPrefix + "\\bassign(?:ed|ing)" + optFmt + "(?:(?:this|the)\\s+slot\\s+|slot\\s+[A-Za-z0-9._-]+\\s+|#\\d+\\s+)?to\\s+[*_]*" + userBoundary,
      "i"
    ),
  ];

  // Explicit redirect to a different @handle (e.g. "just activated for @TranDuy-eth" or "**Activated, @other**").
  const otherHandle = "@(?!" + escaped + "(?![A-Za-z0-9_-]))[A-Za-z0-9][A-Za-z0-9-]*";
  const redirectOtherRe = new RegExp(
    "(?:(?:already|just)\\s+activated" + optFmt + "(?:for\\s+[*_]*|" + "" + ")" + otherHandle + "|\\bactivat(?:e|ed|ing)" + optFmt + "(?:for\\s+[*_]*)?" + otherHandle + ")",
    "i"
  );

  // Refusal phrases directed at @<user>.
  const refusalRe = /\b(?:hold\s+off|not\s+(?:yet\s+)?[*_]*activated|isn['’]t\s+[*_]*activated|please\s+wait|don['’]t\s+start|do\s+not\s+start|stand\s+by)\b/i;

  const sentences = cleaned.split(/(?<=[.!?])\s+|\r?\n+/);
  let hasPositive = false;

  for (const rawSentence of sentences) {
    const sentence = rawSentence.trim();
    if (!sentence) continue;
    const targetsUser = mentionsUser(sentence, escaped);
    if (targetsUser) {
      if (redirectOtherRe.test(sentence)) return false;
      if (refusalRe.test(sentence)) return false;
      // Guard against negated phrases where variable words sit between negation and "activated".
      const negatedForUserRe = new RegExp(
        "\\b(?:not|never|cannot|can['’]t|won['’]t|don['’]t|isn['’]t|wasn['’]t|aren['’]t|hasn['’]t|haven['’]t)\\b[^.!?;\\n]{0,30}\\bactivat(?:e|ed|ing)\\b[^.!?;\\n]{0,40}" +
          userBoundary,
        "i"
      );
      if (negatedForUserRe.test(sentence)) return false;
      if (positiveRes.some((re) => re.test(sentence))) {
        hasPositive = true;
      }
    }
  }

  return hasPositive;
}

function emptyReport({ repo, user, issue, slot_id, pr, nowIso }) {
  return {
    schema: SCHEMA,
    repo,
    user: user || null,
    issue: issue ?? null,
    slot_id: slot_id || null,
    pr: pr ?? null,
    fork_url: null,
    pr_url: null,
    activation_comment_url: null,
    checks: {
      fork: false,
      pr_from_fork: false,
      activated: false,
      signoff: false,
    },
    details: {
      fork: "not checked",
      pr_from_fork: "not checked",
      activated: "not checked",
      signoff: "not checked",
    },
    commit_count: 0,
    unsigned_commits: [],
    eligible: false,
    errors: [],
    checked_at: nowIso,
  };
}

function cloneReport(r) {
  return {
    ...r,
    checks: { ...r.checks },
    details: { ...r.details },
    unsigned_commits: [...r.unsigned_commits],
    errors: [...r.errors],
  };
}

function isValidForkOf(repoObj, user, repo) {
  if (!repoObj || typeof repoObj !== "object") return false;
  if (repoObj.fork !== true) return false;
  if (!repoObj.owner || !sameText(repoObj.owner.login, user)) return false;
  if (!repoObj.parent || !sameText(repoObj.parent.full_name, repo)) return false;
  return true;
}

/**
 * Verify a bounty claim across all 4 fail-closed gates:
 * fork, pr_from_fork, activated, signoff.
 */
export async function verifyBountyClaim(opts = {}) {
  const repo = opts.repo || DEFAULT_REPO;
  const prNum = Number(opts.pr);
  const issueNum = opts.issue !== undefined && opts.issue !== null ? Number(opts.issue) : null;
  const slotId = opts.slot_id || opts.slot || null;
  let user = opts.user ? String(opts.user).trim() : null;
  const ledger = opts.ledger || null;
  const token = opts.token ?? "";
  const fetchImpl = opts.fetch || globalThis.fetch;
  const nowFn = opts.now || (() => Date.now());
  const nowIso = new Date(nowFn()).toISOString().replace(/\.\d{3}Z$/, "Z");
  const maintainers = new Set([
    ...MAINTAINER_LOGINS,
    ...(Array.isArray(opts.maintainers) ? opts.maintainers : [])
      .map((m) => String(m || "").trim().toLowerCase())
      .filter(Boolean),
  ]);

  const report = emptyReport({
    repo,
    user,
    issue: Number.isInteger(issueNum) && issueNum > 0 ? issueNum : null,
    slot_id: slotId,
    pr: Number.isInteger(prNum) && prNum > 0 ? prNum : null,
    nowIso,
  });

  if (!REPO_RE.test(repo)) {
    report.errors.push("Invalid repository identifier: " + repo);
    return report;
  }
  if (!Number.isInteger(prNum) || prNum <= 0) {
    report.errors.push("Invalid pull request number");
    return report;
  }
  if (slotId && !SLOT_ID_RE.test(slotId)) {
    report.errors.push("Invalid slot_id");
    return report;
  }
  if (user && !USER_RE.test(user)) {
    report.errors.push("Invalid GitHub username");
    return report;
  }

  // Optional ledger cross-check and slot-derived defaults.
  let slotObj = null;
  if (slotId && ledger && Array.isArray(ledger.slots)) {
    slotObj = ledger.slots.find((s) => s.slot_id === slotId) || null;
  }
  let resolvedIssue = report.issue;
  if (slotObj && resolvedIssue === null && Number.isInteger(Number(slotObj.issue)) && Number(slotObj.issue) > 0) {
    resolvedIssue = Number(slotObj.issue);
    report.issue = resolvedIssue;
  }
  if (!user && slotObj && slotObj.contributor) {
    user = String(slotObj.contributor).trim();
    report.user = user;
  }
  if (resolvedIssue === null) {
    report.errors.push("Issue number is required");
    return report;
  }

  const ctx = { fetch: fetchImpl, headers: buildHeaders(token) };
  const repoCache = new Map();

  async function probeRepo(fullName, { allow404 = false } = {}) {
    const key = fullName.toLowerCase();
    if (repoCache.has(key)) return repoCache.get(key);
    const url = GITHUB_API_ORIGIN + "/repos/" + fullName.split("/").map(encodeURIComponent).join("/");
    const res = await fetchJson(url, ctx, { allow404 });
    if (!res.notFound) {
      repoCache.set(key, res.data);
      return res.data;
    }
    repoCache.set(key, null);
    return null;
  }

  const [ownerName, repoName] = repo.split("/");

  // Fetch PR first (used for Gate 2, Gate 1 candidate probe, and optional user inference).
  let prData = null;
  try {
    const prUrl =
      GITHUB_API_ORIGIN +
      "/repos/" +
      encodeURIComponent(ownerName) +
      "/" +
      encodeURIComponent(repoName) +
      "/pulls/" +
      prNum;
    const res = await fetchJson(prUrl, ctx);
    prData = res.data;
    report.pr_url = prData && prData.html_url ? prData.html_url : "https://github.com/" + repo + "/pull/" + prNum;
    if (!user && prData && prData.user && prData.user.login) {
      user = String(prData.user.login).trim();
      report.user = user;
    }
  } catch (err) {
    const msg = String(err.message || err);
    report.errors.push(msg);
    report.details.pr_from_fork = "Failed to fetch PR #" + prNum + ": " + msg;
    report.details.fork = "Cannot confirm fork without user/PR metadata: " + msg;
  }

  if (!user) {
    if (!report.errors.length) report.errors.push("Unable to determine claimant GitHub username");
    report.details.fork = "missing claimant username";
    report.details.pr_from_fork = "missing claimant username";
    report.details.activated = "missing claimant username";
    report.details.signoff = "missing claimant username";
    return report;
  }

  // Gate 1: fork
  try {
    let forkFound = null;
    const probed = new Set();

    // Candidate 1: PR head repo full_name (if non-null and owned by user)
    if (
      prData &&
      prData.head &&
      prData.head.repo &&
      prData.head.repo.full_name &&
      prData.head.repo.owner &&
      sameText(prData.head.repo.owner.login, user)
    ) {
      const full = prData.head.repo.full_name;
      probed.add(full.toLowerCase());
      const info = await probeRepo(full, { allow404: true });
      if (isValidForkOf(info, user, repo)) {
        forkFound = info;
      }
    }

    // Candidate 2: default fork path /repos/{user}/{repoName}
    if (!forkFound) {
      const defaultFull = user + "/" + repoName;
      if (!probed.has(defaultFull.toLowerCase())) {
        probed.add(defaultFull.toLowerCase());
        const info = await probeRepo(defaultFull, { allow404: true });
        if (isValidForkOf(info, user, repo)) {
          forkFound = info;
        }
      }
    }

    // Candidate 3: paginated /repos/{repo}/forks fallback (renamed forks)
    if (!forkFound) {
      const forksUrl =
        GITHUB_API_ORIGIN +
        "/repos/" +
        encodeURIComponent(ownerName) +
        "/" +
        encodeURIComponent(repoName) +
        "/forks?per_page=" +
        PER_PAGE;
      const forks = await fetchAllPages(forksUrl, ctx);
      for (const f of forks) {
        if (!f || !f.owner || !sameText(f.owner.login, user)) continue;
        if (f.parent && isValidForkOf(f, user, repo)) {
          forkFound = f;
          break;
        }
        if (f.full_name) {
          const info = await probeRepo(f.full_name, { allow404: true });
          if (isValidForkOf(info, user, repo)) {
            forkFound = info;
            break;
          }
        }
      }
    }

    if (forkFound) {
      report.checks.fork = true;
      report.fork_url = forkFound.html_url || "https://github.com/" + forkFound.full_name;
      report.details.fork = "verified fork " + forkFound.full_name + " of " + repo;
    } else {
      report.checks.fork = false;
      report.details.fork = "no valid fork of " + repo + " owned by @" + user + " found";
    }
  } catch (err) {
    const msg = String(err.message || err);
    report.checks.fork = false;
    report.details.fork = "fork check error: " + msg;
    report.errors.push(msg);
  }

  // Gate 2: pr_from_fork
  if (prData) {
    try {
      const prAuthor = prData.user && prData.user.login;
      const baseRepo = prData.base && prData.base.repo && prData.base.repo.full_name;
      const headRepo = prData.head && prData.head.repo;

      if (!sameText(prAuthor, user)) {
        report.checks.pr_from_fork = false;
        report.details.pr_from_fork = "PR #" + prNum + " author @" + (prAuthor || "?") + " does not match @" + user;
      } else if (!sameText(baseRepo, repo)) {
        report.checks.pr_from_fork = false;
        report.details.pr_from_fork = "PR #" + prNum + " targets " + (baseRepo || "?") + ", expected " + repo;
      } else if (!headRepo) {
        report.checks.pr_from_fork = false;
        report.details.pr_from_fork = "PR #" + prNum + " head repository is unavailable (fork deleted or detached)";
      } else if (headRepo.fork !== true) {
        report.checks.pr_from_fork = false;
        report.details.pr_from_fork = "PR #" + prNum + " head repository " + headRepo.full_name + " is not a fork";
      } else if (!headRepo.owner || !sameText(headRepo.owner.login, user)) {
        report.checks.pr_from_fork = false;
        report.details.pr_from_fork =
          "PR #" + prNum + " head repository owner @" + (headRepo.owner && headRepo.owner.login ? headRepo.owner.login : "?") + " does not match @" + user;
      } else {
        const headFull = headRepo.full_name;
        const fullInfo = headFull ? await probeRepo(headFull, { allow404: true }) : null;
        if (isValidForkOf(fullInfo, user, repo)) {
          report.checks.pr_from_fork = true;
          if (!report.fork_url) report.fork_url = fullInfo.html_url || "https://github.com/" + fullInfo.full_name;
          report.details.pr_from_fork = "PR #" + prNum + " opened by @" + user + " from fork " + fullInfo.full_name;
        } else {
          report.checks.pr_from_fork = false;
          report.details.pr_from_fork =
            "PR #" + prNum + " head repository " + (headFull || "?") + " does not have parent " + repo;
        }
      }
    } catch (err) {
      const msg = String(err.message || err);
      report.checks.pr_from_fork = false;
      report.details.pr_from_fork = "PR fork verification error: " + msg;
      report.errors.push(msg);
    }
  }

  // Gate 3: activated
  try {
    let ledgerFailed = false;
    if (slotObj) {
      if (Number(slotObj.issue) !== Number(resolvedIssue)) {
        report.checks.activated = false;
        report.details.activated =
          "slot " + slotObj.slot_id + " belongs to issue #" + slotObj.issue + ", not #" + resolvedIssue;
        ledgerFailed = true;
      } else if (slotObj.contributor && !sameText(slotObj.contributor, user)) {
        report.checks.activated = false;
        report.details.activated =
          "slot " + slotObj.slot_id + " is assigned to @" + slotObj.contributor + ", not @" + user;
        ledgerFailed = true;
      }
    }

    if (!ledgerFailed) {
      const issueUrl =
        GITHUB_API_ORIGIN +
        "/repos/" +
        encodeURIComponent(ownerName) +
        "/" +
        encodeURIComponent(repoName) +
        "/issues/" +
        resolvedIssue;
      const issueRes = await fetchJson(issueUrl, ctx);
      const issueData = issueRes.data;
      if (issueData && Object.prototype.hasOwnProperty.call(issueData, "pull_request") && issueData.pull_request) {
        report.checks.activated = false;
        report.details.activated = "#" + resolvedIssue + " is a pull request, not a bounty issue";
      } else {
        const commentsUrl = issueUrl + "/comments?per_page=" + PER_PAGE;
        const comments = await fetchAllPages(commentsUrl, ctx);
        let matchedComment = null;
        for (const c of comments) {
          if (!c || typeof c !== "object") continue;
          const author = c.user && c.user.login ? String(c.user.login) : "";
          const assoc = String(c.author_association || "").toUpperCase();
          const authorized = ALLOWED_ASSOCIATIONS.has(assoc) || maintainers.has(author.toLowerCase());
          if (!authorized) continue;
          if (isActivationForUser(c.body || "", user, slotId)) {
            matchedComment = c;
            break;
          }
        }
        if (matchedComment) {
          report.checks.activated = true;
          report.activation_comment_url = matchedComment.html_url || null;
          report.details.activated =
            "activated for @" +
            user +
            " by @" +
            ((matchedComment.user && matchedComment.user.login) || "maintainer") +
            " (" +
            String(matchedComment.author_association || "ALLOWLIST").toUpperCase() +
            ")";
        } else {
          report.checks.activated = false;
          report.details.activated =
            "no authorized maintainer activation comment found for @" + user + " on #" + resolvedIssue;
        }
      }
    }
  } catch (err) {
    const msg = String(err.message || err);
    report.checks.activated = false;
    report.details.activated = "activation check error: " + msg;
    report.errors.push(msg);
  }

  // Gate 4: signoff
  try {
    const commitsUrl =
      GITHUB_API_ORIGIN +
      "/repos/" +
      encodeURIComponent(ownerName) +
      "/" +
      encodeURIComponent(repoName) +
      "/pulls/" +
      prNum +
      "/commits?per_page=" +
      PER_PAGE;
    const commits = await fetchAllPages(commitsUrl, ctx);
    report.commit_count = commits.length;
    if (commits.length === 0) {
      report.checks.signoff = false;
      report.details.signoff = "PR #" + prNum + " has 0 commits";
    } else {
      const unsigned = [];
      for (const c of commits) {
        const msg = c && c.commit && typeof c.commit.message === "string" ? c.commit.message : "";
        if (!SIGNOFF_RE.test(msg)) {
          unsigned.push(c && c.sha ? String(c.sha) : "unknown");
        }
      }
      report.unsigned_commits = unsigned;
      if (unsigned.length === 0) {
        report.checks.signoff = true;
        report.details.signoff =
          "all " + commits.length + " commit" + (commits.length === 1 ? "" : "s") + " signed off";
      } else {
        report.checks.signoff = false;
        report.details.signoff =
          unsigned.length +
          " of " +
          commits.length +
          " commit" +
          (commits.length === 1 ? "" : "s") +
          " missing Signed-off-by trailer";
      }
    }
  } catch (err) {
    const msg = String(err.message || err);
    report.checks.signoff = false;
    report.details.signoff = "commit sign-off check error: " + msg;
    report.errors.push(msg);
  }

  report.eligible =
    report.checks.fork === true &&
    report.checks.pr_from_fork === true &&
    report.checks.activated === true &&
    report.checks.signoff === true &&
    report.errors.length === 0;

  return report;
}

/**
 * Create a bounded TTL-cached claim verifier. Never caches reports with errors.
 */
export function createClaimVerifier(opts = {}) {
  const cacheTtlMs = Number(opts.cacheTtlMs ?? DEFAULT_CACHE_TTL_MS);
  const cacheMax = Number(opts.cacheMax ?? DEFAULT_CACHE_MAX);
  const nowFn = opts.now || (() => Date.now());
  const cache = new Map();

  async function verify(params = {}) {
    const repo = params.repo || opts.repo || DEFAULT_REPO;
    const key = [
      String(repo).toLowerCase(),
      String(params.issue ?? ""),
      String(params.slot_id || params.slot || "").toLowerCase(),
      String(params.pr ?? ""),
      String(params.user || "").toLowerCase(),
    ].join("|");

    const now = nowFn();
    if (!params.refresh && cacheTtlMs > 0 && cache.has(key)) {
      const entry = cache.get(key);
      if (now - entry.at < cacheTtlMs) {
        return cloneReport(entry.report);
      }
      cache.delete(key);
    }

    const report = await verifyBountyClaim({
      ...opts,
      ...params,
      repo,
      now: nowFn,
    });

    // Fail-closed rule: never cache reports with API/network errors.
    if (cacheTtlMs > 0 && cacheMax > 0 && report.errors.length === 0) {
      if (cache.size >= cacheMax) {
        const oldestKey = cache.keys().next().value;
        if (oldestKey !== undefined) cache.delete(oldestKey);
      }
      cache.set(key, { at: now, report: cloneReport(report) });
    }

    return report;
  }

  return { verify, cache };
}

/**
 * Parse and validate query parameters for GET /api/verify-claim(.svg).
 */
export function parseClaimQuery(searchParams, ledger) {
  const prRaw = (searchParams.get("pr") || "").trim();
  const slotRaw = (searchParams.get("slot") || "").trim();
  const issueRaw = (searchParams.get("issue") || "").trim();
  const userRaw = (searchParams.get("user") || "").trim();
  const formatRaw = (searchParams.get("format") || "").trim().toLowerCase();
  const refreshRaw = (searchParams.get("refresh") || "").trim().toLowerCase();

  if (!prRaw || !POS_INT_RE.test(prRaw)) {
    return { ok: false, status: 400, error: "pr must be a positive integer" };
  }
  if (!slotRaw && !issueRaw) {
    return { ok: false, status: 400, error: "slot or issue is required" };
  }
  if (slotRaw && !SLOT_ID_RE.test(slotRaw)) {
    return { ok: false, status: 400, error: "invalid slot id" };
  }
  if (issueRaw && !POS_INT_RE.test(issueRaw)) {
    return { ok: false, status: 400, error: "issue must be a positive integer" };
  }
  if (userRaw && !USER_RE.test(userRaw)) {
    return { ok: false, status: 400, error: "invalid GitHub username" };
  }
  if (formatRaw && formatRaw !== "json" && formatRaw !== "svg") {
    return { ok: false, status: 400, error: "format must be json or svg" };
  }

  let slotObj = null;
  let resolvedIssue = issueRaw ? Number(issueRaw) : null;
  if (slotRaw) {
    const slots = ledger && Array.isArray(ledger.slots) ? ledger.slots : [];
    slotObj = slots.find((s) => s.slot_id === slotRaw) || null;
    if (!slotObj) {
      return { ok: false, status: 404, error: "unknown slot", slot_id: slotRaw };
    }
    if (resolvedIssue !== null && Number(slotObj.issue) !== resolvedIssue) {
      return {
        ok: false,
        status: 400,
        error: "slot " + slotRaw + " belongs to issue #" + slotObj.issue + ", not #" + resolvedIssue,
      };
    }
    resolvedIssue = Number(slotObj.issue);
  }

  return {
    ok: true,
    params: {
      pr: Number(prRaw),
      slot_id: slotObj ? slotObj.slot_id : null,
      issue: resolvedIssue,
      user: userRaw || null,
      format: formatRaw || "json",
      refresh: refreshRaw === "1" || refreshRaw === "true",
    },
  };
}

/**
 * Render an accessible dark/accent SVG badge matching the Crust palette.
 * Properly XML-escaped with zero external references.
 */
export function renderClaimBadgeSvg(report) {
  const safeReport = report && typeof report === "object" ? report : {};
  const checks = safeReport.checks || {};
  const errors = Array.isArray(safeReport.errors) ? safeReport.errors : [];
  const passedCount = ["fork", "pr_from_fork", "activated", "signoff"].filter(
    (k) => checks[k] === true
  ).length;

  let statusText;
  let accent;
  let textColor;
  if (errors.length > 0) {
    statusText = "error";
    accent = "#f87171";
    textColor = "#09090b";
  } else if (safeReport.eligible === true && passedCount === 4) {
    statusText = "eligible (4/4)";
    accent = "#14F195";
    textColor = "#09090b";
  } else {
    statusText = "ineligible (" + passedCount + "/4)";
    accent = "#fbbf24";
    textColor = "#09090b";
  }

  const label = "crust claim";
  const labelW = Math.round(label.length * 6.8 + 20);
  const statusW = Math.round(statusText.length * 6.9 + 20);
  const totalW = labelW + statusW;
  const height = 22;
  const aria = escapeXml(label + ": " + statusText);
  const escapedLabel = escapeXml(label);
  const escapedStatus = escapeXml(statusText);

  return (
    '<svg xmlns="http://www.w3.org/2000/svg" width="' +
    totalW +
    '" height="' +
    height +
    '" viewBox="0 0 ' +
    totalW +
    " " +
    height +
    '" role="img" aria-label="' +
    aria +
    '">' +
    "<title>" +
    aria +
    "</title>" +
    '<clipPath id="r"><rect width="' +
    totalW +
    '" height="' +
    height +
    '" rx="4" fill="#fff"/></clipPath>' +
    '<g clip-path="url(#r)">' +
    '<rect width="' +
    labelW +
    '" height="' +
    height +
    '" fill="#09090b"/>' +
    '<rect x="' +
    labelW +
    '" width="' +
    statusW +
    '" height="' +
    height +
    '" fill="' +
    accent +
    '"/>' +
    "</g>" +
    '<rect x="0.5" y="0.5" width="' +
    (totalW - 1) +
    '" height="' +
    (height - 1) +
    '" rx="3.5" fill="none" stroke="#27272a"/>' +
    '<g font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" font-size="11" font-weight="600" text-anchor="middle">' +
    '<text x="' +
    (labelW / 2).toFixed(1) +
    '" y="14.5" fill="#fafafa">' +
    escapedLabel +
    "</text>" +
    '<text x="' +
    (labelW + statusW / 2).toFixed(1) +
    '" y="14.5" fill="' +
    textColor +
    '">' +
    escapedStatus +
    "</text>" +
    "</g>" +
    "</svg>"
  );
}
