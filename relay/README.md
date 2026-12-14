# Handtop report relay

The Worker receives a report at `POST /v1/reports` and files an issue in its configured
GitHub repository. The device can retry the same report ID after losing a connection.

## HTTP API

Send UTF-8 JSON with `Content-Type: application/json`. This is a format 1 report; the
handheld sends format 2, described after the list.

~~~json
{
  "format": 1,
  "report_id": "0b7cafe0-7253-45eb-97d6-191fb1756e41",
  "created": "2026-12-03T10:00:00Z",
  "kind": "problem",
  "area": "wifi",
  "title": "Wi-Fi drops after sleep",
  "text": "Wi-Fi disconnects after waking.",
  "device": {
    "model": "rg35xx-h",
    "ram": "ddr4",
    "variant": "rev6",
    "platform": "h700",
    "handtop": "0.6.0",
    "image": "20261201"
  },
  "failed_units": ["example.service"],
  "events": [{"source": "journal", "line": "Woke from sleep"}]
}
~~~

- Generate a UUID v4 for `report_id` and use an ISO 8601 UTC timestamp for `created`.
- `kind` is `problem` or `suggestion`. `area` is one of `display`, `controls`, `sound`,
  `wifi`, `bluetooth`, `video`, `sleep`, `update`, `apps`, or `other`.
- `title` has 1–120 characters. `text` is optional and has at most 4,000 characters.
  Strings allow a newline only in `text`. Each device value is a string or `null`.
  A model ID uses 1–32 lowercase ASCII letters, digits, and hyphens.
- A problem supplies both diagnostic arrays. Send at most 200 events, each with
  `source` (`journal`, `kernel`, `handtop`, or `session`) and a `line` of at most
  300 characters. A suggestion omits the two diagnostic arrays or sends them empty.
- **Format 2** (what the Reporter sends since 2026-12-04): `"format": 2`, `area` may be
  `null` (no category), and each event also has `boot` (`0` this boot, `-1` the previous one),
  `time` (`HH:MM:SS` UTC or `null`), `level` (`error`, `warning` or `info`) and `group`
  (the service or program, or `null`). The issue's events are grouped by boot, with a
  level mark and follow-up lines from the same group indented; the exact rules are in
  "Reference" below and the `v2-*` vectors in `src/report/tests/vectors/`.

| HTTP status | Response |
| --- | --- |
| 200 | `{"issue": 123, "url": "https://github.com/OWNER/REPO/issues/123", "existing": false}`. A previously confirmed issue returns `existing: true`. |
| 400 | Invalid report, with a JSON `error`. |
| 410 | This version of the API is retired. |
| 413 | Body exceeds 32 KiB. |
| 429 | Rate limit, with `Retry-After` in seconds. |
| 502 | Temporary failure or an unsettled issue create. Keep the same report ID when retrying. |

Other paths return 404. Other methods at `/v1/reports` return 405.

New IDs are limited to five per IP in a rolling hour. The relay allows 100 issue
creates in a rolling 24 hours, including in-flight creates and creates with an
unknown outcome. A definite rejection frees the issue slot. Replays of a confirmed
ID skip both limits. D1 stores the HMAC-SHA256 of the Cloudflare connecting IP for
the IP limit. Requests without that header share a bucket. Both rate tables are
pruned at two days on requests. The longer-lived report rows contain the ID, lease
state, timestamps and issue link. The Worker leaves report text out of D1 and
builds GitHub requests with fresh headers. Configure the device to use the deployed
`workers.dev` URL.

## Set up staging and production

Run Wrangler from `relay/`. Install it with Node and sign in to Cloudflare with
`wrangler login`.

1. Create a GitHub App for each environment with webhooks disabled and repository
   **Issues** set to **Read and write**. Install each App on just its target
   repository. Use a test repository for staging. Set `GITHUB_REPO` and
   `GITHUB_APP_BOT` (the App slug with `[bot]` appended) in `wrangler.toml`.
   Handtop's own relay uses one App, `handtop-reporter`, installed on both the
   production and the test repository; both environments then take the same App
   ID, installation ID and key, and only `GITHUB_REPO` tells them apart.
   Keep `MODELS` aligned with the model profiles. Set `API_RETIRED` to `"true"`
   and redeploy an environment when retiring its v1 endpoint.
2. Run the label script from the repository root for each target. It can show the
   commands first.

   ~~~bash
   tools/github-labels.sh --repo OWNER/REPO --dry-run
   tools/github-labels.sh --repo OWNER/REPO
   ~~~

3. Create and initialize separate D1 databases. Fill in each database name and
   ID in its matching environment before applying the schema.

   ~~~bash
   wrangler d1 create handtop-reports-staging
   wrangler d1 create handtop-reports-production
   wrangler d1 execute DB --remote --env staging --file schema.sql
   wrangler d1 execute DB --remote --env production --file schema.sql
   ~~~

4. Generate each App's private key and convert GitHub's PKCS#1 file to PKCS#8.
   Keep the files outside the checkout in a private directory. Use these commands for staging.

   ~~~bash
   umask 077
   openssl pkcs8 -topk8 -nocrypt -in /secure/github-app.pem -out /secure/github-app.pk8.pem
   wrangler secret put GITHUB_APP_PRIVATE_KEY --env staging < /secure/github-app.pk8.pem
   wrangler secret put GITHUB_APP_ID --env staging
   wrangler secret put GITHUB_INSTALLATION_ID --env staging
   openssl rand -hex 32 | wrangler secret put IP_SALT --env staging
   ~~~

   Enter the numeric App ID and installation ID at the prompts. Repeat for
   `--env production` using the production installation, key and a separate salt.
5. Deploy and check staging first. Use a fresh report ID and send it twice.

   ~~~bash
   wrangler deploy --env staging
   sample=$(mktemp)
   trap 'rm -f -- "$sample"' EXIT
   node --input-type=module -e '
       import { randomUUID } from "node:crypto";
       import { readFileSync } from "node:fs";
       const report = JSON.parse(readFileSync("test/vectors/normal-problem.json", "utf8"));
       report.report_id = randomUUID();
       report.created = new Date().toISOString();
       process.stdout.write(JSON.stringify(report));
   ' > "$sample"
   staging_url=https://handtop-report-staging.SUBDOMAIN.workers.dev
   for attempt in 1 2; do
       curl --fail-with-body -sS --max-time 20 \
           -H 'Content-Type: application/json' \
           --data-binary "@$sample" \
           "$staging_url/v1/reports"
       printf '\n'
   done
   ~~~

   Expect the same issue number and URL, first with `existing: false` and then
   `existing: true`. Check the issue body and labels in the staging repository.
   Deploy the production Worker with `wrangler deploy --env production`.

## Logs and recovery

Use `wrangler tail --env staging` or `wrangler tail --env production` for live
logs. Application errors identify the failing operation and any GitHub status.
Invocation logs are disabled in Workers Logs. Check the App installation,
permissions and labels first if GitHub returns 401, 403, 404 or 422.

A failed request before dispatch can reclaim its reservation after ten minutes.
GitHub's create endpoint has no idempotency key. After a lost create response,
the relay checks for an issue from the App bot with the exact report footer.
When the lookup cannot confirm the outcome, the device continues to receive
502. [GitHub issue API](https://docs.github.com/en/rest/issues/issues#create-an-issue)

For an unresolved report, find D1 rows with `posting_at IS NOT NULL AND
issue_number IS NULL` and a past `lease_until`. Search open and closed issues
from the configured bot for the report ID. If you find the issue, record its
number and full URL on that row and set `lease = NULL` in the same update.
If you can independently confirm there was no issue creation, clear
`posting_at` and remove the corresponding `issue_slots` row in one D1
transaction. The next retry can then claim the report. Keep the reservation
when the outcome is still unknown.

## Tests

Run the tests from the repository root with Node 20 or newer.

~~~bash
node --test relay/test/report.test.mjs relay/test/worker.test.mjs
~~~

The tests fake D1 and GitHub. They use the bundled vectors and also check
`src/report/tests/vectors/` when present.

## Reference

The format 2 rules, the issue text the relay makes, its API and the app-side Python interfaces.

### Format 2 (made since 2026-12-04)

As format 1, with `"format": 2`, `area` either an area or `null` (no tag), and each event
`{"source", "line", "boot": 0 | -1, "time": "HH:MM:SS" (UTC) | null, "level": "error" | "warning" | "info", "group": name | null}`
(`group`: the service or program, `[A-Za-z0-9@._:()/+-]{1,64}`). The issue text for format 2: the table's last row is `Category` (the area's name, or `none`); `### Failed services` only when there are some; the events block is headed `System logs (N lines, times in UTC)` and holds, per boot, a `--- previous boot ---` / `--- this boot ---` line, then `time mark group: line` per event (`E` error, `W` warning, a space otherwise; `--:--:--` without a time), a line from the same group as the one above indented by the group's width instead. Labels: no `area:` label without a category. Shared vectors `v2-*`.

### Issue text (made by the relay; the app's final screen shows the same text from `render.py`)

- Title: the report's `title`, unchanged: GitHub shows titles as plain text, so entities or zero-width spaces would appear literally (clarified at integration).
- Body, in this order: the user's `text` (or `_No description._`); a two-column table (`| Field | Value |`) `Model`, `RAM`, `Panel`, `Platform`, `Handtop`, `Image`, `Area` (unknown = `unknown`); for a problem, `### Failed units` as a list of code spans (or `none`) and the events in a `<details><summary>Recent events (N lines)</summary>` block holding one fenced `text` block, `source: line` per line, the fence longer than any backtick run inside; last line `<sub>Sent from the Handtop reporter · report <report_id></sub>`.
- Escaping in `text` and table cells: `&`, `<`, `>` as HTML entities; `@` followed by a letter, digit, `-` or `_` gets U+200B after the `@` (no mentions); `|` escaped in table cells; no other change.
- Labels: `bug` (problem) or `enhancement` (suggestion); `area:<area>`; `device:<model>` if the model is in the relay's configured list; `needs-triage` if `area` is `other` or the model is unknown.
- Shared test vectors: `src/report/tests/vectors/<name>.json` (report) with `<name>.title.txt`, `<name>.body.md` and `<name>.labels.txt`; the relay's tests read the same files.

### Relay API

`POST /v1/reports`, `Content-Type: application/json`, the report as body.

| Answer | Means | Device does |
|---|---|---|
| 200 `{"issue": n, "url": "…", "existing": bool}` | posted, or the ID was posted before | mark sent |
| 400 `{"error": "…"}` | invalid report | permanent: fallback |
| 413 | over 32 KB | permanent: fallback |
| 429 + `Retry-After` | a limit | keep, retry after |
| 410 | this API version retired | permanent: fallback |
| 5xx, network error, timeout (20 s) | not posted | keep, retry with backoff (1, 5, 15, 60 min, then hourly) |

### Python interfaces (package `handtop_report`, installed in `/usr/local/lib/handtop-report`)

- `format.py`: `AREAS`, `KINDS`, `LIMITS`, `validate(report) -> list[str]` (errors; empty = valid).
- `collect.py`: `device_info() -> dict`, `failed_units() -> list[str]`, `recent_events(limit=200) -> list[dict]` (already redacted), `draft(kind, area) -> dict` (a report without `report_id`, `created`, which the app sets when it builds the preview; title pre-filled for a problem, empty for a suggestion).
- `redact.py`: `redact_line(line) -> str | None` (`None` = drop the line).
- `render.py`: `render(report) -> tuple[str, str, list[str]]` (title, body, labels; the same rules as the relay).
- `config.py`: `relay_url() -> str` (`HANDTOP_REPORT_RELAY`, else `relay.conf`).
- `queue.py`: `submit(report) -> str` (keeps the `report_id` and `created` the app set when it built the preview, so the posted footer is the one the user saw, or sets new ones; refuses an ID already saved; writes the queue file atomically, returns the ID), `pending() -> list[dict]`, `sent() -> list[dict]` (`report_id`, `title`, `issue`, `url`, `sent`), `failed() -> list[dict]` (permanent failures), state under `HANDTOP_REPORT_STATE` or `~/.local/state/handtop-report/`.
- `send.py`: `send_one(report_id, timeout=20) -> Result` (`status`: `sent` / `retry` / `failed`, `issue`, `url`, `message`), `send_pending() -> list[Result]` (respects backoff).
- `fallback.py`: `fallback(report_id) -> dict` (`url`: GitHub's pre-filled "new issue" page with title, area and device info, no labels (GitHub drops them for people without triage access), at most 2000 characters; `text`: the full issue body; `path`: where it is saved), `copy_to_clipboard(text) -> bool` (`wl-copy`), `qr_png(url, path) -> bool` (`qrencode`).
