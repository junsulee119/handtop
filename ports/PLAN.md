# Handtop on more handhelds: plan

**Status (2026-12-03):** direction agreed with Jason (maintainer); P0, P1 and **P2** done; **P3 done** (2026-12-03, [P3-spec.md](P3-spec.md)): the code reads the profiles and the real screen size; the RG35XX H image differs from v0.5.1 only as its allow list explains, the root tests and a device test on the RG35XX H passed, and the virtual test covers all four models in all nine themes. Platforms (SoC) are their own layer. Next: **P4**, the reporter app. Work for this plan happens on the `device-support` branch.

This file is the working plan for running Handtop on handhelds other than the Anbernic RG35XX H. Profiles, evidence and test status for each model live next to it in `ports/`, so anyone can see from the repository where things stand.

## Agreed direction

1. **One branch, shared code, one profile per model.** No per-device branches or forks. Shared code stays in `build/`, `src/` and `overlay/`; what differs between models is data in a profile.
2. **One image per model**, and per variant where the bootloader needs it and the user can tell which one they have (DDR3 / DDR4 RAM, as today). Each image carries its model's device trees and profile, so U-Boot loads the right device tree without anyone choosing at boot.
3. **Variants a user can't tell apart** (the RG35XX H's regular and rev6 screen panels) are detected at boot by a check written for that model and switched on by its profile. Accurate profiles, built from official and community sources and then from community reports, are the core of this work.
4. **Hardware layer: ROCKNIX**, the same release as the RG35XX H image (currently 20261001). Targets are the models that release supports: first its H700 models, later other platforms (SoCs) ROCKNIX supports, such as RK3566.
5. **Targets** (Jason, 2026-11-18): first the RG40XX V, RG CubeXX and RG35XX SP; then every other H700 model ROCKNIX supports, most of them profile-only after those three ([evidence/README.md](evidence/README.md#targets-decided-2026-11-18-jason)).
6. **"Test required" images.** New models are released once their image builds and passes the build checks, before anyone has run it on that hardware. Community testing moves each model on (see "Status and test reports").
7. **Every component follows the real screen size**: no 640×480 area centred on a bigger screen. Checked first on a virtual test platform made from the model's profile, then on hardware.
8. **On-device reporter app** (problem reports and feature suggestions to GitHub Issues, through a small relay on Cloudflare Workers whose source is in this repository; changed from ChatGPT Sites by Jason, 2026-12-03) ships before the first "Test required" release.
9. **Updates without reflashing come before P2** (Jason, 2026-11-18), so the first "Test required" testers get fixes as updates instead of reflashing. See "Order with the update system".
10. **A card moved to a different model is not supported** (it carries the wrong device tree). Later: a Handtop transfer app that moves a user's data from one device to another.
11. **Everything about this work is in `ports/`, in English.** An earlier Korean draft of this plan is kept locally and ignored by git.
12. **The platform (SoC) is its own layer** (Jason, 2026-12-01), between the shared code and the model: kernel and modules, boot layout, bootloader, video decoding, hardware set-up and recovery options belong to the platform, and each model names its platform. P2 defines the layer and the H700 platform only; a second platform still needs a device in hand.

## Branches

Decided 2026-12-01 (Jason): branches are named for the work, never owned by a device.

| Branch | For | Lifetime |
|---|---|---|
| `main` | Released and release-ready code; v0.5.x fixes land here directly | permanent |
| `device-support` | Where the work of this plan is combined and tested | until P5, then merged for good |
| `p2/t<N>-<topic>` (and `p3/…` later) | One task each, branched from `device-support`, merged back by a pull request after CI and review (squash) | days |
| `port/<model>`, `platform/<soc>` | Bringing up a model or a new platform, only if the work doesn't fit one task | until it builds and passes the checks |

- **No branch per device.** A model is a profile and its device trees on the shared branch; a long-lived branch per model would need every shared fix merged a dozen times and would split the one release and archive the update system relies on.
- **`device-support` takes `main` by merging**, not rebasing, from now on (it was rebased once, on 2026-12-01, before any branch started from it).
- **It merges into `main` at the end of each phase** that keeps the RG35XX H regression check passing (P2 first, aiming at v0.6.0), not once at P5, so each merge stays small.

## Layers

| Layer | Examples | Decided when |
|---|---|---|
| Global | Desktop, input logic, themes, apps, External Controller modes | Shared code, the same in every image |
| Platform (SoC) | Kernel and its modules package, boot layout and bootloader, video decoding (H700: Cedrus + Handtop's VA driver, `cma=`), gamepad driver and its recovery (`joypad=previous`), hardware set-up quirks, which `recovery.txt` options exist | Build time: one root filesystem per platform; its packages (`handtop-platform-<soc>`, `handtop-modules-<soc>-<kernel>`) come from the update system, and only the card's own platform's ever install |
| Model | Screen size and rotation, which input devices to take and how their buttons map, LEDs, sticks (0 / 1 / 2), Wi-Fi present, lid, USB port roles, which variant checks exist | Build time: the image records which model it is; the model's profile comes from a package, so updates can fix it |
| Variant the user can tell (and the bootloader needs) | DDR3 / DDR4 | Build time: a separate image |
| Variant the user can't tell | RG35XX H regular / rev6 panel | Every boot: a check for that model, enabled by its profile |

Rules:
- Code never hardcodes a platform or model value. It reads the profile, or asks the system for what can change while running (the actual screen size, an HDMI display).
- A check that reads hardware (a GPIO like the RG35XX H's PE6) runs only on models whose profile names it. Unknown or missing profile: change nothing and log it.
- A model never repeats a platform value. What every model of a platform shares (the gamepad driver's device name, the power chip, the video engine) is in the platform profile; a model only names its platform.
- Existing names (`rg35xxh-*` commands, `/etc/rg35xxh/`, boot-partition files such as `panel.txt`) stay. Renaming is not a goal of this work; if it is ever done, it gets its own migration.

### Where model values come from

- **The model ID** (for example `rgcubexx`, plus the RAM type) is written into the image at build time; nothing else model-specific is baked in outside the boot partition. The platform follows from the model's profile, and `/etc/handtop/boot-abi` already names it (`platform=h700`) for the update system.
- **Platform profiles** (one per SoC) ship in the same package as the model profiles.
- **The profiles** of all models ship in a package from the update system, and the device uses the one matching its model ID. A profile fixed from a community report then reaches devices as an update. The exact format and paths are decided in P2.
- **The boot partition** (device trees, U-Boot) is per image and changes only by reflashing; a profile fix that needs a device-tree change needs a new image.
- **Programs** (input daemon, on-screen keyboard, apps, status screens) read the profile when they start, and take the screen size from the real output, which also covers HDMI.
- **Static configs** that can't read a file (labwc `rc.xml`, kanshi, Waybar's config) are rendered from the profile **at session start**, the way the theme system already renders configs. Not at image build: a package update would overwrite a file rendered there.

## Build

- One shared Debian root filesystem per platform and release (today only H700); for each image of that platform only the bootloader (RAM type), the device trees and the model ID differ. A second platform builds its own root filesystem, because its kernel modules and platform packages differ.
- Measured on 2026-11-18 (v0.4.1 build): about 38 minutes for the first image, about 1.5 minutes for each further image that reuses the root filesystem. Three models with two RAM types each would take roughly 45–50 minutes.
- The per-image step must not change the shared root filesystem (it writes into that image's partition files), so images can't leak into each other.
- Each profile lists its valid combinations (RAM types, panels, device trees) explicitly. Nothing is generated as a cross product.
- **RG35XX H regression check:** the H image built from the branch must match the previous release's file for file, except for the model ID and files deliberately changed. Checked with a file list and checksum diff.
- Proposed image names: `handtop-<date>-<version>-<model>.img.xz`, with `-DDR3` where needed. The RG35XX H's existing names may stay as they are; decided in P2.

## Screen sizes

Sizes to support: 640×480 (RG35XX H and others), 720×720 (CubeXX), 720×480 (RG34XX family), and rotated panels where a model needs them.

Known places that assume 640×480 or the `DSI-1` output (2026-11-18):
- configs: `overlay/etc/xdg/labwc/rc.xml`, `overlay/etc/xdg/kanshi/config`, `overlay/etc/xdg/waybar/config.jsonc`, `overlay/etc/mpv/mpv.conf`, `overlay/etc/mpv/scripts/handtop-osc.lua`;
- programs: `rg35xxh-display`, `rg35xxh-controller-screen`, `rg35xxh-drawer`, the input daemon (`daemon.py`), the Controls, Media and Theme apps;
- generators and tests: `tools/icons/gen_logo.py`, `tools/headless-test.sh`, `tools/osk-test.sh`, `tools/qemu-test.sh`, `tools/waybar-test.sh`.

Fixed pixel sizes that don't name 640×480 (the on-screen keyboard, the volume and brightness bar, the boot screen, wallpapers) need the same review. AGENTS.md's "Screen size is 640×480" rule changes in P0.

Every screen size is checked in all nine built-in themes; High contrast (larger text, thicker lines) is the hardest fit.

### Virtual test platform

Built from a profile, no hardware needed: the existing headless tools take a profile and run labwc at its screen size, open every app and status screen, and save screenshots per theme. QEMU boots the root filesystem at that size. What only hardware can show (panel, input devices, radios, power, motor) stays in the hardware test list.

## Order with the update system

Decided 2026-11-18 (Jason): **P1 → "Updates without reflashing" → P2 onward.** Done: the update system shipped in v0.5.0 (2026-11-27) and v0.5.1 (2026-12-01), and `device-support` was rebased onto `main` on 2026-12-01.

- P1 is research only and touches no code, so it runs first.
- The update system (signed apt repository of `handtop-*` packages on GitHub Pages, an Update app, a bootstrap for older installs; planned in the project roadmap, issue #4) is built on `main`. `device-support` is then rebased onto it, so the two never restructure `build/` and `overlay/` on parallel branches.
- Why first: "Test required" models will get many quick fixes from reports, and testers who must reflash for each one lose their data and drop out. The bootstrap also only has to cover RG35XX H installs (v0.2 – v0.4.1) instead of every model's early images.
- What the update system must allow for, so P2 fits on it without rework:
  - a model ID written into the image, and profiles shipped as package data (above);
  - configs rendered at session start, never files a package would overwrite;
  - kernel modules packaged per platform and kernel version (all H700 models share ROCKNIX's one H700 kernel; RK3566 would add its own package, not a second repository). Shipped as `handtop-modules-h700-7.2.0` and `handtop-platform-h700`; P2 makes the `handtop` metapackage depend on a virtual `handtop-platform` that each platform package provides, so no card can install another platform's packages ([P2-spec.md](P2-spec.md));
  - the Update app saying when a fix needs a new image (boot partition) instead of an update.
- Costs accepted: device support starts later by the update work (estimated 4–5 sessions plus 5–6 hours of Jason's time); every release also publishes packages; the signing key needs care; releases add an upgrade test from the previous version.

## Phases

| # | Phase | Done when | Hardware |
|---|---|---|---|
| P0 | Rules and baseline (written 2026-11-18: AGENTS.md, `testing/rg35xx-h-baseline.md`) | AGENTS.md says how "Test required" images relate to the tested-before-merge rule (it still applies in full to the RG35XX H and to shared code); the screen-size rule is updated; a list of what an RG35XX H must keep doing, used as the regression test | None |
| P1 | Choose targets (done 2026-11-18: [evidence/README.md](evidence/README.md)) | One evidence page per candidate in `ports/evidence/`: screen, controls, radios, RAM and panel variants, how its device tree differs from the H's, sources, open questions; plus community-use findings. Jason picks 2–3 | None |
| P2 | Profiles and build (after the update system; [P2-spec.md](P2-spec.md)) | Profile format and validation, the H700 platform profile, the profiles package and the virtual `handtop-platform`, the RG35XX H profile, profiles for the chosen models, the build loop for one image per model and variant (one root filesystem per platform), the regression check passes for the H | None |
| P3 | Code reads the profile ([P3-spec.md](P3-spec.md)) | Input devices and mapping, outputs, LEDs and variant checks come from the profile (PE6 only on the H); every component follows the real screen size; the virtual test platform passes for every target in all nine themes; full on-device regression test on an RG35XX H (DDR4 and DDR3 where it matters) | RG35XX H |
| P4 | Reporter app | Report / suggest choice, auto-filled diagnostics, hiding log lines before sending, preview, offline queue with the same report ID on retry, labels and duplicate handling in the relay ([P4-spec.md](P4-spec.md)) | RG35XX H |
| P5 | First "Test required" release | Images for the chosen models as a pre-release, `ports/README.md` status table, a short test checklist for testers | Community |
| P6 | Feedback and more models | Status updated from reports, profiles fixed from new data, more H700 models; then decide whether to start on RK3566 | Community |

## Candidates (H700, ROCKNIX 20261001)

Full evidence per model, with sources and what is not confirmed: [evidence/](evidence/README.md). The table below is the short version.

| Model | Notes |
|---|---|
| RG35XX H | Current device; the regression baseline |
| RG CubeXX | 720×720 screen; device tree inherits from the RG35XX Plus's (four stick axes, right axis inverted in the device tree, motor, UART, RGB LED); a CubeXX owner offered to test on Reddit |
| RG40XX H | Joypad, UART and LED setup close to CubeXX |
| RG35XX Pro | Device tree = the RG35XX H's minus the second USB port |
| RG40XX V | Device tree declares four stick axes; physical stick count to confirm |
| RG34XX SP | 720×480, lid |
| RG35XX Plus | No sticks |
| RG35XX SP | No sticks, lid |
| RG34XX | 720×480, no sticks |
| RG28XX | 480×640 panel rotated 270°, no sticks; Wi-Fi present in the device tree (to confirm) |
| RG35XX 2024 | No built-in Wi-Fi, different controls |
| RG SP | Announced July 2026: clamshell, 720×480, no sticks |

Without sticks, the right-stick scroll and L3 / R3 copy and paste need other controls; every UI must still work with the D-pad and A. Without built-in Wi-Fi, the desktop works but Bluetooth controller and streaming features are marked as not available.

Later platform: RK3566 (16 models in the same ROCKNIX release, GPT and Rockchip boot firmware, so the H700 boot layout and video engine setup don't carry over; RGB30 would reuse the square UI). It would come in as a second platform profile with its own build values, root filesystem and platform packages; the models' profiles and the shared code stay as they are. Not considered: rebasing on KNULLI (its H700 support uses Allwinner's 4.9 kernel).

Sources: [ROCKNIX 20261001 release](https://github.com/ROCKNIX/distribution/releases/tag/20261001), [CubeXX device tree](https://raw.githubusercontent.com/ROCKNIX/distribution/20261001/projects/ROCKNIX/devices/H700/linux/dts/allwinner/sun50i-h700-anbernic-rgcubexx.dts), [RG40XX H device tree](https://raw.githubusercontent.com/ROCKNIX/distribution/20261001/projects/ROCKNIX/devices/H700/linux/dts/allwinner/sun50i-h700-anbernic-rg40xx-h.dts), [ROCKNIX H700 installation](https://rocknix.org/configure/h700-installation/).

### Using public sources

1. Record each model's official name, ROCKNIX release, device tree and what it inherits from, RAM and panel variants.
2. Downloaded images and extracted files go under `work/` (not tracked); record URL, version, date and SHA-256.
3. In `ports/evidence/<model>.md`, keep what a source says apart from what we conclude from it; anything unclear stays marked "not confirmed".
4. Don't mix device trees or modules built for another kernel into the image; use the ROCKNIX release's own files.
5. Check licences before shipping anything new from outside, and add it to the existing third-party notices.

## Status and test reports

| Status | Means |
|---|---|
| Test required | Built from documented sources, build checks passed; no report from real hardware yet |
| Basic confirmed | A tester confirmed boot, screen and basic input on a named image and variant |
| Features confirmed | Results recorded for the listed features on that image; untested and not-applicable features shown as such |
| Problem known | A reproduced problem on that version, variant and feature; shown next to what is already confirmed |

- Results are recorded per **image version and checksum × model × variant × feature**, with the reporter or report link and date. Results from older versions are kept but never copied onto a new version.
- Features: boot (first and later), panel and brightness, app layout; every button, stick direction and centre, pointer, scroll, on-screen keyboard, copy and paste; Wi-Fi, Bluetooth, audio and headphones; HDMI plug and unplug; video decoding per codec; log-out, restart, shut down, sleep and wake, screen off; External Controller modes (Bluetooth Xbox LE and classic, USB Xbox, USB Switch, Bluetooth Switch); vibration; battery saver.
- A short "it works" counts as a basic report and confirms nothing more.
- Build failures are listed with their cause, and that image is not released; other models' images are not held back.
- A serious problem in a released image: mark it, then pull or replace the download.
- What it takes to move a model from "Test required" to supported is set before the first release (P5).

## Reporter app

- Opens on two choices: **Report a problem** / **Suggest a feature**. Everything works with the D-pad and A, no keyboard needed.
- Problem: title and device info filled in from diagnostics (model, variant, image build, error codes); the user can add or change text but doesn't have to. A separate "recent events" view (wake from sleep, output changes, app starts) where any line or all of them can be replaced with `[REDACTED]` before sending, and restored. Typed text, clipboard, file names, network names and IP addresses are never collected.
- Suggestion: one line for the idea, optional details; model and build added.
- The final screen shows exactly what will be posted, with: "Thank you for taking the time to help Handtop. When you submit, everything below is posted as a public GitHub issue that anyone can read." and a **Submit as public issue** button.
- Online: shows the issue number and link. Offline: saved on the device and sent with the same report ID when online. Problems before the desktop starts: instructions on the boot partition.
- Relay side (Cloudflare Worker, `relay/`): size and rate limits, `bug` / `enhancement` labels, device and area labels from the report, `needs-triage` when unsure, the same report ID always gives the same issue, the GitHub credential kept as a Worker secret with the repository fixed in its config.

## Safety

The hardware-safety rules and the reliability checklist apply unchanged to every model. "Test required" only means nobody has run the image on that hardware yet; it is no exception to those rules. On models nobody has tested: no endless vibration, no writes to the power chip, no device hand-over that doesn't wait for the old owner, no hardware check the profile doesn't name.

## Open questions

- Profile format, validation, and how it relates to the user's own settings on the boot partition (P2: proposed in [P2-spec.md](P2-spec.md), open points listed there).
- Controls for models without sticks; layout rules for square, wide and rotated screens; HDMI next to a non-640×480 panel (P3).
- Image names, release grouping and version names (P2 / P5).
- What "Basic confirmed", "Features confirmed" and supported each require (before P5).
- When to pull or replace a released image (before P5).
- How community reports are reviewed and the status table updated (before P5).
- Transfer app for moving to a new device (after P6).
