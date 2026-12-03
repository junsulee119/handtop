import assert from "node:assert/strict";
import { createHmac, generateKeyPairSync, verify } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { MAX_BODY_BYTES } from "../src/report.mjs";
import { SQL } from "../src/store.mjs";
import worker from "../src/worker.mjs";
import { FakeD1 } from "./fake-d1.mjs";

const REPO = "test-owner/handtop-test";
const BOT = "handtop-test[bot]";
const PATH = "/v1/reports";
const IP = "192.0.2.20";
const fixture = (name) => JSON.parse(readFileSync(new URL("./vectors/" + name + ".json", import.meta.url), "utf8"));
const sample = fixture("normal-problem");
const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
let appId = 0;

function anotherReport(number) {
  return { ...sample, report_id: "0b7cafe0-7253-45eb-97d6-" + String(number).padStart(12, "0") };
}

function gate() {
  let open;
  const waiting = new Promise((resolve) => { open = resolve; });
  return { open, waiting };
}

function setup(t) {
  let now = Date.parse("2026-12-03T10:00:00Z");
  t.mock.method(Date, "now", () => now);
  const logs = t.mock.method(console, "error", () => {});
  const db = new FakeD1();
  const env = {
    DB: db,
    GITHUB_REPO: REPO,
    GITHUB_APP_ID: String(++appId),
    GITHUB_INSTALLATION_ID: "9876",
    GITHUB_APP_PRIVATE_KEY: privateKey.export({ type: "pkcs8", format: "pem" }),
    GITHUB_APP_BOT: BOT,
    MODELS: "rg35xx-h,rg35xx-sp",
    IP_SALT: "test-input-for-hmac",
  };
  const state = {
    auth: [], creates: [], lookups: [], labels: [],
    issues: [],
    offeredLabels: ["bug", "enhancement", "area:wifi", "area:display", "area:other", "device:rg35xx-h", "needs-triage"],
  };
  t.mock.method(globalThis, "fetch", async (target, init) => {
    const url = new URL(target);
    assert.equal(url.origin, "https://api.github.com");
    assert.equal(init.redirect, "manual");
    assert.ok(init.signal instanceof AbortSignal);
    if (url.pathname === "/app/installations/9876/access_tokens") {
      state.auth.push(init);
      if (state.authReply) return state.authReply();
      return Response.json({
        token: "test-installation-token",
        expires_at: new Date(now + 3600_000).toISOString(),
      }, { status: 201 });
    }
    assert.equal(init.headers.Authorization, "Bearer test-installation-token");
    assert.equal(init.headers["CF-Connecting-IP"], undefined);
    if (url.pathname === "/repos/" + REPO + "/labels") {
      state.labels.push(url);
      if (state.labelReply) return state.labelReply(url);
      return Response.json(state.offeredLabels.map((name) => ({ name })));
    }
    assert.equal(url.pathname, "/repos/" + REPO + "/issues");
    if (init.method === "GET") {
      state.lookups.push(url);
      return state.lookupReply ? state.lookupReply(url) : Response.json(state.issues);
    }
    const contents = JSON.parse(init.body);
    const number = state.creates.length + 15;
    const issue = { ...contents, number, html_url: "https://github.com/" + REPO + "/issues/" + number, user: { login: BOT } };
    state.creates.push(contents);
    if (state.createReply) return state.createReply(issue);
    state.issues.push(issue);
    return Response.json(issue, { status: 201 });
  });

  async function send(report = sample, options = {}) {
    const { url = PATH, method = "POST", ip = IP, headers = {}, body = JSON.stringify(report) } = options;
    const request = new Request("https://relay.example" + url, {
      method,
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": ip, ...headers },
      body: method === "POST" ? body : undefined,
      duplex: "half",
    });
    const work = [];
    const response = await worker.fetch(request, env, { waitUntil: (promise) => work.push(promise) });
    await Promise.all(work);
    return response;
  }

  return { db, env, logs, send, state, advance: (seconds) => { now += seconds * 1000; } };
}

test("keeps the route and retirement responses separate from invalid reports", async (t) => {
  const h = setup(t);
  assert.equal((await h.send(sample, { url: "/v2/reports" })).status, 404);
  assert.equal((await h.send(sample, { url: PATH + "/" })).status, 404);
  for (const method of ["GET", "PUT", "OPTIONS"]) {
    const response = await h.send(sample, { method });
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("Allow"), "POST");
  }
  assert.equal((await h.send({ ...sample, format: 2 })).status, 400);
  assert.equal((await h.send(sample, { headers: { "Content-Type": "text/plain" } })).status, 400);
  const broken = await h.send(sample, { body: "sensitive-non-JSON" });
  assert.equal(broken.status, 400);
  assert.deepEqual(await broken.json(), { error: "Invalid report format." });
  assert.equal((await h.send(sample, { body: new Uint8Array([0xc3, 0x28]) })).status, 400);

  h.env.API_RETIRED = "true";
  assert.equal((await h.send(sample)).status, 410);
  assert.equal((await h.send(sample, { method: "GET" })).status, 405);
  assert.equal(h.db.reports.size, 0);
  assert.equal(h.state.auth.length, 0);
  assert.equal(h.logs.mock.callCount(), 0);
});

test("enforces 32 KB in bytes before parsing, including streamed or misdeclared bodies", async (t) => {
  const h = setup(t);
  const payload = JSON.stringify(sample);
  const exact = payload.padEnd(MAX_BODY_BYTES, " ");
  const oversizeHeader = { "Content-Length": String(MAX_BODY_BYTES + 1) };
  assert.equal((await h.send(sample, { body: "not JSON", headers: oversizeHeader })).status, 413);
  let cancelled = false;
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array(MAX_BODY_BYTES));
      controller.enqueue(new Uint8Array([0]));
    },
    cancel() { cancelled = true; },
  });
  const streamed = await h.send(sample, { body: stream, headers: { "Content-Length": "5" } });
  assert.equal(streamed.status, 413);
  assert.ok(cancelled);
  assert.equal((await h.send(sample, { body: exact.slice(0, -1) + "🧪" })).status, 413);
  assert.equal(h.db.reports.size, 0);
  assert.equal((await h.send(sample, { body: exact })).status, 200);
});

test("posts a formatted issue once, dropping labels absent from the configured repository", async (t) => {
  const h = setup(t);
  const report = fixture("escaping-problem");
  h.state.labelReply = (url) => url.searchParams.get("page") === "1"
    ? Response.json([{ name: "bug" }, { name: "from-request" }], {
      headers: { Link: '<https://elsewhere.example/>; rel="next"' },
    })
    : Response.json([{ name: "area:display" }]);
  const response = await h.send(report);
  assert.equal(response.status, 200);
  const first = { issue: 15, url: "https://github.com/" + REPO + "/issues/15", existing: false };
  assert.deepEqual(await response.json(), first);
  const repeated = await h.send({ ...report, report_id: report.report_id.toUpperCase() }, { ip: "192.0.2.23" });
  assert.deepEqual(await repeated.json(), { ...first, existing: true });
  assert.equal(h.state.creates.length, 1);
  assert.deepEqual(h.state.creates[0].labels, ["bug", "area:display"]);
  assert.match(h.state.creates[0].title, /^A&amp;B &lt;Panel&gt; @\u200bteam$/);
  assert.equal(h.state.creates[0].body, readFileSync(new URL("./vectors/escaping-problem.body.md", import.meta.url),
    "utf8").trimEnd());
  assert.equal(h.state.labels.length, 2);
  assert.equal(h.db.slots.size, 1);
  assert.equal(h.db.ips.size, 1);
});

test("signs an RS256 App JWT, scopes and caches the token until five minutes before expiry", async (t) => {
  const h = setup(t);
  assert.equal((await h.send(anotherReport(1))).status, 200);
  h.advance(54 * 60);
  assert.equal((await h.send(anotherReport(2))).status, 200);
  assert.equal(h.state.auth.length, 1);
  h.advance(60);
  assert.equal((await h.send(anotherReport(3))).status, 200);
  assert.equal(h.state.auth.length, 2);

  const firstAuth = h.state.auth[0];
  const [header, claim, signature] = firstAuth.headers.Authorization.slice("Bearer ".length).split(".");
  assert.deepEqual(JSON.parse(Buffer.from(header, "base64url")), { alg: "RS256", typ: "JWT" });
  const time = Date.parse("2026-12-03T10:00:00Z") / 1000;
  assert.deepEqual(JSON.parse(Buffer.from(claim, "base64url")), {
    iat: time - 60, exp: time + 9 * 60, iss: h.env.GITHUB_APP_ID,
  });
  assert.ok(verify("RSA-SHA256", Buffer.from(header + "." + claim), publicKey, Buffer.from(signature, "base64url")));
  assert.deepEqual(JSON.parse(firstAuth.body), { repositories: ["handtop-test"], permissions: { issues: "write" } });
});

test("rate limits distinct IDs per IP, returns a reset, and expires only rate rows", async (t) => {
  const h = setup(t);
  for (let id = 1; id <= 5; id++) {
    assert.equal((await h.send(anotherReport(id))).status, 200);
  }
  const denied = await h.send(anotherReport(6), { headers: { "X-Forwarded-For": "192.0.2.99" } });
  assert.equal(denied.status, 429);
  assert.equal(denied.headers.get("Retry-After"), "3600");
  assert.equal((await (await h.send(anotherReport(5))).json()).existing, true);
  assert.equal(h.db.reports.size, 5);
  assert.equal(h.db.ips.size, 5);
  const digest = createHmac("sha256", h.env.IP_SALT).update(IP).digest("hex");
  assert.ok([...h.db.ips.values()].every((row) => row.ip_hash === digest));
  assert.ok(!h.db.keepBindings.includes(IP));
  assert.equal((await h.send(anotherReport(6), { ip: "192.0.2.21" })).status, 200);

  h.advance(3599);
  assert.equal((await h.send(anotherReport(7))).headers.get("Retry-After"), "1");
  h.advance(1);
  assert.equal((await h.send(anotherReport(7))).status, 200);

  h.advance(2 * 86400 + 1);
  assert.equal((await h.send(sample, { url: "/" })).status, 404);
  assert.equal(h.db.slots.size, 0);
  assert.equal(h.db.ips.size, 0);
  assert.equal((await (await h.send(anotherReport(7))).json()).existing, true);
  assert.equal(h.db.ips.size, 0);
  assert.equal(h.db.slots.size, 0);
});

test("the daily cap holds across concurrent submissions and resets after 24 hours", async (t) => {
  const h = setup(t);
  const sendNew = (id) => h.send(anotherReport(id), { ip: "198.51.100." + id });
  for (let id = 1; id < 100; id++) assert.equal((await sendNew(id)).status, 200);
  const attempts = await Promise.all([100, 101, 102].map(sendNew));
  assert.deepEqual(attempts.map((response) => response.status).sort(), [200, 429, 429]);
  for (const response of attempts.filter((attempt) => attempt.status === 429)) {
    assert.equal(response.headers.get("Retry-After"), "86400");
  }
  assert.equal(h.state.creates.length, 100);
  assert.equal((await (await sendNew(1)).json()).existing, true);
  h.advance(86400);
  assert.equal((await sendNew(103)).status, 200);
});

test("parallel requests from one IP cannot both take the fifth slot", async (t) => {
  const h = setup(t);
  for (let id = 1; id <= 4; id++) assert.equal((await h.send(anotherReport(id))).status, 200);
  const results = await Promise.all([h.send(anotherReport(5)), h.send(anotherReport(6))]);
  assert.deepEqual(results.map((response) => response.status).sort(), [200, 429]);
  assert.equal(h.db.ips.size, 5);
});

test("reclaims a stale reservation once and prevents the old owner from posting", async (t) => {
  const h = setup(t);
  const entered = gate();
  const release = gate();
  h.state.labelReply = async () => {
    h.state.labelReply = undefined;
    entered.open();
    await release.waiting;
    return Response.json([{ name: "bug" }]);
  };
  const original = h.send();
  await entered.waiting;
  try {
    h.advance(599);
    assert.equal((await h.send()).status, 502);
    h.advance(1);
    const retries = await Promise.all([h.send(), h.send(), h.send()]);
    assert.ok(retries.every((response) => [200, 502].includes(response.status)));
    const posted = await Promise.all(retries.filter((response) => response.ok).map((response) => response.json()));
    assert.equal(posted.filter((issue) => !issue.existing).length, 1);
    assert.equal(h.state.creates.length, 1);
  } finally {
    release.open();
  }
  assert.equal((await original).status, 502);
  assert.equal((await (await h.send()).json()).existing, true);
  assert.equal(h.db.ips.size, 1);
});

test("an in-flight create is never repeated, even after its lease expires", async (t) => {
  const h = setup(t);
  const entered = gate();
  const release = gate();
  h.state.createReply = async (issue) => {
    entered.open();
    await release.waiting;
    h.state.issues.push(issue);
    return Response.json(issue, { status: 201 });
  };
  const original = h.send();
  await entered.waiting;
  try {
    assert.equal((await h.send()).status, 502);
    h.advance(600);
    assert.equal((await h.send()).status, 502);
    assert.equal(h.state.lookups.length, 1);
    assert.equal(h.state.creates.length, 1);
  } finally {
    release.open();
  }
  assert.equal((await original).status, 200);
  assert.equal((await (await h.send()).json()).existing, true);
  assert.equal(h.state.creates.length, 1);
});

test("maps network and server failures to 502 and recovers a lost create response by its footer", async (t) => {
  const h = setup(t);
  h.state.createReply = (issue) => {
    h.state.issues.push(issue);
    throw new Error("network exception with sensitive data");
  };
  assert.equal((await h.send()).status, 502);
  assert.equal(h.logs.mock.calls[0].arguments[0], "GitHub issue create failed");
  h.advance(600);
  const [issue] = h.state.issues;
  h.state.lookupReply = (url) => {
    assert.equal(url.searchParams.get("state"), "all");
    assert.equal(url.searchParams.get("creator"), BOT);
    return url.searchParams.get("page") === "1"
      ? Response.json([{ ...issue, user: { login: "other" } }, { ...issue, pull_request: {} }], {
        headers: { Link: '<https://elsewhere.example/>; rel="next"' },
      })
      : Response.json([issue]);
  };
  assert.deepEqual(await (await h.send()).json(), { issue: issue.number, url: issue.html_url, existing: true });
  assert.equal(h.state.creates.length, 1);

  h.state.createReply = () => Response.json({ error: "upstream secrets" }, { status: 503 });
  const retryable = anotherReport(7);
  assert.equal((await h.send(retryable)).status, 502);
  assert.equal(h.logs.mock.calls[1].arguments[0], "GitHub issue create HTTP 503");
  h.state.lookupReply = undefined;
  h.advance(600);
  assert.equal((await h.send(retryable)).status, 502);
  assert.equal(h.state.creates.length, 2);
});

test("D1 write failure after issue creation is recoverable without a second create", async (t) => {
  const h = setup(t);
  h.db.failOnce = SQL.saveIssue;
  assert.equal((await h.send()).status, 502);
  assert.equal(h.state.issues.length, 1);
  h.advance(600);
  assert.equal((await (await h.send()).json()).existing, true);
  assert.equal(h.state.issues.length, 1);
  assert.equal(h.state.creates.length, 1);
});

test("logs GitHub rejections without secrets and retries a definitively rejected post once", async (t) => {
  const h = setup(t);
  h.state.authReply = () => Response.json({ detail: "private data" }, { status: 403 });
  const authFailure = anotherReport(1);
  assert.equal((await h.send(authFailure)).status, 502);
  assert.equal(h.logs.mock.calls[0].arguments[0], "GitHub installation token HTTP 403");
  assert.equal(h.db.slots.size, 0);
  h.state.authReply = undefined;

  for (const status of [401, 403, 404, 422]) {
    const report = anotherReport(status);
    h.state.createReply = () => Response.json({ detail: "private data" }, { status });
    const response = await h.send(report);
    assert.equal(response.status, 502);
    assert.deepEqual(await response.json(), { error: "Report is temporarily unavailable." });
    assert.equal(h.logs.mock.calls.at(-1).arguments[0], "GitHub issue create HTTP " + status);
    assert.equal(h.db.slots.has(report.report_id), false);
    assert.equal(h.db.reports.get(report.report_id).posting_at, null);
  }
  assert.equal(h.state.auth.length, 3);
  h.advance(600);
  h.state.createReply = undefined;
  assert.equal((await h.send(anotherReport(422))).status, 200);
  assert.equal(h.state.lookups.length, 0);
  assert.equal(h.db.ips.size, 5);
  assert.equal(h.db.slots.size, 1);
});
