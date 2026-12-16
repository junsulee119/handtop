import {test} from "node:test";
import assert from "node:assert/strict";
import worker from "./worker.mjs";

const site = "https://apt.handtop.org";
const origin = "https://handtop.github.io/handtop-apt";
const release = "/dists/trixie-stable/InRelease";
const pkg = "/pool/main/f/ffmpeg/ffmpeg_7.1%2bdeb13u1+handtop1_arm64.deb";
const get = (path, init) => worker.fetch(new Request(site + path, init));

test("each request fetches fresh metadata from the fixed project without credentials", async t => {
  let generation = 0;
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, origin + release);
    assert.equal(options.cache, "no-store");
    assert.equal(options.redirect, "manual");
    assert.equal(options.method, "GET");
    assert.deepEqual([...options.headers], [["accept-encoding", "identity"]]);
    return new Response(String(++generation), {headers: {"cache-control": "public", "set-cookie": "x"}});
  });
  for (const n of ["1", "2"]) {
    const r = await get(release + "?host=example.com", {headers: {cookie: "x", authorization: "x"}});
    assert.equal(await r.text(), n);
    assert.equal(r.headers.get("cache-control"), "no-store");
    assert.equal(r.headers.has("set-cookie"), false);
  }
});

test("HEAD, by-hash, bridge, migration and both key paths", async t => {
  for (const path of ["/dists/trixie-testing/main/binary-arm64/by-hash/SHA512/" + "a".repeat(128),
                      "/dists/trixie-bridge/Release.gpg", "/handtop-archive.asc",
                      "/migrate/handtop-migrate", "/migrate/handtop-migrate.asc", "/migrate/handtop-archive.asc"]) {
    const mock = t.mock.method(globalThis, "fetch", async (url, options) => {
      assert.equal(url, origin + path);
      return new Response(options.method === "HEAD" ? null : "index", {headers: {"content-length": "5"}});
    });
    assert.equal(await (await get(path)).text(), "index");
    const r = await get(path, {method: "HEAD"});
    assert.equal(mock.mock.calls[1].arguments[1].method, "HEAD");
    assert.equal(r.headers.get("content-length"), "5");
    assert.equal(r.body, null);
    mock.mock.restore();
  }
});

test("escaped versions, ranges and validators survive a round trip", async t => {
  const headers = {range: "bytes=1-3", "if-range": '"v1"'};
  t.mock.method(globalThis, "fetch", async (url, opts) => {
    assert.equal(url, origin + pkg);
    if (opts.headers.has("if-none-match")) {
      assert.equal(opts.headers.get("if-none-match"), '"v1"');
      assert.equal(opts.headers.get("if-modified-since"), "Wed, 01 Jan 2025 00:00:00 GMT");
      return new Response(null, {status: 304, headers: {etag: '"v1"'}});
    }
    for (const [key, value] of Object.entries(headers)) assert.equal(opts.headers.get(key), value);
    return new Response("abc", {status: 206, headers: {"content-range": "bytes 1-3/8"}});
  });
  const partial = await get(pkg, {headers});
  assert.equal(partial.status, 206);
  assert.equal(partial.headers.get("content-range"), "bytes 1-3/8");
  assert.equal(await partial.text(), "abc");
  const cached = await get(pkg, {headers: {"if-none-match": '"v1"', "if-modified-since": "Wed, 01 Jan 2025 00:00:00 GMT"}});
  assert.equal(cached.status, 304);
  assert.equal(cached.headers.get("etag"), '"v1"');
});

test("reject foreign endpoints, unsafe paths and writes without an upstream request", async t => {
  const mock = t.mock.method(globalThis, "fetch", async () => { throw new Error(); });
  for (const path of ["/", "/dists/other/InRelease", "/pool/main/%2e%2e%2fsecret",
                      "/migrate/%5c", "/pool/main/%252f", "//example.com", "/.git/config"]) {
    assert.equal((await get(path)).status, 404);
  }
  assert.equal((await worker.fetch(new Request(origin + release))).status, 404);
  assert.equal((await get(pkg, {method: "PUT"})).status, 405);
  assert.equal(mock.mock.callCount(), 0);
});

test("missing files pass through, redirects and fetch errors fail closed", async t => {
  for (const status of [404, 301, 302, 303, 307, 308, 0]) {
    const mock = t.mock.method(globalThis, "fetch", async () => {
      if (!status) throw new Error("offline");
      return new Response(null, {status, headers: {location: "https://example.com/"}});
    });
    const r = await get("/migrate/missing");
    assert.equal(r.status, status === 404 ? 404 : 502);
    assert.equal(r.headers.has("location"), false);
    assert.equal(mock.mock.callCount(), 1);
    mock.mock.restore();
  }
});
