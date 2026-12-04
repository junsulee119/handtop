# P4: the reporter app (spec)

**Status (2026-12-03): agreed with Jason; tasks merged, integration clarified the points marked below.** This file is the contract the P4 work follows; a task that needs to break it stops and says so instead of inventing its own rule. Background: [PLAN.md](PLAN.md) ("Reporter app").

## Goal

A tester on any Handtop model can send a problem report or a feature suggestion from the device, with the D-pad and A only, and it arrives as a public GitHub issue on `junsulee119/handtop` with the model, variant and image build filled in. Nothing is posted that the user hasn't seen on the final screen, and nothing that could identify their network or files is collected at all. Without a network the report waits on the device and is sent later, exactly once.

Not in P4: the "Test required" release itself (P5), status tables built from reports (P6), crash dumps or core files, screenshots.

## What the survey found (2026-12-03, `device-support` at `832c082`)

| Area | Today | Files |
|---|---|---|
| Diagnostics | `rg35xxh-bootlog` writes `logs/boot-<N>.txt` to the boot partition (last 5): failed units, network, input devices, displays, battery, memory, storage, session logs, journal warnings, `dmesg`. Written for us to read, not for publishing: it contains IP and MAC addresses, network names and home paths | `overlay/usr/local/sbin/rg35xxh-bootlog` |
| Identity | model and RAM type from `handtop_profile.read_identity()` / `load()`; the panel variant from `rg35xxh-panel`'s state; platform and boot ABI from `/etc/handtop/boot-abi`; Handtop version from the `handtop` package | `src/profile`, `rg35xxh-panel` |
| App pattern | GTK 3 apps in `src/<app>/handtop_<app>/`, launcher in `overlay/usr/local/share/applications/`, files classed in `build/pkg/classes.txt`, docs in `docs/apps/`; `initial_size()` for the window | `src/update`, `src/media`, `src/controls` |
| Issues | no issue templates, no labels beyond GitHub's defaults; private vulnerability reporting is on (`SECURITY.md`) | `.github/` |
| CI | `tools/ci-checks.sh` from `.github/workflows/ci.yml`; Python only, no Node | |

## Relay: Cloudflare Worker (decided 2026-12-03)

Jason's Cloudflare account, Workers Free plan. Limits that matter (Cloudflare docs, read 2026-12-03): 100,000 requests a day; 10 ms CPU per request (waiting on GitHub doesn't count); 50 subrequests per request; D1 free tier 5 M rows read and 100 k rows written a day, 5 GB, queries fail until 00:00 UTC once exceeded. Handtop's volume is far below all of these; the relay's own limits (below) keep it there.

- Source in `relay/` (JavaScript ES module, `wrangler.toml`, D1 schema in `relay/schema.sql`). Jason deploys with `wrangler deploy`; there is a `staging` environment posting to a test repository.
- **One endpoint**, `POST /v1/reports`, JSON (schema in `relay/README.md` and `src/report`), answered with `{"issue": <number>, "url": "..."}`.
- **The same report ID always gives the same issue:** D1 table `reports(report_id PRIMARY KEY, issue_number, created)`; a retry of a stored ID returns the stored issue without posting again; a row is reserved before posting so two parallel retries can't both post.
- **Limits:** body size, per-IP rate (IP kept only as a salted hash, for the window), a global daily cap; over a limit = HTTP 429 with `Retry-After`, and the device keeps the report queued.
- **Labels from a fixed list only:** `bug` / `enhancement`, `device:<model>` for models in the profiles, `area:<area>` from the user's choice, `needs-triage` when area or model is missing; the relay never creates labels and drops unknown ones.
- **The body is built by the relay** from the report's fields (Markdown, everything the device sent escaped), so the device can't post arbitrary Markdown or mentions; the issue text is exactly what the app's final screen showed.
- The GitHub App's private key is a Worker secret; the repository is fixed in `wrangler.toml`, not taken from the request.

## Device side

1. **Collector** (`src/report/handtop_report/collect.py`): identity (model, RAM type, panel variant, platform, Handtop version, image build date), failed units, and "recent events" from a fixed list of sources (decision 4). Every line goes through the redaction filter.
2. **Redaction filter** (`redact.py`): removes what PLAN.md promises is never collected (network names, IP and MAC addresses, hostnames, user names and home paths, file names, typed text, clipboard). It drops a line it can't make safe instead of guessing. Unit tests with real log lines.
3. **App** (`handtop-report`): Report a problem / Suggest a feature → area (Display, Controls, Sound, Wi-Fi, Bluetooth, Video, Sleep, Update, Apps, Other) → title (pre-filled; editable with the on-screen keyboard) → recent events, each line toggles to `[REDACTED]` and back, "redact all" → final screen with the exact issue text, the notice from PLAN.md and **Submit as public issue**. D-pad and A only; B goes back.
4. **Queue and sender**: the report ID (random UUID) is made when the user presses Submit; the report is written to `~/.local/state/handtop-report/queue/<id>.json` first, then sent. Unsent reports are retried by a user timer (every 15 minutes, only while the queue isn't empty, with the backoff below) and when the app opens; sent ones keep their issue link in a "Sent reports" list.
5. **Before the desktop starts**: `REPORTING.txt` on the boot partition (how to read `logs/` from a PC, what to remove before posting, the issue link), plus GitHub issue templates so reports opened on the website ask for the same fields.

## Decisions (Jason, 2026-12-03)

1. **GitHub credential: a GitHub App** installed only on `handtop` with Issues read & write. Issues come from `handtop-reporter[bot]`; the App's private key is a Worker secret and the relay makes short-lived installation tokens from it.
2. **Relay address: `workers.dev`** (`handtop-report.<subdomain>.workers.dev`). The URL is in a config file in the package (`/usr/local/share/handtop-report/relay.conf`), so an update can move it.
3. **When the relay can't be reached for good** (gone, or a 4xx that won't change): the app copies the **full report text to the clipboard** (`wl-copy`) and offers GitHub's "new issue" page pre-filled with title, area and device info, both as **Open in Chromium** on the device (paste the full text there) and as a **QR code** for a phone. It also says where the full text is saved on the device. Posting this way needs the user's own GitHub account.
4. **Recent events: the proposed set** (2026-12-04, after the device test: kernel, system and sound lines are kept with identifiers replaced; only the network and Bluetooth daemons, the controller services and the session logs are limited to known messages). This boot's journal and kernel messages at warning and above, Handtop's own service logs (input daemon, update, panel, display, External Controller, sleep and wake), session log tails (labwc, Waybar), failed units. Not included: network and Bluetooth logs beyond their state, Chromium, anything else from the user's home.
5. **Limits:** body ≤ 32 KB, recent events ≤ 200 lines; 5 reports per hour per IP; 100 issues a day in total. Over a limit the report stays queued.
6. **Area labels:** Display, Controls, Sound, Wi-Fi, Bluetooth, Video, Sleep, Update, Apps, Other as `area:*` labels, plus `device:<model>` for every model profile; created once by `tools/github-labels.sh` (Jason runs it with `gh`).
7. **Who builds what:** parallel tasks write the relay and the device side, as in P3; Jason creates the GitHub App, the Cloudflare D1 database, the secrets and the test repository, and runs the deploys; staging posts to the test repository and is tested before production.

## Revision after the device test (Jason, 2026-12-04)

The first build was tested on an RG35XX H; these replace the earlier rules where they differ.

1. **No area step.** The area is an optional **tag** on the details page (`area` may be `null` in format 2); a report without a tag, or tagged Other, gets `needs-triage`.
2. **Details on one page:** title and description are edited in place (X opens the system keyboard; a small keyboard button opens Handtop's own keys as a fallback).
3. **Recent events from this boot and the previous one**, always, so a problem that needed a restart keeps its cause. Lines carry their boot, time (UTC), level and group; the app groups them by boot, indents follow-up lines from the same service, and colours errors and warnings. When more lines are found than fit, errors come first, then warnings, then the rest, this boot before the previous one. Failed services are shown only when there are some.
4. **Kernel, system, sound and Handtop update, panel, display and sleep lines** are kept with identifiers and chosen names replaced (`redact_line(strict=False)`); network and Bluetooth daemons, controller and input services and session logs keep only known messages.
5. **Sending:** a timed notice (with the count when several) for reports sent in the background; waiting reports go out as soon as the network is back (NetworkManager hook, and the app while open) and with **Send now**; the retry timer exists only while a report waits (started by a path unit, stopped by the sender) and runs every 5 minutes.
6. **Format 2** (below); the relay accepts formats 1 and 2.
7. **Posting by hand** apologises and walks through the steps, and opens the repository's issue forms (`problem.yml` / `suggestion.yml`) with the title, tag, device fields and description filled in; the forms gain a *Report from the handheld* field for the pasted report. **Try again later** keeps a refused report in the queue instead (same ID, tried every hour and with Send now).

## Tasks

| Task | Area | Branch | Writes |
|---|---|---|---|
| T1 | Report format, collector, redaction, rendering | `p4/t1-collector` | `src/report/handtop_report/{__init__,format,collect,redact,render}.py`, `src/report/tests/` (its tests and the shared vectors) |
| T2 | Relay | `p4/t2-relay` | `relay/`, `tools/github-labels.sh`, `.github/ISSUE_TEMPLATE/` |
| T3 | App screens | `p4/t3-app` | `src/report/handtop_report/app.py` (and `ui_*.py`), `overlay/usr/local/bin/handtop-report`, its `.desktop` file and icon, `docs/apps/reporter.md`, the app's tests |
| T4 | Queue, sender, fallback, packaging | `p4/t4-queue` | `src/report/handtop_report/{queue,send,config,fallback}.py`, `overlay/usr/local/bin/handtop-report-send`, the user timer and service, `overlay/usr/local/share/handtop-report/relay.conf`, `boot-files/REPORTING.txt`, `build/pkg/classes.txt`, `build/pkg/units.txt`, `build/packages/desktop.list` (`qrencode`), `docs/services/report-queue.md`, its tests |

- All four start from the same commit and run in parallel against the interfaces in the appendix; nobody writes another task's files. `CHANGELOG.md`, `AGENTS.md`, `tools/ci-checks.sh` and `.github/workflows/` are changed at integration (tasks give the exact lines).
- Merge order: T1, T2, T4, T3.
- Tests: unit tests for everything (Python's `unittest`; the relay with Node's built-in `node:test`, no npm packages beyond `wrangler` for deploying); the relay against staging; the app's screens in the virtual test on all four models and nine themes; a device test on the RG35XX H (offline queue, retry, the same ID gives the same issue, the fallback).

## Appendix: report format and interfaces

### Report (JSON, `format` 1)

```json
{
  "format": 1,
  "report_id": "0b7c…-uuid4",
  "created": "2026-12-03T10:00:00Z",
  "kind": "problem",
  "area": "wifi",
  "title": "Wi-Fi drops after sleep",
  "text": "optional words from the user",
  "device": {"model": "rg35xx-h", "ram": "ddr4", "variant": "rev6", "platform": "h700",
             "handtop": "0.6.0", "image": "20261201"},
  "failed_units": ["example.service"],
  "events": [{"source": "journal", "line": "…"}, {"source": "kernel", "line": "[REDACTED]"}]
}
```

- `kind`: `problem` | `suggestion`. `area`: `display`, `controls`, `sound`, `wifi`, `bluetooth`, `video`, `sleep`, `update`, `apps`, `other`.
- `title`: 1–120 characters; `text`: ≤ 4000; `events`: ≤ 200, `line` ≤ 300 characters, `source` one of `journal`, `kernel`, `handtop`, `session`; a suggestion has no `events` and no `failed_units`. Any `device` value may be `null` when unknown; `model` must match `^[a-z0-9-]{1,32}$`.
- No control characters except newline in `text`; every string is UTF-8.
- `device.image` is the image's build date: `image=YYYYMMDD` in `/etc/handtop/model`, written by the image build; cards from older images report `null`.

### Format 2 (made since 2026-12-04)

As format 1, with `"format": 2`, `area` either an area or `null` (no tag), and each event
`{"source", "line", "boot": 0 | -1, "time": "HH:MM:SS" (UTC) | null, "level": "error" | "warning" | "info", "group": name | null}`
(`group`: the service or program, `[A-Za-z0-9@._:()/+-]{1,64}`). The issue text for format 2: the table's last row is `Category` (the area's name, or `none`); `### Failed services` only when there are some; the events block is headed `Recent events (N lines, times in UTC)` and holds, per boot, a `--- previous boot ---` / `--- this boot ---` line, then `time mark group: line` per event (`E` error, `W` warning, a space otherwise; `--:--:--` without a time), a line from the same group as the one above indented by the group's width instead. Labels: no `area:` label without a category. Shared vectors `v2-*`.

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

- `format.py` (T1): `AREAS`, `KINDS`, `LIMITS`, `validate(report) -> list[str]` (errors; empty = valid).
- `collect.py` (T1): `device_info() -> dict`, `failed_units() -> list[str]`, `recent_events(limit=200) -> list[dict]` (already redacted), `draft(kind, area) -> dict` (a report without `report_id`, `created`, which the app sets when it builds the preview; title pre-filled for a problem, empty for a suggestion).
- `redact.py` (T1): `redact_line(line) -> str | None` (`None` = drop the line).
- `render.py` (T1): `render(report) -> tuple[str, str, list[str]]` (title, body, labels; the same rules as the relay).
- `config.py` (T4): `relay_url() -> str` (`HANDTOP_REPORT_RELAY`, else `relay.conf`).
- `queue.py` (T4): `submit(report) -> str` (keeps the `report_id` and `created` the app set when it built the preview, so the posted footer is the one the user saw, or sets new ones; refuses an ID already saved; writes the queue file atomically, returns the ID), `pending() -> list[dict]`, `sent() -> list[dict]` (`report_id`, `title`, `issue`, `url`, `sent`), `failed() -> list[dict]` (permanent failures), state under `HANDTOP_REPORT_STATE` or `~/.local/state/handtop-report/`.
- `send.py` (T4): `send_one(report_id, timeout=20) -> Result` (`status`: `sent` / `retry` / `failed`, `issue`, `url`, `message`), `send_pending() -> list[Result]` (respects backoff).
- `fallback.py` (T4): `fallback(report_id) -> dict` (`url`: GitHub's pre-filled "new issue" page with title, area and device info, no labels (GitHub drops them for people without triage access), at most 2000 characters; `text`: the full issue body; `path`: where it is saved), `copy_to_clipboard(text) -> bool` (`wl-copy`), `qr_png(url, path) -> bool` (`qrencode`).
