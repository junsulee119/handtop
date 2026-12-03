# Reporter

Open **Reporter** from the app drawer. Use the D-pad to move the pointer and A to select.
**Back** or B returns to the previous screen. The arrow buttons at the bottom of a long
page scroll it.

Choose **Report a problem** or **Suggest a feature**, then choose the area. The reporter
collects the device details in the background. A problem starts with a suggested title.
Select **Edit title** or **Edit details** to open the keyboard. **Done** keeps the edit.
A suggestion needs a title. Details are optional for both kinds.

For a problem, select an event to replace its text with `[REDACTED]`. Select it again to
restore the text the collector showed you. **Redact all** and **Restore all** apply to the
whole list. The draft stays in the window until you go back to the start or close it.

Public submission needs a preview of the exact issue, including its report ID. The app
stops at preview while the queue cannot supply that ID before submission.

## Reports already in the queue

**Sent reports** shows waiting reports, sent issues and reports that need to be posted by
hand. Opening Reporter retries saved reports whose retry time has arrived. Select a sent
issue to open it in Chromium.

Select a report that needs manual posting to copy its full text and see the saved file's
location. **Open in Chromium** and the QR code open GitHub's issue form with the title
and device details filled in. Sign in to GitHub, paste the full text, and review the
issue before posting it. If the clipboard or QR code is unavailable, use the URL and
the saved file shown there.

For problems before the desktop opens, see `REPORTING.txt` on the SD card's boot
partition. The Reporter icon can be rebuilt with
`python3 tools/icons/gen_reporter_icon.py overlay/usr/local/share/icons/hicolor/scalable/apps`.
