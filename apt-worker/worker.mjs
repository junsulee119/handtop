// Public archive only. Keep apt's escaping (including %2b in package versions).
const origin = "https://handtop.github.io/handtop-apt";
const allowed = /^\/(?:dists\/trixie-(?:stable|testing|bridge)\/|pool\/main\/|migrate\/|handtop-archive\.asc$)/;
const requests = ["range", "if-range", "if-none-match", "if-modified-since", "if-match", "if-unmodified-since"];
const responses = ["content-type", "content-encoding", "content-length", "content-range",
                   "accept-ranges", "etag", "last-modified"];

function error(status, headers = {}) {
  return new Response(null, {status, headers: {"cache-control": "no-store", ...headers}});
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    const path = url.pathname;
    if (url.origin !== "https://apt.handtop.org" || !allowed.test(path) ||
        /%2f|%5c|%2e|%25|\/\/|(?:^|\/)\.\.?(?:\/|$)/i.test(path)) return error(404);
    if (!["GET", "HEAD"].includes(request.method)) return error(405, {allow: "GET, HEAD"});

    const headers = new Headers({"accept-encoding": "identity"});
    for (const name of requests) {
      if (request.headers.has(name)) headers.set(name, request.headers.get(name));
    }
    // A Pages domain change can redirect the whole project. Never follow it.
    let r;
    try {
      r = await fetch(origin + path, {
        method: request.method, headers, redirect: "manual", cache: "no-store",
      });
    } catch {
      return error(502);
    }
    if (r.status >= 300 && r.status < 400 && r.status !== 304) return error(502);
    const out = new Headers({"cache-control": "no-store", "x-robots-tag": "noindex, nofollow"});
    for (const name of responses) {
      if (r.headers.has(name)) out.set(name, r.headers.get(name));
    }
    return new Response(request.method === "HEAD" ? null : r.body, {status: r.status, headers: out});
  },
};
