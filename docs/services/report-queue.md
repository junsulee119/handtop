# Reporter queue

Submitting saves the approved report in the signed-in user's
`~/.local/state/handtop-report/queue/` before a request can start. The state directories
have mode 0700 and the per-report JSON files have mode 0600. A retry uses the saved UUID and
report. Temporary writes are synced before an atomic rename, and the directory changes
are synced afterward. The sender saves a receipt or permanent failure to the record before
moving it into `sent/` or `failed/`. If interrupted between saving the result and moving
the record, the next sender completes the move. If interrupted before saving a receipt, it
retries with the same ID so the relay can return its existing issue.

Nothing runs on a schedule while the queue is empty. Three things send waiting reports,
and all share one lock:

- **The retry timer, only while a report waits.** `handtop-report-send.path` (enabled
  for every user) watches the queue directory and starts `handtop-report-send.timer`
  when a report is queued, and at log-in if one still waits. The timer runs the sender
  30 seconds later and then every 5 minutes. When the queue is empty the sender stops
  the timer. The service starts only when the queue isn't empty and runs at low
  priority.
- **The network coming back.** NetworkManager runs `handtop-report-online` (linked from
  `/etc/NetworkManager/dispatcher.d/90-handtop-report`) when a connection comes up or
  reaches full connectivity. If the desktop user is logged in and has waiting reports, it
  starts `handtop-report-send-now.service` in their user manager, which sends every
  waiting report at once, whatever its retry time. The app does the same while it is
  open, and **Send now** in Sent reports too.
- **The app**, on opening (reports whose retry time has come) and on Submit.

An offline attempt waits 1, 5, 15 and then 60 minutes before the timer tries again. A
rate-limit response uses the relay's `Retry-After` when usable. A clock correction
backward allows a fresh attempt with the same ID. Reports sent in the background show a
timed notice: "Report sent, posted as issue #N", or "N reports sent" with their numbers;
a report the relay refused for good gives "A report needs posting by hand".

The relay origin and fallback repository are in
`/usr/local/share/handtop-report/relay.conf`. The sender waits for a deployed relay
address when the file contains the bundled placeholder. For development,
`HANDTOP_REPORT_RELAY` overrides the origin (HTTPS or loopback HTTP), and
`HANDTOP_REPORT_STATE` overrides the state directory for the app and command-line
sender. The path unit, the services' conditions and the NetworkManager hook check the
default directory. The sender posts only the
stored report, with redirects disabled.

The app shows queued reports, sent issue links and permanent failures. On a permanent
failure it saves the full Markdown body in `~/Documents/handtop-report-<id>.md` and
offers the repository's issue form (`.github/ISSUE_TEMPLATE/problem.yml` or
`suggestion.yml`): the link selects the form and fills in the title, tag, model (the
form's option for the profile's name), RAM type, panel, Handtop version, image date and
the user's description, in that order while the URL stays within 2,000 characters; the
form adds its own label. The events and the rest of the report go into the form's
*Report from the handheld* field by hand, from the clipboard or the saved file.
`src/report/tests/test_templates.py` checks that the forms have these fields and an
option for every model profile. **Try again later** (`queue.retry_later`) moves a refused report from `failed/`
back to `queue/` under the send lock, with its ID and a retry time an hour away, for when
the report service is down or being fixed; the timer, the network hook and **Send now**
then send it like any waiting report. `REPORTING.txt` on the
boot partition explains how to share a cleaned excerpt if the desktop does not start.

Use `journalctl --user --user-unit=handtop-report-send.service` (and
`handtop-report-send-now.service`) for sender diagnostics. Corrupt
records are moved into `corrupt/` for recovery. Journal messages never include the
report contents, remote error text or the names of local files.
