# Reporter queue

Submitting saves the approved report in the signed-in user's
`~/.local/state/handtop-report/queue/` before a request can start. The state directories
have mode 0700 and the per-report JSON files have mode 0600. A retry uses the saved UUID and
report. Temporary writes are synced before an atomic rename, and the directory changes
are synced afterward. The sender saves a receipt or permanent failure to the record before
moving it into `sent/` or `failed/`. If interrupted between saving the result and moving
the record, the next sender completes the move. If interrupted before saving a receipt, it
retries with the same ID so the relay can return its existing issue.

The app retries on opening. The user timer checks every 15 minutes and starts the sender
only when the default queue directory is nonempty. Both entry points share one lock. The
timer runs at low priority and follows the lifetime of the user manager. An offline
attempt waits 1, 5, 15 and then 60 minutes between retries. A rate-limit response uses
the relay's `Retry-After` when usable. The next app or timer run after that wait makes the
attempt. A clock correction backward allows a fresh attempt with the same ID.

The relay origin and fallback repository are in
`/usr/local/share/handtop-report/relay.conf`. The sender waits for a deployed relay
address when the file contains the bundled placeholder. For development,
`HANDTOP_REPORT_RELAY` overrides the origin (HTTPS or loopback HTTP), and
`HANDTOP_REPORT_STATE` overrides the state directory for the app and command-line
sender. The timer's condition checks the default directory. The sender posts only the
stored report, with redirects disabled.

The app shows queued reports, sent issue links and permanent failures. On a permanent
failure it offers a GitHub issue form and saves the full Markdown body in
`~/Documents/handtop-report-<id>.md`. The form URL contains the title, area,
device summary; no labels, since GitHub drops them for people without triage access. A field that would make it longer than 2,000 characters is
omitted from the URL. To post manually, sign in to GitHub and paste the full body
from the clipboard or the saved file. If GitHub rejects the labeled link, open a
new issue from the repository and use the saved body there. `REPORTING.txt` on the
boot partition explains how to share a cleaned excerpt if the desktop does not start.

Use `journalctl --user --user-unit=handtop-report-send.service` for sender diagnostics. Corrupt
records are moved into `corrupt/` for recovery. Journal messages never include the
report contents, remote error text or the names of local files.
