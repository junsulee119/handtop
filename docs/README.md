# Docs

How Handtop works on the RG35XX H. One document per app or background service; general topics below.

## Getting started

| File | Contents |
|---|---|
| [flashing.md](flashing.md) | Flashing the SD card and first boot |
| [questions.md](questions.md) | Questions and answers: what testers and users ran into (apps, updates, installing software, hardware) |
| [testing.md](testing.md) | Become a tester: a "Test required" image on your handheld, step by step: flash, check, report with the Reporter, send a test report, get fixes |
| [themes.md](themes.md) | Themes for users: change, copy, share, design one by hand or with an AI agent |
| [theme-format.md](theme-format.md) | Everything a theme can set (the `GUIDE.md` inside every exported theme) |
| [building.md](building.md) | Building the image, testing and debugging |
| [hardware-safety.md](hardware-safety.md) | **Rules for changes** to code that holds hardware, changes power states or starts / stops those processes; checklist |
| [ci.md](ci.md) | CI: the checks every push and pull request runs (`tools/ci-checks.sh`), and how to run them locally |
| [virtual-test.md](virtual-test.md) | Headless desktop and app screenshots by model and theme |
| [upstreams.md](upstreams.md) | Pinned pieces outside apt (`build/upstreams.conf`), the weekly drift check and its issue, how to update or waive |
| [release-checklist.md](release-checklist.md) | Before tagging a release: CI, upstream drift, images, device tests |
| [apt-repository.md](apt-repository.md) | Handtop's signed apt repository (for updates without reflashing): suites, signing key, scripts in `tools/apt/`, publishing, the monthly re-sign |
| [audits/](audits/README.md) | Codebase audits and how their findings are tracked |
| [reliability-checklist.md](reliability-checklist.md) | **Scenarios to think through before every PR**: power cuts, interruptions, restart loops, first boot, Windows-edited files, other units, recovery |

## Apps (Apps menu / power button)

| File | Contents |
|---|---|
| [apps/controls.md](apps/controls.md) | Controls: buttons, pointer, scrolling, sticks, vibration, timing, combinations, macros (with recording), profiles; the trial countdown and the boot-partition rescue |
| [apps/external-controller.md](apps/external-controller.md) | External Controller: the handheld as a Bluetooth (Xbox), USB (Xbox 360) or Nintendo Switch game controller, status screen |
| [apps/display.md](apps/display.md) | External display (mini HDMI) and the Display app: layouts, resolution, refresh rate |
| [apps/datetime.md](apps/datetime.md) | Date & time: timezone, clock sync and setup from Windows |
| [apps/doom.md](apps/doom.md) | Doom hub, Freedoom, controller setup and adding your own game data |
| [apps/videos.md](apps/videos.md) | Videos app and the video player (mpv): themed controls, buttons, resume, thumbnails |
| [apps/update.md](apps/update.md) | Update app: check, download and install updates at restart; taskbar badge |
| [apps/music.md](apps/music.md) | Music app: folders, Now playing, no auto-sleep while playing, screen off with the music on |
| [apps/files.md](apps/files.md) | File Manager (Thunar): click-to-mount for the TF2 card and USB sticks, drive toasts |
| [apps/theme.md](apps/theme.md) | Theme app and theme system: how themes are checked, rendered and applied |
| [apps/power-menu.md](apps/power-menu.md) | Power button, power menu, sleep and auto-sleep, shutdown |
| [apps/recenter-sticks.md](apps/recenter-sticks.md) | Re-center sticks: stick drift and the fix |
| [apps/seasonal.md](apps/seasonal.md) | Christmas snow: an easter egg from Dec 20 to 27 (snow, a pile on the taskbar, a sleigh), its off switch, themes with snow |
| [apps/reporter.md](apps/reporter.md) | Reporter: problem reports and feature suggestions as public GitHub issues, with a preview and redaction |
| [apps/enable-ssh.md](apps/enable-ssh.md) | Enable SSH |
| [apps/tailscale-login.md](apps/tailscale-login.md) | Tailscale VPN and login |

## Background services

| File | Contents |
|---|---|
| [services/input-daemon.md](services/input-daemon.md) | Input daemon: button mapping, desktop / gamepad modes, mode-change feedback |
| [services/on-screen-keyboard.md](services/on-screen-keyboard.md) | On-screen keyboard (part of the input daemon) |
| [services/osd.md](services/osd.md) | Volume / brightness bar |
| [services/boot-screen.md](services/boot-screen.md) | Boot screen: logo with typing animation and the live boot log |
| [services/panel.md](services/panel.md) | Screen panel check: picks the device tree for the model's panel variant at boot |
| [services/boot-services.md](services/boot-services.md) | Boot and system services (hardware setup, first boot, Wi-Fi import, boot logs, ...) |
| [services/device-notify.md](services/device-notify.md) | Notifications for USB devices, the charger, Bluetooth and a monitor being unplugged |
| [services/update.md](services/update.md) | Updates: the worker, the maintenance boot and recovery.txt |
| [services/report-queue.md](services/report-queue.md) | Reporter queue: saved reports, retries, the user timer and posting by hand |
| [../relay/README.md](../relay/README.md) | **Report relay, for maintainers**: the Cloudflare Worker that posts reports as issues, its setup and limits |
| [services/update-internals.md](services/update-internals.md) | **Updates, for maintainers**: state files, invariants, power cuts, going back, migration, archive, tests, decisions, recurring bug patterns |
| [migrate.md](migrate.md) | Moving a v0.4.0 / v0.4.1 card onto updates (one command, no reflash) |

## System

| File | Contents |
|---|---|
| [architecture.md](architecture.md) | Overall approach: ROCKNIX hardware layer + Debian userspace |
| [desktop.md](desktop.md) | Desktop environment (labwc, Waybar, drawer), app list, browser choice, memory |
| [hardware.md](hardware.md) | Device facts verified from the ROCKNIX device tree; Wi-Fi power save |
| [boot-method.md](boot-method.md) | How the Debian root filesystem is booted with ROCKNIX's kernel; charging while off |
| [kernel.md](kernel.md) | Everything Handtop changes at kernel level compared with ROCKNIX: boot command line, device tree, added / new / replaced modules (incl. the rumble freeze fix) |
| [rocknix-quirks.md](rocknix-quirks.md) | ROCKNIX H700 device scripts and what is ported |
| [video-decode.md](video-decode.md) | Hardware video decoding (Cedrus) for Moonlight, mpv, VLC and Chromium |
