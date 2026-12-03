import { createIssue, findIssue, GitHubFailure, installationToken, knownLabels, wasRejected } from "./github.mjs";
import { readReport, render } from "./report.mjs";
import { beginPost, ipDigest, pruneRates, rejectPost, reserve, saveIssue, secondsNow } from "./store.mjs";

const GITHUB_TIMEOUT_MS = 12_000;

function json(value, status, headers) {
  return Response.json(value, { status, headers: { "Cache-Control": "no-store", ...headers } });
}

function unavailable() {
  return json({ error: "Report is temporarily unavailable." }, 502);
}

function rateLimited(retryAt) {
  return json({ error: "Report limit reached." }, 429, { "Retry-After": String(Math.max(1, retryAt - secondsNow())) });
}

function posted(row, existing) {
  return json({ issue: row.issue_number, url: row.issue_url, existing }, 200);
}

async function relayReport(env, request, report) {
  const db = env.DB;
  const id = report.report_id.toLowerCase();
  const ipHash = await ipDigest(request.headers.get("CF-Connecting-IP") ?? "", env.IP_SALT);
  const { row, owned, retryAt } = await reserve(db, id, ipHash);
  if (!row) return rateLimited(retryAt);
  if (row.issue_number !== null) return posted(row, true);
  if (!owned && (row.posting_at === null || row.lease_until > secondsNow())) return unavailable();

  const signal = AbortSignal.timeout(GITHUB_TIMEOUT_MS);
  const token = await installationToken(env, signal);
  if (!owned) {
    const issue = await findIssue(env, id, row.posting_at, token, signal);
    if (!issue) {
      console.error("GitHub issue create outcome remains unknown");
      return unavailable();
    }
    const confirmed = await saveIssue(db, id, row.posting_at, issue);
    return posted(confirmed.row, true);
  }

  const issueDraft = render(report, env.MODELS);
  issueDraft.labels = await knownLabels(env.GITHUB_REPO, issueDraft.labels, token, signal);
  if (signal.aborted) return unavailable();

  const dispatch = await beginPost(db, id, row.lease);
  if (dispatch.postingAt === undefined) {
    return dispatch.retryAt === undefined ? unavailable() : rateLimited(dispatch.retryAt);
  }
  if (signal.aborted) {
    await rejectPost(db, id, row.lease);
    return unavailable();
  }

  let issue;
  try {
    issue = await createIssue(env.GITHUB_REPO, issueDraft, token, signal);
  } catch (error) {
    // Connection errors and 5xx can arrive after GitHub has created the issue.
    if (wasRejected(error)) {
      await rejectPost(db, id, row.lease).catch(() => {
        console.error("D1 could not record GitHub rejection");
      });
    }
    throw error;
  }
  const confirmed = await saveIssue(db, id, dispatch.postingAt, issue);
  return posted(confirmed.row, !confirmed.saved);
}

export default {
  async fetch(request, env, ctx) {
    ctx.waitUntil(pruneRates(env.DB).catch(() => console.error("D1 rate cleanup failed")));
    if (new URL(request.url).pathname !== "/v1/reports") return json({ error: "Not found." }, 404);
    if (request.method !== "POST") return json({ error: "Method not allowed." }, 405, { Allow: "POST" });
    if (env.API_RETIRED === "true") return json({ error: "Report API retired." }, 410);

    const result = await readReport(request);
    if (!result.report) return json({ error: result.error }, result.status);

    const relay = relayReport(env, request, result.report).catch((error) => {
      console.error(error instanceof GitHubFailure ? error.message : "Could not process report");
      return unavailable();
    });
    // Finish storing the outcome if the handheld disconnects while GitHub is responding.
    ctx.waitUntil(relay.then(() => {}));
    return relay;
  },
};
