# Desktop

## Decision: labwc (Wayland)

A stacking window manager with a traditional taskbar look, plus small separate tools for panel, launcher and power menu, styled to behave like a classic desktop.

### Why labwc over XFCE (X11)

- **Per-output scaling** — the 640×480 handheld screen and a 1080p HDMI display can each have their own scale. X11 has one global scale. Key for the HDMI use case.
- **Lighter** — estimated ~120–200 MB idle vs ~250–350 MB for XFCE on 1 GB RAM.
- **Fuller GPU use** — every frame composited on the GPU (Panfrost); no tearing; video frames can go to the screen without CPU copies.
- Wayland is the current standard; XFCE's Wayland support is incomplete.

Trade-off accepted: more setup work (panel, launcher, power menu, settings assembled from separate tools). Old X11-only apps run through XWayland.

### Why not Sway

Sway (ROCKNIX's default) is a keyboard-driven tiling WM — unsuitable for gamepad/mouse-only use.

## Hardware acceleration

- OpenGL/GLES via Panfrost (Mesa) for the compositor and GL apps (browser rendering, Moonlight).
- **Hardware video decode for Moonlight** (H.264/HEVC, up to 1080p60) via the Cedrus V4L2 stateless decoder — see [video-decode.md](video-decode.md). Handtop’s Videos app uses mpv with hardware decoding for H.264, HEVC and VP9.

## Bluetooth without blueman's tray: trade-offs

Since 2026-10-26 blueman's applet and tray no longer run all the time (they took ~55 MB of the
~1 GB; Handtop's own icon + watcher take ~1 MB). What that changes:

- **Pairing is started from the handheld.** blueman's pairing agent (PIN / passkey prompts) runs
  only while Bluetooth Manager is open. Pairing from the handheld's Bluetooth Manager works as
  before; a phone or PC that starts pairing *to* the handheld while the window is closed gets no
  prompt (and may fail). External Controller mode is not affected (it has its own agent).
- **No tray menu.** blueman's right-click menu (quick connect to recent devices, turn Bluetooth
  off, send files) is gone; the same things are in Bluetooth Manager (tap the icon). Already paired
  devices still reconnect by themselves (that is BlueZ / the device, not the applet).
- **No connection pop-ups** ("connected to …") from blueman's applet while the window is closed.
- **No receiving files over Bluetooth (OBEX)** while the window is closed (blueman's transfer
  service lives in the applet). Rarely used on a handheld.
- **Remembering "Bluetooth off" is now Handtop's job.** blueman's applet used to remember the
  on / off choice; bluetoothd alone switches the adapter on at every start (`AutoEnable`, its
  default). `rg35xxh-bluetooth --watch` saves it (`~/.local/state/rg35xxh-bluetooth-power`, not
  during External Controller mode's set-up) and switches Bluetooth off again at log-in, so it is
  briefly on during boot.
- **The icon is a Waybar module, not a tray item**: it sits right after the input-mode icon,
  before Wi-Fi and Tailscale, and has no right-click menu.
- blueman's own tray icon is switched off in the gsettings defaults (`org.blueman.general
  plugin-list`: `!StatusIcon`, plus `!ShowConnected` and `!StatusNotifierItem`, which would load
  it again), so opening Bluetooth Manager does not add a second Bluetooth icon.

## Session start and log out

Auto-login on tty1 starts labwc (`/etc/profile.d/zz-rg35xxh-session.sh`); **Log out** ends labwc, getty logs in again and a fresh session starts. labwc runs `/etc/xdg/labwc/autostart` in its own process group. Wayland clients (Waybar, applets, …) end with labwc, but the helpers that are not (input daemon loop, battery icon animation, Tailscale tray) would outlive it: so each autostart first stops the previous session's process group (its id is kept in `$XDG_RUNTIME_DIR/rg35xxh-autostart.pgid`; `SIGTERM`, then it **waits until the group is gone**, up to 5 s, then `SIGKILL`) and only then starts the new helpers, and resets the failed-start counter that `zz-rg35xxh-session.sh` uses (3 failed starts in a row leave a shell on tty1). It also leaves Screen off if the previous session ended in it ([apps/power-menu.md](apps/power-menu.md)). Found 2026-10-26: after a log-out the taskbar showed two Tailscale icons and two input daemons were running. The first fix stopped the old group without waiting, and the next log-out froze the whole handheld: the old input daemon died while the new one was taking over the gamepad and vibration motor. The wait, and the input daemon's clean exit and single-instance lock, are what prevent this; see [services/input-daemon.md](services/input-daemon.md#stopping-restarting-one-instance) before changing either.

## Home folders and samples

**Downloads**, **Pictures**, **Videos** and **Music** use English names in every language.
A new image already has the folders. After an update the systemd user service
`handtop-user-dirs.service` runs Debian's `xdg-user-dirs-update` when the user manager starts.
It uses `LC_ALL=C` and puts `/etc/xdg/handtop` first in its own `XDG_CONFIG_DIRS` to select
just these four defaults. Debian's original configuration stays in place. This also works with
a personal labwc autostart script. Handtop's labwc session runs its shell script and doesn't
start the XDG autostart target, so Debian's autostart entry doesn't run a second copy.

To change a location, edit `~/.config/user-dirs.dirs`. If you delete one of the folders, the
next run points its entry at your home directory and leaves the folder deleted. A regular file
with the same name is left alone. Videos and Music always use `~/Videos` and `~/Music` and create
them again when they start, so those two come back once you open the app.

New images include **Fractal** and **Game of Life** clips in H.264, HEVC and VP9, Mozart's
**Piano Sonata K. 545, I. Allegro**, a photo of the RG35XX H and the Pocket and Signal wallpapers.
Edit, move or delete them like any other files. Updates leave them alone. The build copies
them after it resets the image home in `10-image.sh`. The six 30-second clips are stored in
`assets/samples/Videos`. Run `bash tools/sample-videos.sh` on a build host with FFmpeg,
libx264, libx265 and libvpx to regenerate them.

## Shell components: Waybar + nwg-drawer + wlogout

| Role | Tool | Notes |
|---|---|---|
| Panel | **Waybar** | Bottom taskbar, classic-desktop styling: open windows, clock, battery, tray |
| Launcher | **nwg-drawer** | Full-screen app icon grid — usable with mouse/D-pad (type-to-search launchers rejected: no keyboard) |
| Power menu | **wlogout** | Full-screen large buttons: Sleep, Restart, Shut down / Battery saver, Log out. Opened by Power (tap) |
| Notifications | **mako** | |

Chosen over LXQt-on-labwc (heavier) and sfwbar (smaller community) for low RAM and gamepad-friendly large targets.

### Session details (implemented)

- Boot → getty auto-login on tty1 → labwc. Logging out restarts the session; after 3 failed starts a shell is left on tty1.
- System-wide defaults in `/etc/xdg/` (labwc, waybar, mako, foot, kanshi); per-user overrides go in `~/.config/`.
- Normal windows open **maximized** (640×480 screen); dialogs keep their size.
- Panel: **Apps** (launcher; blue block with a pixel-art 3×3 app grid) · open windows · input-mode icon · Bluetooth icon · tray (Wi-Fi, Tailscale; pixel-art icons from `tools/icons`) · battery · clock · power (red pixel-art power symbol on the bar, opens the power menu). Even gaps: 8 px between status icons, 12 px around the battery / clock text. Volume and brightness show in the pop-up bar ([services/osd.md](services/osd.md)).
- Launcher: `rg35xxh-drawer` (4 columns at 640 px wide, more on wider screens; 56 px icons, no categories/file search). Power menu: `rg35xxh-power-menu` ([apps/power-menu.md](apps/power-menu.md)). Theme: [apps/theme.md](apps/theme.md).
- Physical keyboard: Super+D apps, Super+Enter terminal, Super+E files, Super+X power menu, Alt+F4 close, Print screenshot.
- **Waybar is kept running** by `rg35xxh-waybar` (labwc autostart): when Waybar exits, it is started again in the current theme after 1 s (the wait doubles up to 60 s while it keeps exiting within 10 s, so a Waybar that cannot start does not spin), and the loop ends with the session. Each exit is logged with its status in `waybar.log`. Added in v0.3.9 after the taskbar was gone on every screen once (2026-11-06, an HDMI layout change; Waybar 0.12 can crash when the screen its bar is on goes away, though the log from that boot was lost). `rg35xxh-theme` then only stops Waybar and lets the loop start the new one, so there are never two taskbars.
- **No xdg-desktop-portal**: it delayed Waybar startup (portal activation timeouts) and is only needed for screen sharing/Flatpak; GTK apps use their own file dialogs.
- Audio: speaker starts at 100 % on a fresh system (`/etc/wireplumber/wireplumber.conf.d/50-rg35xxh.conf`; WirePlumber default is 40 %); the codec DAC and Line Out are set to 100 % by `rg35xxh-hwinit`.
- Memory: zram swap (50 % of RAM, zstd, priority 100) plus a 2 GB swap file `/swapfile` on the SD card (priority 10, created on first boot by `rg35xxh-swapfile`). Chromium flags in `/etc/chromium.d/50-rg35xxh`; uBlock Origin Lite and enhanced-h264ify (YouTube in H.264, so the VPU decodes it: [video-decode.md](video-decode.md)) force-installed by policy (`/etc/chromium/policies/managed/extensions.json`, downloaded on first launch). Both go in one file: Chromium does not merge a list policy that is set in two files of the same directory, so a second file would drop one of the two.
- Component logs: `~/.local/state/session/*.log`, labwc: `~/.local/state/labwc.log`.

## Core use

| Need | Decision |
|---|---|
| Remote desktop to PC | **Moonlight** (PC runs Sunshine). Hardware decoding: 1080p60 HEVC smooth on 5 GHz Wi-Fi. [Moonlight player order](services/input-daemon.md#moonlight-player-order) |
| Parsec | **Not possible** — no Linux ARM64 client |
| External display | mini HDMI, per-output scaling, Display app ([apps/display.md](apps/display.md)) |
| Keyboard/mouse | USB (host port, hub OK) or Bluetooth, alongside the gamepad controls |
| On-screen keyboard | Custom, D-pad navigable, English only (see [services/on-screen-keyboard.md](services/on-screen-keyboard.md)) |
| CJK text | **Display only** (Noto CJK fonts). No input method |

## App list

Selection rule: light apps for 1 GB RAM; Qt apps preferred where equal, since moonlight-qt already loads Qt.

| Purpose | Package(s) | Why |
|---|---|---|
| Remote desktop | `moonlight-qt` (official Moonlight Cloudsmith repo, debian/trixie arm64), started by `handtop-moonlight` so the built-in gamepad doesn't take a silent player slot ([details](services/input-daemon.md#moonlight-player-order)) | Core use case |
| Browser | `chromium` + uBlock Origin Lite + enhanced-h264ify | Smoothest browser tested on this device (see below). Heavy browsing → use the PC via Moonlight |
| File manager | `thunar`, `udisks2`, `gvfs`, `exfatprogs`, `dosfstools`, `eject` | Light, Wayland-capable, familiar. Other drives (TF2 card, USB sticks) mount with a tap — see [apps/files.md](apps/files.md) |
| Terminal | `foot` | Lightest Wayland terminal; stable app_id `foot` for copy/paste detection |
| Text editor | `mousepad` (GUI), `micro` + `nano` (terminal) | Simple; micro supports mouse and Ctrl+C/V |
| Python | `python3`, `python3-venv`, `pipx` | System pip is blocked by Debian; use venvs |
| SSH | `openssh-client`, `openssh-server`, `tmux`, `mosh` | SSH server off by default; Apps → **Enable SSH** ([apps/enable-ssh.md](apps/enable-ssh.md)) sets your own password and turns it on. tmux/mosh survive dropped connections |
| Networking | `network-manager`, `network-manager-gnome` (nm-applet) | Wi-Fi from tray; `nmtui` fallback |
| VPN | `tailscale` (official repo pkgs.tailscale.com, debian/trixie) | Reach the device / PC from anywhere; see [apps/tailscale-login.md](apps/tailscale-login.md) |
| Bluetooth | `bluez`, `blueman` | Taskbar icon: `rg35xxh-bluetooth` (Waybar `image#bluetooth`, Handtop pixel icons: off / on / connected; `--watch` follows BlueZ over D-Bus, ~1 MB, and shows a toast when a device connects or disconnects). Click: Bluetooth Manager (blueman), with blueman's applet (pairing agent) running only while it is open. Replaced blueman's always-running applet + tray (~55 MB) on 2026-10-26; trade-offs below |
| Audio | `pipewire`, `wireplumber`, `pipewire-pulse`, `pavucontrol` | |
| Clipboard | `wl-clipboard` | Required by L3/R3 copy/paste |
| Brightness / volume | `brightnessctl`, `wireplumber` (`wpctl`) | Used by F + Vol and Vol keys; the pop-up bar is Handtop's own `rg35xxh-osd`, see [services/osd.md](services/osd.md) |
| Screenshots | `grim`, `slurp` | |
| Viewers | `ristretto` (images, "Image Viewer"), `qpdfview` (PDF), `mpv` (video, VPU decode — see [video-decode.md](video-decode.md); Handtop controls and buttons in [apps/videos.md](apps/videos.md)), `imv` (hidden second choice for images) | Ristretto since 2026-11-17: GTK3, so it follows the theme, has a thumbnail strip and big toolbar buttons; imv has no interface to browse with. The strip needs `tumbler` (only a recommendation of Ristretto, so listed itself since v0.4.1); it also gives the File Manager picture thumbnails |
| Games | [Doom](apps/doom.md) | One hub for Freedoom, controller setup and three games that need your own data files. Updated cards can install the games from Debian. |
| Media apps | Handtop's **Videos** and **Music** (`src/media`, libmpv through `python3-mpv`) | [apps/videos.md](apps/videos.md), [apps/music.md](apps/music.md) |
| Archives | `xarchiver` | |
| System | `htop`, `git`, `zram-tools`, `systemd-timesyncd` | zram = compressed RAM swap |
| Fonts | `fonts-noto-core`, `fonts-noto-cjk`, `fonts-noto-color-emoji` | CJK and emoji rendering |

Locale `en_US.UTF-8`. The timezone starts at UTC. Choose yours in [Apps → Date & time](apps/datetime.md).

Heavy web browsing is the expected weak point (1 GB RAM).

### File associations

Images open in Ristretto: `/etc/xdg/mimeapps.list` makes it the default for the image types, with
imv second (both are installed and both list the types, and without the list GIO picked imv).

`/usr/local/share/applications/mpv.desktop` is a full entry — `Exec=mpv -- %U`,
an icon, and the video and audio types it handles — with `NoDisplay=true`: it
is the handler for those types and stays out of the drawer.

Two caches decide whether GIO knows that:

- `/usr/share/mime/mime.cache` (shared-mime-info) holds the content types,
- `/usr/local/share/applications/mimeinfo.cache` (desktop-file-utils) holds
  which application handles which type.

Without them GIO can still guess the type of a file but cannot map it to an
application, so Thunar has no handler and falls back to running a literal `%U`
("missing exec"). The image build refreshes both (`build/05-configure-base.sh`);
an in-place update of the overlay has to do the same.

## Browser choice (v0.1.3)

Tested 2026-10-17 on the device: fresh profile per browser, 20 s of scrolling on Wikipedia and on naver.com (ad-heavy), scored 1–5 by hand, CPU and free memory measured during the scroll.

| Browser | Score (wiki / naver) | CPU | Free RAM |
|---|---|---|---|
| Firefox ESR 153 + uBlock Origin (until v0.1.2) | 2 / 1 | 88 % / 90 % | ~210 MB |
| Firefox + uBlock Origin Lite | 2.5 / 1.5 | 83 % / 77 % | 196–308 MB |
| Firefox, no ad blocker | 2.9 / 2 | 64 % / 69 % | 232–300 MB |
| Epiphany (WebKitGTK) | 2.7 / 2.7 | 39 % / 60 % | 324–456 MB |
| Chromium 155, no ad blocker | 3.5 / 3 | 43 % / 37 % | 374–463 MB |
| **Chromium 155 + uBlock Origin Lite** | **4 / 3** | **38 % / 40 %** | **379–434 MB** |

Earlier rounds showed Firefox's rendering path (GPU/CPU WebRender, Wayland/X11), CPU governor, smooth scrolling and frame rate made no noticeable difference; full uBlock Origin alone took 110–270 MB in Firefox's extension process.
