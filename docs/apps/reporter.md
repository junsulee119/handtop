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

**Continue** shows the public preview: the exact title and text of the GitHub issue,
including the report ID at the bottom, under the notice that everything shown is posted
as a public issue anyone can read. Nothing is saved or sent before you select **Submit as
public issue**. Typed text elsewhere, the clipboard, file names, network names and
addresses are never collected; the collector removes them from event lines before you
see them.

The recent events come from this boot: kernel warnings, warnings from system services
and the sound services (PipeWire, WirePlumber), Handtop's own services, and the desktop
session's logs. The desktop user reads the system journal as a member of `systemd-journal`
(set by the image; an update adds it on older cards, from the next log-in).

Every line is cleaned before you see it. Addresses (IP, MAC, Bluetooth), disk serial
numbers and IDs, paths, links, e-mail addresses, the device's host name and your user
name are replaced by placeholders such as `<ip>` or `<path>`; so are names people choose
that the kernel prints (USB product and maker strings, input and controller names) and
quoted free text. Kernel warning dumps keep only their `WARNING:` line. Lines from the
network and Bluetooth services, the controller modes and the session logs are kept only
when they are one of the messages the reporter knows, because those logs name networks
and devices in free text. A message repeated during the boot is shown once, with how
often it came.

After Submit the report is saved first, then sent:

- **Posted as issue #N** with its link and **Open in Chromium**.
- **Saved. It will be sent when you're online.** The report stays in the queue and goes
  out with the same report ID, from the app or the background timer
  ([report queue](../services/report-queue.md)), so a retry never makes a second issue.
- If the report can't be posted this way (the relay refuses it for good), the app goes
  straight to posting it by hand, below.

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
