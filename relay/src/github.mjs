import { reportFooter } from "./report.mjs";

const API = "https://api.github.com";
const TOKEN_MARGIN = 5 * 60 * 1000;
const MAX_PAGES = 8;
const KNOWN_REJECTIONS = new Set([400, 401, 403, 404, 410, 422, 429]);
let cachedToken;

export class GitHubFailure extends Error {
  constructor(operation, status) {
    super(status === undefined ? "GitHub " + operation + " failed" : "GitHub " + operation + " HTTP " + status);
    this.status = status;
  }
}

export function wasRejected(error) {
  return error instanceof GitHubFailure && KNOWN_REJECTIONS.has(error.status);
}

function base64url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

async function appJWT(appId, privateKey, now) {
  try {
    const pem = privateKey.trim().match(/^-----BEGIN PRIVATE KEY-----\s+([\s\S]+?)\s+-----END PRIVATE KEY-----$/);
    const der = Uint8Array.from(atob(pem[1].replace(/\s/g, "")), (char) => char.charCodeAt(0));
    const algorithm = { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" };
    const key = await crypto.subtle.importKey("pkcs8", der, algorithm, false, ["sign"]);
    const encoder = new TextEncoder();
    const encode = (value) => base64url(encoder.encode(JSON.stringify(value)));
    const timestamp = Math.floor(now / 1000);
    const claim = encode({ alg: "RS256", typ: "JWT" }) + "."
      + encode({ iat: timestamp - 60, exp: timestamp + 9 * 60, iss: appId });
    const signature = await crypto.subtle.sign(algorithm, key, encoder.encode(claim));
    return claim + "." + base64url(new Uint8Array(signature));
  } catch {
    throw new GitHubFailure("App signing");
  }
}

async function githubRequest(operation, path, token, signal, data) {
  let response;
  try {
    response = await fetch(API + path, {
      method: data === undefined ? "GET" : "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
        "User-Agent": "handtop-report",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: data === undefined ? undefined : JSON.stringify(data),
      redirect: "manual",
      signal,
    });
  } catch {
    throw new GitHubFailure(operation);
  }
  const expected = data === undefined ? 200 : 201;
  if (response.status !== expected) {
    if (response.status === 401 && cachedToken?.token === token) cachedToken = undefined;
    if (response.body) void response.body.cancel().catch(() => {});
    throw new GitHubFailure(operation, response.status);
  }
  try {
    return { value: await response.json(), link: response.headers.get("Link") };
  } catch {
    throw new GitHubFailure(operation + " response");
  }
}

export async function installationToken(env, signal) {
  const app = env.GITHUB_APP_ID;
  const installation = env.GITHUB_INSTALLATION_ID;
  const repo = env.GITHUB_REPO;
  if (!/^\d+$/.test(app) || !/^\d+$/.test(installation)
      || !/^[a-z0-9-]+\/(?!\.{1,2}$)[a-z0-9_.-]+$/i.test(repo)) {
    throw new GitHubFailure("App configuration");
  }
  const key = JSON.stringify([app, installation, repo]);
  const now = Date.now();
  if (cachedToken?.key === key && cachedToken.expiresAt - TOKEN_MARGIN > now) {
    return cachedToken.token;
  }
  const jwt = await appJWT(app, env.GITHUB_APP_PRIVATE_KEY, now);
  const { value } = await githubRequest(
    "installation token", "/app/installations/" + installation + "/access_tokens", jwt, signal,
    { repositories: [repo.split("/")[1]], permissions: { issues: "write" } },
  );
  const expiresAt = Date.parse(value?.expires_at);
  if (typeof value?.token !== "string" || !value.token || !(expiresAt > Date.now())) {
    throw new GitHubFailure("installation token response");
  }
  cachedToken = { key, token: value.token, expiresAt };
  return value.token;
}

async function* pages(operation, path, params, token, signal) {
  params.set("per_page", "100");
  for (let page = 1; page <= MAX_PAGES; page++) {
    params.set("page", String(page));
    const { value, link } = await githubRequest(operation, path + "?" + params, token, signal);
    if (!Array.isArray(value)) throw new GitHubFailure(operation + " response");
    yield value;
    // Only request the next page on the configured API host, without following Link URLs.
    if (!/;\s*rel="next"/i.test(link ?? "")) break;
  }
}

export async function knownLabels(repo, labels, token, signal) {
  const found = new Set();
  for await (const page of pages("label list", "/repos/" + repo + "/labels", new URLSearchParams(), token, signal)) {
    for (const label of page) {
      if (labels.includes(label?.name)) found.add(label.name);
    }
    if (found.size === labels.length) break;
  }
  return labels.filter((label) => found.has(label));
}

function issueMetadata(repo, issue) {
  const number = issue?.number;
  const url = issue?.html_url;
  if (!Number.isSafeInteger(number) || number < 1 || typeof url !== "string"
      || url.toLowerCase() !== "https://github.com/" + repo.toLowerCase() + "/issues/" + number) {
    throw new GitHubFailure("issue metadata");
  }
  return { number, url };
}

export async function createIssue(repo, issue, token, signal) {
  const { value } = await githubRequest("issue create", "/repos/" + repo + "/issues", token, signal, issue);
  return issueMetadata(repo, value);
}

export async function findIssue(env, id, postingAt, token, signal) {
  const repo = env.GITHUB_REPO;
  const bot = env.GITHUB_APP_BOT;
  if (!bot) throw new GitHubFailure("App bot configuration");
  const params = new URLSearchParams({
    state: "all",
    creator: bot,
    since: new Date((postingAt - 60) * 1000).toISOString(),
    sort: "created",
    direction: "asc",
  });
  const marker = reportFooter(id).toLowerCase();
  for await (const page of pages("issue lookup", "/repos/" + repo + "/issues", params, token, signal)) {
    for (const issue of page) {
      if (!issue?.pull_request && issue?.user?.login?.toLowerCase() === bot.toLowerCase()
          && typeof issue.body === "string"
          && issue.body.trimEnd().split("\n").at(-1).toLowerCase() === marker) {
        return issueMetadata(repo, issue);
      }
    }
  }
  return null;
}
