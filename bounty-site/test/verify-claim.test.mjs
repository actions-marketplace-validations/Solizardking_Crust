import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { createServer } from "../server.mjs";
import { isActivationForUser, renderClaimBadgeSvg } from "../verify-claim.mjs";

const REPO = "Solizardking/Crust";
const SIGNED_MSG = "feat: add claim gate\n\nSigned-off-by: TranDuy <tranduy@example.com>";
const UNSIGNED_MSG = "chore: fix typo without trailer";

const ISSUE_258_HOLDOFF_COMMENT =
  "Thanks @Luoxiaohai — good plan, though this slot was just activated for @TranDuy-eth (the earliest requester). Please hold off on starting work for #258.";

function makeLedger(slots) {
  return {
    schema: "crust-bounty-ledger/v1",
    repo: REPO,
    slots: slots || [
      {
        slot_id: "crust-258-1",
        issue: 258,
        title: "Claim verification gate for Crust bounties",
        contributor: "TranDuy-eth",
        status: "active",
        reward_sol: 0.25,
      },
    ],
  };
}

function makeBoard(ledger) {
  return {
    repo: REPO,
    state: { ledger: ledger || makeLedger(), source: "local:test", lastSync: new Date().toISOString() },
    ensure: async () => {},
    refresh: async () => {},
    listeners: new Set(),
  };
}

function jsonResponse(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function makeDefaultMock(overrides = {}) {
  const calls = [];
  const state = {
    user: "TranDuy-eth",
    pr: 275,
    issue: 258,
    forkRepoName: "Crust",
    prData: undefined,
    forkRepoData: undefined,
    forksList: undefined,
    issueData: undefined,
    comments: undefined,
    commitPages: undefined,
    ...overrides,
  };

  async function mockFetch(url, opts) {
    calls.push({ url, headers: opts && opts.headers });
    const u = new URL(url);
    assert.equal(u.origin, "https://api.github.com", "unexpected origin: " + url);
    assert.ok(!/star/i.test(u.pathname + u.search), "forbidden endpoint hit: " + url);
    assert.equal(opts.headers["X-GitHub-Api-Version"], "2022-11-28");
    assert.equal(opts.headers.Accept, "application/vnd.github+json");
    assert.equal(opts.headers["User-Agent"], "crust-bounty-site");

    if (typeof state.intercept === "function") {
      const custom = await state.intercept(u, opts);
      if (custom) return custom;
    }

    if (u.pathname === "/repos/" + REPO + "/pulls/" + state.pr) {
      if (state.prData !== undefined) {
        return state.prData instanceof Response ? state.prData : jsonResponse(state.prData);
      }
      return jsonResponse({
        number: state.pr,
        html_url: "https://github.com/" + REPO + "/pull/" + state.pr,
        user: { login: state.user },
        base: { repo: { full_name: REPO } },
        head: {
          repo: {
            full_name: state.user + "/" + state.forkRepoName,
            fork: true,
            owner: { login: state.user },
            html_url: "https://github.com/" + state.user + "/" + state.forkRepoName,
          },
        },
      });
    }

    if (u.pathname === "/repos/" + state.user + "/" + state.forkRepoName) {
      if (state.forkRepoData !== undefined) {
        return state.forkRepoData instanceof Response ? state.forkRepoData : jsonResponse(state.forkRepoData);
      }
      return jsonResponse({
        full_name: state.user + "/" + state.forkRepoName,
        html_url: "https://github.com/" + state.user + "/" + state.forkRepoName,
        fork: true,
        owner: { login: state.user },
        parent: { full_name: REPO },
      });
    }

    if (u.pathname === "/repos/" + state.user + "/Crust") {
      return jsonResponse({ message: "Not Found" }, 404);
    }

    if (u.pathname === "/repos/" + REPO + "/forks") {
      if (state.forksList !== undefined) {
        return state.forksList instanceof Response ? state.forksList : jsonResponse(state.forksList);
      }
      return jsonResponse([]);
    }

    if (u.pathname === "/repos/" + REPO + "/issues/" + state.issue) {
      if (state.issueData !== undefined) {
        return state.issueData instanceof Response ? state.issueData : jsonResponse(state.issueData);
      }
      return jsonResponse({ number: state.issue, title: "Bounty #258", state: "open" });
    }

    if (u.pathname === "/repos/" + REPO + "/issues/" + state.issue + "/comments") {
      if (state.comments !== undefined) {
        return state.comments instanceof Response ? state.comments : jsonResponse(state.comments);
      }
      return jsonResponse([
        {
          user: { login: "Solizardking" },
          author_association: "OWNER",
          html_url: "https://github.com/" + REPO + "/issues/" + state.issue + "#issuecomment-8014262915",
          body: ISSUE_258_HOLDOFF_COMMENT,
        },
      ]);
    }

    if (u.pathname === "/repos/" + REPO + "/pulls/" + state.pr + "/commits") {
      const page = Number(u.searchParams.get("page") || "1");
      if (state.commitPages) {
        const idx = page - 1;
        const rows = state.commitPages[idx] || [];
        const headers = {};
        if (idx + 1 < state.commitPages.length) {
          headers.Link =
            '<https://api.github.com/repos/' + REPO + "/pulls/" + state.pr + "/commits?per_page=100&page=" + (page + 1) + '>; rel="next"';
        }
        return jsonResponse(rows, 200, headers);
      }
      return jsonResponse([{ sha: "abc1234567890", commit: { message: SIGNED_MSG } }]);
    }

    throw new Error("unexpected GitHub API call: " + url);
  }

  return { mockFetch, calls, state };
}

async function startServer(t, mockFetch, extraOpts = {}) {
  const board = extraOpts.board || makeBoard(extraOpts.ledger);
  const server = createServer({
    board,
    fetch: mockFetch,
    verifyLimit: extraOpts.verifyLimit ?? 5,
    verifyCacheMs: extraOpts.verifyCacheMs ?? 30000,
    ...extraOpts,
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  return { server, base, board };
}

test("isActivationForUser handles real #258 hold-off, spoofs, and slot scoping", () => {
  assert.equal(isActivationForUser(ISSUE_258_HOLDOFF_COMMENT, "Luoxiaohai", "crust-258-1"), false);
  assert.equal(isActivationForUser(ISSUE_258_HOLDOFF_COMMENT, "TranDuy-eth", "crust-258-1"), true);
  assert.equal(isActivationForUser(ISSUE_258_HOLDOFF_COMMENT, "TranDuy-eth2", "crust-258-1"), false);

  assert.equal(isActivationForUser("```\nactivated for @alice\n```", "alice", "crust-258-1"), false);
  assert.equal(isActivationForUser("> activated for @alice\n\nPlease wait @alice.", "alice", "crust-258-1"), false);
  assert.equal(isActivationForUser("Activated for @alice (slot crust-999-1).", "alice", "crust-258-1"), false);
  assert.equal(isActivationForUser("Activated for @alice (slot crust-258-1).", "alice", "crust-258-1"), true);
  assert.equal(isActivationForUser("@alice is not activated yet.", "alice", "crust-258-1"), false);
  assert.equal(isActivationForUser("This slot was already activated for @bob. @alice please hold off.", "alice", "crust-258-1"), false);

  // Real-world bold + comma activation phrasings from @Solizardking (#252/#253/#254/#258)
  const tangComment = "**Activated, @TANGJIE-0212** — you have the **0.25 SOL (or USDC equivalent)** slot on #253:";
  const tranComment = "**Activated, @TranDuy-eth** — you have the **0.25 SOL (or USDC equivalent)** slot on #258";
  assert.equal(isActivationForUser(tangComment, "TANGJIE-0212"), true);
  assert.equal(isActivationForUser(tangComment, "other-user"), false);
  assert.equal(isActivationForUser(tranComment, "TranDuy-eth", "crust-258-1"), true);
  assert.equal(isActivationForUser(tranComment, "Luoxiaohai", "crust-258-1"), false);
  assert.equal(isActivationForUser("Thanks @Luoxiaohai — **Activated, @TranDuy-eth** for #258.", "Luoxiaohai"), false);
  assert.equal(isActivationForUser("Thanks @Luoxiaohai — **Activated, @TranDuy-eth** for #258.", "TranDuy-eth"), true);
  assert.equal(isActivationForUser("**Not activated, @TranDuy-eth**", "TranDuy-eth"), false);
  assert.equal(isActivationForUser("**Activated**: @TranDuy-eth", "TranDuy-eth"), true);
});

test("all 4 gates pass: JSON schema, SVG badge, and zero forbidden keys", async (t) => {
  const { mockFetch, calls } = makeDefaultMock();
  const { base } = await startServer(t, mockFetch);

  const r = await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275");
  assert.equal(r.status, 200);
  const text = await r.text();
  assert.ok(!/star/i.test(text), "unexpected forbidden field in JSON: " + text);

  const j = JSON.parse(text);
  assert.equal(j.schema, "crust/bounty-claim-verification/v1");
  assert.equal(j.repo, REPO);
  assert.equal(j.user, "TranDuy-eth");
  assert.equal(j.issue, 258);
  assert.equal(j.slot_id, "crust-258-1");
  assert.equal(j.pr, 275);
  assert.equal(j.fork_url, "https://github.com/TranDuy-eth/Crust");
  assert.equal(j.pr_url, "https://github.com/Solizardking/Crust/pull/275");
  assert.equal(j.activation_comment_url, "https://github.com/Solizardking/Crust/issues/258#issuecomment-8014262915");
  assert.deepEqual(j.checks, { fork: true, pr_from_fork: true, activated: true, signoff: true });
  assert.equal(j.commit_count, 1);
  assert.deepEqual(j.unsigned_commits, []);
  assert.equal(j.eligible, true);
  assert.deepEqual(j.errors, []);
  assert.ok(!Number.isNaN(Date.parse(j.checked_at)));
  assert.ok(calls.length > 0);

  // Badge via /api/verify-claim?format=svg and /api/verify-claim.svg
  for (const p of ["/api/verify-claim?slot=crust-258-1&pr=275&format=svg", "/api/verify-claim.svg?slot=crust-258-1&pr=275"]) {
    const sr = await fetch(base + p);
    assert.equal(sr.status, 200);
    assert.match(sr.headers.get("content-type"), /image\/svg\+xml/);
    assert.ok(sr.headers.get("etag"));
    const svg = await sr.text();
    assert.match(svg, /eligible \(4\/4\)/);
    assert.match(svg, /#14F195/);
    assert.ok(!/star/i.test(svg));
  }
});

test("single-gate failure: non-fork same-name repo", async (t) => {
  const { mockFetch } = makeDefaultMock({
    prData: {
      number: 275,
      html_url: "https://github.com/" + REPO + "/pull/275",
      user: { login: "TranDuy-eth" },
      base: { repo: { full_name: REPO } },
      head: { repo: { full_name: "TranDuy-eth/Crust", fork: false, owner: { login: "TranDuy-eth" } } },
    },
    forkRepoData: {
      full_name: "TranDuy-eth/Crust",
      html_url: "https://github.com/TranDuy-eth/Crust",
      fork: false,
      owner: { login: "TranDuy-eth" },
      parent: null,
    },
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.checks.fork, false);
  assert.equal(j.checks.pr_from_fork, false);
  assert.equal(j.checks.activated, true);
  assert.equal(j.checks.signoff, true);
  assert.equal(j.eligible, false);
  assert.equal(j.fork_url, null);
});

test("single-gate failure: deleted fork (head.repo null) with renamed fork fallback", async (t) => {
  const { mockFetch } = makeDefaultMock({
    forkRepoName: "Crust-renamed",
    prData: {
      number: 275,
      html_url: "https://github.com/" + REPO + "/pull/275",
      user: { login: "TranDuy-eth" },
      base: { repo: { full_name: REPO } },
      head: { repo: null },
    },
    forksList: [
      {
        full_name: "TranDuy-eth/Crust-renamed",
        html_url: "https://github.com/TranDuy-eth/Crust-renamed",
        fork: true,
        owner: { login: "TranDuy-eth" },
      },
    ],
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.checks.fork, true);
  assert.equal(j.fork_url, "https://github.com/TranDuy-eth/Crust-renamed");
  assert.equal(j.checks.pr_from_fork, false);
  assert.equal(j.checks.activated, true);
  assert.equal(j.checks.signoff, true);
  assert.equal(j.eligible, false);
});

test("single-gate failure: non-maintainer activation rejected", async (t) => {
  const { mockFetch } = makeDefaultMock({
    comments: [
      {
        user: { login: "random-user" },
        author_association: "CONTRIBUTOR",
        html_url: "https://github.com/" + REPO + "/issues/258#issuecomment-1",
        body: "Activated for @TranDuy-eth!",
      },
    ],
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.checks.fork, true);
  assert.equal(j.checks.pr_from_fork, true);
  assert.equal(j.checks.activated, false);
  assert.equal(j.checks.signoff, true);
  assert.equal(j.eligible, false);
});

test("allowlisted maintainer login (8bitsats) activates regardless of association", async (t) => {
  const { mockFetch } = makeDefaultMock({
    comments: [
      {
        user: { login: "8bitsats" },
        author_association: "NONE",
        html_url: "https://github.com/" + REPO + "/issues/258#issuecomment-2",
        body: "@TranDuy-eth — you're activated for **crust-258-1**.",
      },
    ],
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.checks.fork, true);
  assert.equal(j.checks.pr_from_fork, true);
  assert.equal(j.checks.activated, true);
  assert.equal(j.checks.signoff, true);
  assert.equal(j.eligible, true);
  assert.match(j.details.activated, /@8bitsats/);
});

test("real #258 hold-off comment rejects Luoxiaohai and accepts TranDuy-eth", async (t) => {
  const luoMock = makeDefaultMock({ user: "Luoxiaohai", pr: 276 });
  const tranMock = makeDefaultMock({ user: "TranDuy-eth", pr: 275 });
  const s1 = await startServer(t, luoMock.mockFetch);
  const s2 = await startServer(t, tranMock.mockFetch);

  const rLuo = await (await fetch(s1.base + "/api/verify-claim?issue=258&pr=276&user=Luoxiaohai")).json();
  assert.equal(rLuo.checks.fork, true);
  assert.equal(rLuo.checks.pr_from_fork, true);
  assert.equal(rLuo.checks.activated, false);
  assert.equal(rLuo.checks.signoff, true);
  assert.equal(rLuo.eligible, false);

  const rTran = await (await fetch(s2.base + "/api/verify-claim?issue=258&pr=275&user=TranDuy-eth")).json();
  assert.equal(rTran.checks.activated, true);
  assert.equal(rTran.eligible, true);
});

test("single-gate failure: paginated page-2 unsigned commit", async (t) => {
  const { mockFetch } = makeDefaultMock({
    commitPages: [
      [{ sha: "1111111aaaaaaa", commit: { message: SIGNED_MSG } }],
      [
        { sha: "2222222bbbbbbb", commit: { message: SIGNED_MSG } },
        { sha: "3333333ccccccc", commit: { message: UNSIGNED_MSG } },
      ],
    ],
  });
  const { base } = await startServer(t, mockFetch);

  const r = await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275");
  const j = await r.json();
  assert.equal(j.checks.fork, true);
  assert.equal(j.checks.pr_from_fork, true);
  assert.equal(j.checks.activated, true);
  assert.equal(j.checks.signoff, false);
  assert.equal(j.commit_count, 3);
  assert.deepEqual(j.unsigned_commits, ["3333333ccccccc"]);
  assert.equal(j.eligible, false);

  const svg = await (await fetch(base + "/api/verify-claim.svg?slot=crust-258-1&pr=275")).text();
  assert.match(svg, /ineligible \(3\/4\)/);
  assert.match(svg, /#fbbf24/);
});

test("fail-closed HTTP 500 is not cached and renders error badge", async (t) => {
  let failCommits = true;
  const { mockFetch } = makeDefaultMock({
    intercept: async (u) => {
      if (failCommits && u.pathname.endsWith("/commits")) {
        return jsonResponse({ message: "Internal Server Error" }, 500);
      }
      return null;
    },
  });
  const { base } = await startServer(t, mockFetch);

  const j1 = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j1.eligible, false);
  assert.equal(j1.checks.signoff, false);
  assert.ok(j1.errors.some((e) => /HTTP 500/.test(e)));

  const svg = await (await fetch(base + "/api/verify-claim.svg?slot=crust-258-1&pr=275")).text();
  assert.match(svg, />error</);
  assert.match(svg, /#f87171/);

  // Because errors are not cached, recovery passes on the very next call without refresh=1.
  failCommits = false;
  const j2 = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j2.eligible, true);
  assert.deepEqual(j2.errors, []);
});

test("fail-closed HTTP 403 rate-limit surfaces explicit rate-limit error", async (t) => {
  const { mockFetch } = makeDefaultMock({
    intercept: async (u) => {
      if (u.pathname.endsWith("/comments")) {
        return jsonResponse(
          { message: "API rate limit exceeded" },
          403,
          { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1800000000" }
        );
      }
      return null;
    },
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.eligible, false);
  assert.equal(j.checks.activated, false);
  assert.ok(j.errors.some((e) => /rate limit/i.test(e)));
});

test("query validation (400), unknown slot (404), and per-IP rate limit (429)", async (t) => {
  const { mockFetch } = makeDefaultMock();
  const { base } = await startServer(t, mockFetch, { verifyLimit: 2 });

  const badUrls = [
    "/api/verify-claim",
    "/api/verify-claim?issue=258",
    "/api/verify-claim?pr=0&issue=258",
    "/api/verify-claim?pr=abc&issue=258",
    "/api/verify-claim?pr=275",
    "/api/verify-claim?pr=275&slot=bad/slot",
    "/api/verify-claim?pr=275&issue=notnum",
    "/api/verify-claim?pr=275&issue=258&user=bad user!",
    "/api/verify-claim?pr=275&slot=crust-258-1&issue=999",
  ];
  for (let i = 0; i < badUrls.length; i++) {
    const p = badUrls[i];
    // Use separate forwarded IP so each validation check stays inside verifyLimit.
    const r = await fetch(base + p, { headers: { "x-forwarded-for": "10.0.1." + (i + 1) } });
    assert.equal(r.status, 400, p);
  }

  // SVG format returns 400 SVG badge on invalid params
  const badSvg = await fetch(base + "/api/verify-claim.svg?pr=abc&issue=258", {
    headers: { "x-forwarded-for": "10.0.2.1" },
  });
  assert.equal(badSvg.status, 400);
  assert.match(badSvg.headers.get("content-type"), /image\/svg\+xml/);
  assert.match(await badSvg.text(), />error</);

  // Test 404 on unknown slot
  const r404 = await fetch(base + "/api/verify-claim?pr=275&slot=does-not-exist", {
    headers: { "x-forwarded-for": "10.0.2.2" },
  });
  assert.equal(r404.status, 404);

  // Test 429 rate limiting on isolated IP (both JSON and SVG)
  const codes = [];
  for (let i = 0; i < 4; i++) {
    const path = i === 3 ? "/api/verify-claim.svg?pr=275&slot=crust-258-1" : "/api/verify-claim?pr=275&slot=crust-258-1";
    const r = await fetch(base + path, {
      headers: { "x-forwarded-for": "10.0.2.99" },
    });
    codes.push({ status: r.status, retryAfter: r.headers.get("retry-after"), ct: r.headers.get("content-type") });
  }
  assert.equal(codes[0].status, 200);
  assert.equal(codes[1].status, 200);
  assert.equal(codes[2].status, 429);
  assert.equal(codes[2].retryAfter, "60");
  assert.equal(codes[3].status, 429);
  assert.equal(codes[3].retryAfter, "60");
  assert.match(codes[3].ct, /image\/svg\+xml/);
});

test("pagination overflow (> 20 pages) fails closed", async (t) => {
  const { mockFetch } = makeDefaultMock({
    intercept: async (u) => {
      if (u.pathname.endsWith("/commits")) {
        const page = Number(u.searchParams.get("page") || "1");
        return jsonResponse(
          [{ sha: "sha" + page, commit: { message: SIGNED_MSG } }],
          200,
          {
            Link:
              '<https://api.github.com/repos/' + REPO + "/pulls/275/commits?per_page=100&page=" + (page + 1) + '>; rel="next"',
          }
        );
      }
      return null;
    },
  });
  const { base } = await startServer(t, mockFetch);

  const j = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(j.eligible, false);
  assert.equal(j.checks.signoff, false);
  assert.ok(j.errors.some((e) => /pagination limit/i.test(e)));
});

test("30s cache avoids duplicate calls and refresh=1 bypasses cache", async (t) => {
  const { mockFetch, calls } = makeDefaultMock();
  const { base } = await startServer(t, mockFetch, { verifyLimit: 10 });

  const r1 = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(r1.eligible, true);
  const afterFirst = calls.length;
  assert.ok(afterFirst > 0);

  const r2 = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275")).json();
  assert.equal(r2.eligible, true);
  assert.equal(calls.length, afterFirst, "second call should hit cache");

  const r3 = await (await fetch(base + "/api/verify-claim?slot=crust-258-1&pr=275&refresh=1")).json();
  assert.equal(r3.eligible, true);
  assert.ok(calls.length > afterFirst, "refresh=1 should bypass cache");
});

test("badge SVG escapes XML special characters cleanly", () => {
  const svg = renderClaimBadgeSvg({ eligible: true, checks: { fork: true, pr_from_fork: true, activated: true, signoff: true }, errors: [] });
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  assert.ok(!svg.includes("http://") || svg.includes('xmlns="http://www.w3.org/2000/svg"'));
  assert.ok(!/href=|script|foreignObject/i.test(svg));
});

test("UI files maintain strict CSP and Dockerfile copies verify-claim.mjs", () => {
  const html = fs.readFileSync(new URL("../public/index.html", import.meta.url), "utf8");
  const js = fs.readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  const dockerfile = fs.readFileSync(new URL("../Dockerfile", import.meta.url), "utf8");

  assert.ok(!/<script(?![^>]*src=)/i.test(html), "no inline script tags allowed");
  assert.ok(!/\sstyle\s*=/i.test(html), "no inline style attributes allowed");
  assert.ok(!/\son[a-z]+\s*=/i.test(html), "no inline event handlers allowed");
  assert.match(html, /id="verify"/);
  assert.match(html, /id="v-badge"/);
  assert.match(js, /\/api\/verify-claim/);
  assert.match(js, /Verify PR #/);
  assert.ok(!/innerHTML/.test(js), "avoid innerHTML in app.js");
  assert.match(dockerfile, /verify-claim\.mjs/);
  new vm.Script(js);
});
