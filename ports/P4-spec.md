# P4: the reporter app (spec)

**Status (2026-12-03): draft; decisions 1–4 made, 5–7 open.** Once Jason has answered them this file becomes the contract the P4 tasks follow; a task that needs to break it stops and says so instead of inventing its own rule. Background: [PLAN.md](PLAN.md) ("Reporter app").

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
4. **Queue and sender**: the report ID (random UUID) is made when the user presses Submit; the report is written to `~/.local/state/handtop-report/queue/<id>.json` first, then sent. Unsent reports are retried when a network comes up and when the app opens; sent ones keep their issue link in a "Sent reports" list.
5. **Before the desktop starts**: `REPORTING.txt` on the boot partition (how to read `logs/` from a PC, what to remove before posting, the issue link), plus GitHub issue templates so reports opened on the website ask for the same fields.

## Decisions (Jason, 2026-12-03)

1. **GitHub credential: a GitHub App** installed only on `handtop` with Issues read & write. Issues come from `handtop-reporter[bot]`; the App's private key is a Worker secret and the relay makes short-lived installation tokens from it.
2. **Relay address: `workers.dev`** (`handtop-report.<subdomain>.workers.dev`). The URL is in a config file in the package (`/usr/local/share/handtop-report/relay.conf`), so an update can move it.
3. **When the relay can't be reached for good** (gone, or a 4xx that won't change): the app copies the **full report text to the clipboard** (`wl-copy`) and offers GitHub's "new issue" page pre-filled with title, area and device info, both as **Open in Chromium** on the device (paste the full text there) and as a **QR code** for a phone. It also says where the full text is saved on the device. Posting this way needs the user's own GitHub account.
4. **Recent events: the proposed set.** This boot's journal and kernel messages at warning and above, Handtop's own service logs (input daemon, update, panel, display, External Controller, sleep and wake), session log tails (labwc, Waybar), failed units. Not included: network and Bluetooth logs beyond their state, Chromium, anything else from the user's home.

## Still open

5. **Limits.** Proposed: body ≤ 32 KB, recent events ≤ 200 lines; 5 reports per hour per IP; 100 issues a day in total. Over a limit the report stays queued.
6. **Area labels.** Display, Controls, Sound, Wi-Fi, Bluetooth, Video, Sleep, Update, Apps, Other as `area:*` labels, created once by `tools/github-labels.sh` (Jason runs it with `gh`).
7. **Who builds what.** Proposed: GPT tasks write the relay and the device side like P3; Jason creates the GitHub App, the D1 database and the secrets and runs the deploys; Claude reviews and tests against staging.

## Tasks (proposed, after the questions)

| Task | Area | Branch |
|---|---|---|
| T1 | Report format, collector, redaction filter + tests (`src/report`) | `p4/t1-collector` |
| T2 | Relay (`relay/`), its tests, labels script, issue templates | `p4/t2-relay` |
| T3 | App screens (`src/report` UI, launcher, docs) | `p4/t3-app` |
| T4 | Queue, sender, retry triggers, `REPORTING.txt`, packaging (`classes.txt`), CI | `p4/t4-queue` |

T1 writes the report format first in this file's appendix so T2–T4 can run in parallel against it, as P3 did with the profile helper. Tests: unit tests for everything; the relay against staging; the virtual test gets the app's screens on all four models; a device test on the RG35XX H (offline queue, retry, same ID → same issue).
