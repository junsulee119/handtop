# Christmas snow (`handtop-seasonal`)

A small easter egg for the holidays. Nothing to open: it starts with the desktop.

- **Dec 20 – 25:** snow falls over the wallpaper and piles up on the taskbar's top edge. The pile grows a little every day until Christmas; the snow is thicker on Christmas Eve evening and on Christmas Day.
- **Dec 26 – 27:** the last flakes fall and the pile melts away.
- **Every 20–40 minutes** a small sleigh crosses the top of the screen (Santa in a red hat, and the lead reindeer has a red nose). The first one comes 10–25 minutes after the desktop starts. Only time with the snow moving counts: a maximized app, the screen off or Battery saver hold the sleigh back, so it never flies by unseen. No sleigh on Dec 27, when the pile is melting.
- **Christmas Day:** the first log-in shows one "Merry Christmas from Handtop" notice. Once a year, never again that day.
- **Dec 24 – 25 at boot:** a few flakes drift around the boot logo (see [services/boot-screen.md](../services/boot-screen.md)).

The days follow the handheld's local time. The pile's height comes from the date, so it is the same after a restart.

## Turning it off

Theme app → **Christmas snow on the desktop** (shown in December up to the 27th). It turns off the date easter egg; the change takes effect within a second. The setting is the file `~/.config/rg35xxh/seasonal` (`on` / `off`).

## Themes with snow

A theme can switch the snow on whenever it is applied, any day of the year: `"effects": ["snow"]` in its `theme.json` ([theme-format.md](../theme-format.md)). Snow, pile and sleigh then show at a fixed level; the notice and the boot-logo flakes stay date-only. The off switch above doesn't touch a theme's own snow: changing theme does. Older Handtop versions ignore the field.

## Cost

- Out of season, and with the switch off, there is nothing on screen: the program checks the clock and its switches once a second.
- In season it draws about 10 frames a second on one transparent layer above the wallpaper and below every window, and only the small areas that changed are drawn again. Taps and clicks go straight through it.
- It pauses (the pile stays, nothing moves) while a window is maximized or full screen, while the screen is off and while Battery saver is on. Sleep stops it like every other program.
- With an external monitor it follows the screens: when the layout changes (Display app, docking, the keyboard panel), it makes its overlay again for the screen in use, within a second. Before, the compositor left the old overlay at the handheld's size when that screen went off, and it showed through on the monitor as a 640-pixel line of snow (fixed 2026-12-09).
- Because it sits below windows, the pile is only seen on the desktop: a maximized app covers it.

## For developers

- Source: `src/seasonal/handtop-seasonal.c`, plain C with Wayland's `wl_shm`, `wlr-layer-shell` and `wlr-foreign-toplevel-management` (to see maximized windows); built by `build/07b-osd.sh` with the OSD, shipped in `handtop-desktop`, started from labwc's autostart (log: `~/.local/state/session/seasonal.log`).
- The process name is cut to 15 characters by the kernel (`handtop-seasona`), so `pkill -x handtop-seasonal` finds nothing: use `pkill -f '^handtop-seasonal'` / `pgrep -f`.
- Test without waiting for December: `HANDTOP_SEASONAL_NOW="2026-12-24 21:00"` pretends the clock started there and `HANDTOP_SEASONAL_SLEIGH=5` sends the first sleigh after 5 seconds. `handtop-seasonal --dump out.ppm 640 440 4` draws 4 seconds without a display (`src/seasonal/tests`). The virtual test takes a `seasonal` screenshot on Christmas Eve evening.
