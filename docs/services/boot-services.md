# Boot and system services

Small services that run at boot or in the background. All are in `overlay/` (scripts in `/usr/local/sbin`, units in `/etc/systemd/system`) and enabled by `build/09-services.sh` unless noted (on cards updated from an older release, the package enables a unit it brings once: `build/pkg/units.txt`).

| Service | What it does |
|---|---|
| `rg35xxh-hwinit` | Hardware setup at every boot, ported from ROCKNIX's H700 quirks: CPU/GPU governors, audio DAC and Line Out levels, LEDs. Enabled by `build/06-hardware.sh`. See [../rocknix-quirks.md](../rocknix-quirks.md) |
| `rg35xxh-panel` | Every boot, before the desktop: on models whose profile names a panel check, reads the board's screen-panel pin (PE6) and makes `dtb.img` the matching device tree (RG35XX H: regular or rev6), restarting once if it had to switch; `panel.txt` on the boot partition overrides. See [panel.md](panel.md) |
| `rg35xxh-resize-root` | First boot: grows the root partition and filesystem to fill the SD card (once) |
| `rg35xxh-swapfile` | 2 GB swap file on the SD card behind zram (priority 10); created on first boot after the resize, enabled on every boot |
| `rg35xxh-ssh-keygen` | First boot: generates the SSH host keys (the image ships without them) |
| `rg35xxh-wifi-import` | Every boot: imports `wifi.txt` from the boot partition into NetworkManager, then blanks the password in the file ([../flashing.md](../flashing.md)). A profile for the same SSID is replaced only after the new one was added (temporary name `wifi-<SSID> (importing)`, then renamed), so a password NetworkManager refuses (WPA: 8–63 characters) keeps the old, working profile and leaves the password in the file (codebase audit 2026-10-30, M11). Tested by `tools/test-wifi-import.sh` (fake nmcli), and on the device with the real NetworkManager and a made-up SSID (2026-11-02): good password → profile added; 5-character password → refused, old profile and the password in the file kept; new password → one profile with the new password |
| `rg35xxh-bt-check` | Every boot, from early boot (`sysinit`, runs ~30 s, nothing waits for it): records how the Bluetooth chip starts (`logs/bt-NNNN.txt`, last 5) and, if the chip stays mute, rebinds its driver once. See [../hardware.md](../hardware.md), "Bluetooth at boot" |
| `rg35xxh-bootlog` (+ timers) | Diagnostic log on the boot partition (`logs/boot-NNNN.txt`, last 5 kept): `rg35xxh-bootlog.timer` 60 s after boot, `rg35xxh-bootlog-update.timer` 3 min after boot (whether or not the desktop is up by then) |
| `rg35xxh-tailscale-operator` | Makes the desktop user Tailscale operator, so the tray and `tailscale up/down` work without sudo ([../apps/tailscale-login.md](../apps/tailscale-login.md)) |
| `rg35xxh-btpad`, `rg35xxh-btclassic`, `rg35xxh-usbpad`, `rg35xxh-switchpad`, `rg35xxh-switchbt` | External Controller modes; started by the app only, never at boot ([../apps/external-controller.md](../apps/external-controller.md)) |
| `rg35xxh-drive-notify@`, `rg35xxh-drive-removed@` | Toasts for plugged / removed drives, started by udev ([../apps/files.md](../apps/files.md)) |
| `rg35xxh-device-notify@` | Toasts for USB devices plugged in / out and for the charger, started by udev ([device-notify.md](device-notify.md)) |
| `rg35xxh-cpucap` | Battery saver's CPU speed cap (sudo, `on` / `off` only; [../apps/power-menu.md](../apps/power-menu.md)) |
| `rg35xxh-lowpower` | Low-power state of the old "Screen off" mode (not in the power menu any more; [../apps/power-menu.md](../apps/power-menu.md)) |

Desktop-session programs (labwc autostart, as the user): the input daemon ([input-daemon.md](input-daemon.md)), the volume/brightness bar ([osd.md](osd.md)), Waybar (kept running by `rg35xxh-waybar`) with `rg35xxh-battery --animate` (battery icon) and `rg35xxh-inputmode` (input-mode icon), swayidle → `rg35xxh-autosleep`, `rg35xxh-lowbattery --watch` (low-battery warning and shutdown), `rg35xxh-battery-saver --apply` (Battery saver's CPU cap), mako, nm-applet, `rg35xxh-bluetooth --watch` (Bluetooth icon), `tailscale systray`, kanshi → `rg35xxh-display`.
