# Boot screen

From early boot until the desktop appears, the handheld shows the Handtop boot screen instead of
console text: the logo on the left with keys lighting up on its keyboard like someone typing, and a
box on the right with the live boot log.

| Piece | What it does |
|---|---|
| `rg35xxh-bootlogo.service` | Starts as early as systemd can (`DefaultDependencies=no`, before `sysinit.target`; the root file system is mounted by the kernel already). Runs `rg35xxh-bootlogo show`. |
| `rg35xxh-bootlogo show` | Detaches the text console from the framebuffer (`/sys/class/vtconsole/vtcon*/bind`, the "frame buffer device" one) so no login text or cursor draws over the screen, writes the still logo (`bootlogo.xrgb.gz`, 2 KB) to `/dev/fb0` at once, then runs `rg35xxh-bootsplash`. |
| `rg35xxh-bootsplash` (`src/bootsplash`) | The animation and the log, drawn straight into `/dev/fb0` (XRGB8888). Keys: 3 lit keys walking across the keyboard, ~8 frames/s, only the logo rows redrawn. Log: `journalctl -b -f -o cat _PID=1` (started again every second until journald is up), one line per unit: `..` while it starts, `OK` when started / finished / mounted / reached, `FAIL` in red (stays). Descriptions, not unit names; cut with "…". Plain C, libc only. The logo, per-size layouts and a pre-rendered Noto Sans Mono come from `assets.h` (`tools/icons/gen_logo.py`). Stops after 180 s at the latest. |
| `rg35xxh-bootlogo-done.service` | After `getty@tty1` (`Type=simple`, so `multi-user.target` does not wait for it): waits until labwc runs (up to 60 s), 2 s more, stops the boot screen and gives the framebuffer back to the text console, so logging out or a failed desktop start shows text again. |

On Dec 24 and 25 (the clock systemd restored from the last shutdown) a few snowflakes drift
through the plain background, never over the logo, the title or the log box: the boot-time touch
of the Christmas easter egg ([apps/seasonal.md](../apps/seasonal.md)). The theme's snow effect
doesn't reach this screen.

Not covered: the first 1-2 s (U-Boot and the kernel) before systemd starts.

The animation uses the framebuffer's visible size. At 720×480 the log gains columns, and at
720×720 it gains rows and the logo grows by a whole pixel scale. Other sizes use the 640×480
canvas, centred where there is room. The early still written by the launcher uses the legacy
asset until the animation writes its first frame. The animation keeps one in-memory canvas and
shares the logo and font data between sizes.

To draw a frame without a framebuffer, run
`rg35xxh-bootsplash --dump out.ppm FRAME [WIDTH HEIGHT] < journal-lines.txt`.
The PPM uses the selected layout's dimensions.

Build: `build/07c-bootsplash.sh` (cross-compiled against the rootfs, like the volume bar).
