# Date & time

Open **Apps → Date & time** to see the local time, date, timezone and clock sync status.
Press A on **Change timezone**, then pick a region and a city. For UTC, pick **UTC**
in the region list. Use the D-pad to move the pointer and A to select or drag the
city list's scrollbar. B goes back. The list is available offline.

**Synchronised** means the system clock has synced. The status can still say this
after Wi-Fi is turned off. **Not synchronised yet** means the system reports that
the clock has yet to sync. **Sync status unknown** means the app could not read
that status.

## Taskbar clock

Choose **24-hour** or **12-hour** under **Taskbar clock**. Handtop starts with
24-hour time and saves the choice in `~/.config/rg35xxh/clock-format`. The
taskbar briefly reloads when you change it. If you provide a Waybar config,
the clock follows your config and the app shows where the format comes from.

## Set the timezone from Windows

Fill in `TIMEZONE=Asia/Seoul` (or another timezone ID from `timedatectl list-timezones`)
in `wifi.txt` on **RG35XXHBOOT**, then eject the card and boot. Add the line if
your card has an older template. This also works with an empty SSID or a
network that was already imported.

The import records the last successfully applied value from the file. Later
changes in the app survive subsequent boots as long as the file keeps that same
value. To reapply it, boot once with an empty `TIMEZONE=` line, then restore the
value and boot again. Clearing the line leaves the current timezone in effect.
A failed timezone import is recorded in
`journalctl -b -u rg35xxh-wifi-import.service` and Wi-Fi setup continues.

## How it works

Handtop starts in UTC. The picker uses the system timezone database, so it
needs no internet access or location lookup. The app asks systemd-timedated to
apply the choice. The installed polkit rule grants the timezone action to the
configured Handtop desktop user in an active local session. Polkit uses its
normal policy for other subjects and actions. Both the app and the boot import
give timedated a time limit.
The taskbar clock reads the new zone on its next update. Handtop updates
preserve the system timezone.
