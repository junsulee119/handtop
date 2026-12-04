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
failure it offers a GitHub issue form and saves the full Markdown body in
`~/Documents/handtop-report-<id>.md`. The form URL contains the title, the tag and the
device summary, without labels (GitHub drops them for people without triage access). A
field that would make it longer than 2,000 characters is omitted from the URL. To post manually, sign
in to GitHub and paste the full body from the clipboard or the saved file. `REPORTING.txt` on the
boot partition explains how to share a cleaned excerpt if the desktop does not start.

Use `journalctl --user --user-unit=handtop-report-send.service` (and
`handtop-report-send-now.service`) for sender diagnostics. Corrupt
records are moved into `corrupt/` for recovery. Journal messages never include the
report contents, remote error text or the names of local files.
