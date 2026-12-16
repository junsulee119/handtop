# Handtop

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="media/logo/handtop-wordmark-dark-xmas.png">
    <img src="media/logo/handtop-wordmark-light-xmas.png" width="442" alt="Handtop logo: a pixel-art RG35XX H wearing a Santa hat, showing a desktop, a keyboard and a mouse pointer">
  </picture>
</p>

A full Debian desktop for **Anbernic handhelds**: the RG35XX H, and from v0.6.0 the RG35XX SP,
RG40XX V and RG CubeXX as **"Test required"** ([help us test](#other-handhelds-test-required)).
It turns the handheld into a pocket Linux computer: SSH, Moonlight remote desktop, Tailscale, a web browser, a terminal,
an external monitor over mini HDMI, and everything else Debian's arm64 archive offers.

<p align="center">
  <img src="media/handheld.webp" width="560" alt="RG35XX H running Handtop: Firefox on the labwc desktop with the Waybar taskbar">
</p>

- **Hardware layer:** kernel, U-Boot, device trees and firmware from [ROCKNIX](https://github.com/ROCKNIX/distribution) `20261001` (kernel 7.2)
- **Userspace:** Debian 13 "trixie" (arm64)
- **Desktop:** labwc (Wayland) + Waybar + nwg-drawer + wlogout, at the built-in screen's own size (640×480, or 720×720 on the CubeXX)
- **Controls:** a custom input daemon turns the gamepad into mouse + keyboard, with an on-screen keyboard

Status: [![Latest release](https://img.shields.io/github/v/release/Handtop/handtop?label=latest%20release)](https://github.com/Handtop/handtop/releases/latest). Developed and tested on the RG35XX H; the RG35XX SP and RG40XX V have their first test reports, the RG CubeXX is waiting for its first tester.

<p align="center">
  <img src="media/handtop-v0.6.0.png" width="800" alt="Handtop v0.6.0: the RG35XX H, RG CubeXX, RG35XX SP and RG40XX V running Handtop, with the Christmas Eve theme, the app drawer and the Reporter app">
</p>

https://github.com/user-attachments/assets/5b9c8174-7347-4bde-bfd1-8e235b3e2d23

<sub>The video shows Big Buck Bunny playing on YouTube: © Blender Foundation, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), [peach.blender.org](https://peach.blender.org).</sub>

## Features

- **Doom and things to try** (new in v0.6.2): Apps → Doom with two free Freedoom games; Downloads, Pictures, Videos and Music folders, with sample videos, music and pictures on new images ([docs/apps/doom.md](docs/apps/doom.md))
- **Date & time** (new in v0.6.1): Apps → Date & time sets the timezone (by region and city, or search) and a 12- or 24-hour clock; `TIMEZONE=` in `wifi.txt` sets it before the first boot ([docs/apps/datetime.md](docs/apps/datetime.md))
- **Other handhelds** (new in v0.6.0): one image per model, each set up from its own profile (screen, buttons, sticks, lid, LEDs); the RG35XX SP, RG40XX V and RG CubeXX as "Test required" (see [Other handhelds](#other-handhelds-test-required))
- **Reporter** (new in v0.6.0): Apps → Reporter sends a problem report or a feature suggestion from the handheld as a public GitHub issue, with the model and system logs filled in; you see and can trim everything before it's sent, and it waits for Wi-Fi when offline ([docs/apps/reporter.md](docs/apps/reporter.md))
- **Christmas** (new in v0.6.0): the **Christmas Eve** theme, and from Dec 20 snow that falls on the desktop and piles up on the taskbar, with a sleigh now and then ([docs/apps/seasonal.md](docs/apps/seasonal.md))
- **Updates without reflashing** (new in v0.5.0): Apps → Update installs Handtop's new releases and Debian's updates while the handheld restarts, survives power cuts, and can go back to the release you had (see [Updates](#updates))
- **Themes** (new in v0.4.0): ten looks built in, your own copies, shareable theme files (see [Themes](#themes))
- **Controls app** (new in v0.4.1): remap every button (also D-pad, Volume, F, Power), button combinations, macros you build or record, pointer / scroll / stick / vibration settings with live previews, profiles that switch by themselves per app; every risky change runs 15 s on trial and undoes itself
- **Videos, Music and Image Viewer** (new in v0.4.1): hardware-decoded videos with resume and big themed controls, a music player that keeps playing with the screen off, a picture viewer with a thumbnail strip
- Desktop mode by default: stick / D-pad pointer, A/B clicks, right-stick scrolling, L1/R1/R2 = Esc/Enter/Backspace, L3/R3 = copy/paste
- On-screen keyboard (X), navigable with the D-pad
- Gamepad mode (tap Start) drives an Xbox 360 pad, e.g. for Moonlight and games; the pad is always there, so a game started in desktop mode finds it too; hold Start 1 s to go back
- **BT Controller mode**: the handheld becomes a Bluetooth gamepad for your PC or phone; over a USB cable it can also be a wired Xbox 360 or **Nintendo Switch** controller
- **Moonlight** with **hardware video decoding** (H.264/HEVC up to 1080p60) via the Cedrus decoder
- **Tailscale** with tray icon and a QR-code login launcher
- **HDMI**: hot-plug, monitor-only / extend / mirror modes, rotation of the monitor (90°, 180°, 270°), a wallpaper fitted to each screen, keyboard panel on the handheld when the monitor is the only screen
- Notifications when USB or Bluetooth devices connect or disconnect, the charger is plugged in or out, the battery is full, or the monitor is unplugged
- Sleep (s2idle) from the power menu or after 10 min idle; Power tap wakes
- **Battery saver** (power menu, or tap the battery on the taskbar): CPU capped at 1.0 GHz, screen dimmed; low-battery warning at 10 % and a clean shutdown at 5 %
- Charges while switched off (power button boots)
- Wi-Fi (and the timezone) set up from Windows/macOS by editing `wifi.txt` on the boot partition
- Chromium with uBlock Origin Lite and enhanced-h264ify (installed automatically on first launch when online; the second makes YouTube play on the hardware decoder); zram + 2 GB swap file
- Boot logs written to the FAT partition, readable from any PC

Full control map: [docs/services/input-daemon.md](docs/services/input-daemon.md).

## Themes

Ten looks are built in, including **Retro**, **Glass**, **Pocket**, **Signal** and the new **Christmas Eve**. Switch in
**Apps → Theme**, make your own copy with new colours, or design a theme from scratch (by hand or
with an AI agent) and share it as one file.

<p align="center">
  <img src="media/themes/themes-gallery.png" width="640" alt="The ten built-in themes with the app drawer open: Handtop dark and light, Retro, Glass, Pocket, Signal, Debian, High contrast, Grayscale and Christmas Eve">
</p>

How to change, share and design themes: [docs/themes.md](docs/themes.md).

## Install

You need a microSD card (16 GB or larger) and balenaEtcher or Rufus.

1. Download `handtop-<date>-<version>-rg35xx-h.img.xz` and its `.sha256` from the [latest release](https://github.com/Handtop/handtop/releases/latest) (the RG35XX H's image; other models: see [below](#other-handhelds-test-required)). If that image does nothing at all on power-on (no LED), your unit has DDR3 RAM: use the `-DDR3` image instead.
2. Flash the `.img.xz` directly (no need to unpack). If Windows offers to format the card afterwards, choose **Cancel**.
3. Optional: on the `RG35XXHBOOT` drive, fill in `wifi.txt` (SSID, password, country, timezone).
4. Put the card in the **TF1** (left) slot and power on. The first boot takes longer (the system grows to fill the card).

**Login:** user `rg`, password `rg35xxh` (used for sudo). **SSH is off by default**:
open Apps → **Enable SSH**, which makes you choose your own password first.

RG35XX H units come with one of two screen panels. Handtop checks the board at every start and
uses the matching one, restarting once if it had to switch. If the screen stays garbled or black,
write the other variant listed in `panel.txt` on the boot partition (RG35XX H: `rev6` or `regular`).
Details: [docs/flashing.md](docs/flashing.md).

## Other handhelds (Test required)

Handtop now builds an image for other handhelds with the same chip (H700): the **RG35XX SP**,
**RG40XX V** and **RG CubeXX**. They come from the same code as the RG35XX H release, set up for each
model from public sources. The SP and RG40XX V have their first test reports; each needs more
confirmation to become supported ([the rules](ports/README.md#what-the-statuses-mean)), and the CubeXX still needs its first tester. If you have one,
**you can help**: flash the image from the "Test required" pre-release, go through a
15-minute checklist, report what doesn't work with the Reporter, and get the fixes as updates.

- Step by step: [docs/testing.md](docs/testing.md)
- Where each model stands: [ports/README.md](ports/README.md)
- Images: `handtop-<date>-<version>-<model>.img.xz` (and `-DDR3`), in the newest **"Test required"**
  pre-release on the [Releases page](https://github.com/Handtop/handtop/releases)

## Updates

From v0.5.0 on, **Apps → Update** keeps the handheld up to date: Handtop's releases and Debian's
updates, downloaded and checked against each source's signed package lists (Handtop's archive key for
Handtop's packages, Debian's for Debian's), installed while the handheld restarts.
Details: [docs/apps/update.md](docs/apps/update.md).

- **Already on v0.4.0 or v0.4.1?** One command moves the card onto updates and keeps your settings and
  files: [docs/migrate.md](docs/migrate.md); Apps → Update then brings the newest release. Older cards
  need a reflash.
- **If an update leaves something broken:** write `handtop=previous` in `recovery.txt` on the boot
  partition (from any PC) and restart. It reinstalls the release kept for going back (the one
  before the last update that changed Handtop's packages).
- Handtop's archive key: `EF04B02F6569FB6FC8EAF9C5F5962C429E9C69FF`
  ([docs/apt-repository.md](docs/apt-repository.md)).
- The boot partition (kernel, U-Boot, device tree) is never updated; a release that changes it says
  it needs a new image.

## External display

Plug a monitor into the mini HDMI port at any time (hot-plug). The **Display** app opens on the handheld by itself (the monitor stays dark meanwhile, so the pointer is on the handheld): pick a layout, or leave it for 5 s to keep the last one. Open it again any time from **Apps → Display**.

- **Monitor only:** the desktop moves to the monitor; the handheld screen becomes a full-size on-screen keyboard
- **Extend:** the monitor and the handheld screen form one desktop, the handheld below the monitor (move the pointer off the monitor's bottom edge, in its middle)
- **Mirror:** both show the same picture

**Resolution and refresh rate** are chosen in the same app, from the monitor's own list, and remembered per monitor. **Test** tries a mode and switches back after 15 s unless you press Keep, so a mode the screen can't show never leaves you stuck. Tested up to **1920×1080 at 240 Hz** (a real 570 MHz signal). The pointer moves faster on the monitor, in proportion to its size (`display_speed_scale` in the input config).

For a bigger UI on a 4K screen (in a terminal): `wlr-randr --output HDMI-A-1 --scale 2`.

There is no HDMI audio.

## External Controller (Bluetooth, USB cable or Switch)

Use the handheld as a game controller for your PC or phone: **Apps → External Controller**. **Bluetooth**: pair **"Handtop (Xbox)"** from the other device (first time only; it reconnects by itself afterwards). The taskbar's input-mode icon turns blue with rainbow stripes while it is on; press Select + Start + L1 + R1 to stop. Unlike gamepad mode, apps on the handheld don't see the controls. The handheld's screen shows the connection, a live view of the controls and the battery while it is on. It shows up as an Xbox Wireless Controller (Xbox-only games work, game vibration on the handheld; after updating from v0.2.0, remove and re-pair it on the PC once); while it is on, classic-Bluetooth accessories connected to the handheld pause. Details: [docs/apps/external-controller.md](docs/apps/external-controller.md).

**USB cable**: connect the handheld's right USB-C port (OTG2/DC) to a PC and pick USB cable: Xbox. It shows up as a wired Xbox 360 controller (works with Xbox-only games, game vibration on the handheld), and the handheld charges meanwhile. One connection (Bluetooth or cable) at a time.

**USB cable: Switch**: the handheld becomes a wired Nintendo Switch controller (it poses as HORI's licensed wired pad, so no setup on the Switch). Connect the right USB-C port to a USB-A port of the Switch dock with an A-to-C cable, or, without the dock, through a USB-C OTG adapter. The printed A/B/X/Y match the Switch's. **F = Home** (hold for quick settings), **F + Select = Capture**. No vibration (the pad type has none). Tested on a PC with Ryujinx (rebind A/B/X/Y once there), not on a real Switch yet: reports welcome.

**Bluetooth: Switch** (experimental): the handheld pairs with a Switch as a Pro Controller (Controllers → Change Grip/Order the first time), with vibration and the same F = Home / F + Select = Capture. Bluetooth devices connected to the handheld disconnect while it is on (the app asks first). Tested with a PC (Ryujinx), not on a real Switch yet.

**Xbox: better compatibility** (switch in the Bluetooth card): if your PC's Bluetooth won't pair with the handheld but works with other controllers, this makes it an Xbox One S controller over classic Bluetooth instead (pair it again).

**Battery saver** (switch in the app, off by default): the handheld's screen turns off 30 s after connecting; Vol+/- or Power shows it for 10 s.

## Good to know

- The device has 1 GB RAM; for heavy websites and video, Moonlight to a PC works best.
- Hardware video decoding (H.264/HEVC) is used by Moonlight; other players decode on the CPU.
- For streaming, 5 GHz Wi-Fi gives the smoothest result.
- Bluetooth devices pair from the tray (Blueman). USB keyboards, mice and hubs go in the **left** USB-C port (the host port); the right one is for charging and the External Controller cable modes. A hub drawing a lot of power, or one waiting for a USB-C power-delivery handshake, may not start.
- If a stick drifts, Apps → **Re-center sticks** recalibrates it.
- Sleep uses about 5–6 % battery per hour.

## Build it yourself

See [docs/building.md](docs/building.md). In short, on a Debian/Ubuntu host:

```sh
sudo bash build/build-rootfs.sh
sudo bash build/10-image.sh        # → work/out/handtop-<date>-<version>.img.xz
```

## Repository layout

- `build/` — numbered build scripts, package lists, kernel patch and device-tree overlay
- `overlay/` — files copied into the root filesystem
- `src/inputd/` — input daemon and on-screen keyboard (Python), with unit tests
- `src/theme/` — the theme system and Theme app (Python), the built-in themes and tests
- `boot-files/` — files placed on the FAT boot partition
- `tools/` — test helpers (QEMU boot test, headless desktop screenshots, Wi-Fi import test) and the generators of the built-in themes
- `docs/` — how everything works and why

## Disclaimer

- **Unofficial.** Handtop is an independent hobby project. It is not affiliated with, endorsed by or supported by Anbernic, ROCKNIX, Debian, Nintendo, Microsoft, HORI or any other company or project named here.
- **Trademarks.** Anbernic and RG35XX, Nintendo Switch and Pro Controller, Xbox, Xbox 360 and Windows, HORI and the other product names are trademarks of their owners. They are used only to say what Handtop works with.
- **Controller modes.** External Controller presents the USB or Bluetooth identity of compatible controllers so that a PC or Switch can use the handheld, for interoperability only. The Switch modes are experimental and not tested on a real Switch; a console, driver or firmware update may stop any of these modes working at any time. Check the terms of any online service or game you use them with.
- **No warranty, at your own risk.** Handtop is provided "as is", without warranty of any kind (see the [license](LICENSE)). Flashing replaces everything on the microSD card; keep your stock firmware card and back up anything you need. Handtop replaces the system on the card only, never the handheld's own firmware, and nothing here changes charging limits or other power-chip settings. Still, a software fault can lock up the handheld (see [docs/hardware-safety.md](docs/hardware-safety.md)); in rare cases recovery means opening the back to disconnect the battery ([docs/flashing.md](docs/flashing.md#if-something-is-wrong)), which may affect your warranty. The authors are not liable for damage to devices, data loss or any other harm from using it.

## Credits and license

Built on the work of the ROCKNIX, Debian, labwc, Waybar, nwg-drawer, wlogout, Moonlight and
Tailscale projects, and the upstream Linux H616 video-engine patches. Inspired by
[MrJackSpade/RG35XXP-XFCE](https://github.com/MrJackSpade/RG35XXP-XFCE).
See [THIRD-PARTY.md](THIRD-PARTY.md).

This project's own scripts, configuration and code are under the [MIT License](LICENSE).
Third-party components keep their own licenses.
