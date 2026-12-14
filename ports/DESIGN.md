# Handtop on more handhelds: how it works

How Handtop supports handhelds other than the Anbernic RG35XX H: the layers, where each model's values come from, how images are built and tested, and which models are candidates. Which models have images and what testers confirmed: [README.md](README.md). How to write a profile: [profiles/README.md](profiles/README.md). The sources behind each value: [evidence/](evidence/README.md).

## Approach

1. **One branch, shared code, one profile per model.** No per-device branches or forks. Shared code stays in `build/`, `src/` and `overlay/`; what differs between models is data in a profile.
2. **One image per model**, and per variant where the bootloader needs it and the user can tell which one they have (DDR3 / DDR4 RAM). Each image carries its model's device trees and profile, so U-Boot loads the right device tree without anyone choosing at boot.
3. **Variants a user can't tell apart** (for example the RG35XX H's regular and rev6 screen panels) are detected at boot by a check written for that model and switched on by its profile ([docs/services/panel.md](../docs/services/panel.md)).
4. **Hardware layer: ROCKNIX**, the same release for every model of a platform. Targets are the models that release supports: first its H700 models, later possibly other platforms (SoCs) ROCKNIX supports, such as RK3566.
5. **"Test required" images.** A new model is released once its image builds and passes the build checks and the virtual test, before anyone has run it on that hardware. Community test reports move it on ([README.md](README.md)).
6. **Every component follows the real screen size**: no 640×480 area centred on a bigger screen.
7. **Fixes arrive as updates.** Profiles ship as package data, so a profile fixed from a test report reaches cards through Apps → Update; only a device-tree or bootloader change needs a new image.
8. **A card moved to a different model is not supported** (it carries the wrong device tree).
9. **The platform (SoC) is its own layer** between the shared code and the model: kernel and modules, boot layout, bootloader, video decoding, hardware set-up and recovery options belong to the platform, and each model names its platform. Today H700 is the only platform.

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
- **The profiles** of all models ship in a package from the update system, and the device uses the one matching its model ID. A profile fixed from a community report then reaches devices as an update. The format: [profiles/README.md](profiles/README.md).
- **The boot partition** (device trees, U-Boot) is per image and changes only by reflashing; a profile fix that needs a device-tree change needs a new image.
- **Programs** (input daemon, on-screen keyboard, apps, status screens) read the profile when they start, and take the screen size from the real output, which also covers HDMI.
- **Static configs** that can't read a file (labwc `rc.xml`, kanshi, Waybar's config) are rendered from the profile **at session start**, the way the theme system already renders configs. Not at image build: a package update would overwrite a file rendered there.

## Build

- One shared Debian root filesystem per platform and release (today only H700); for each image of that platform only the bootloader (RAM type), the device trees and the model ID differ. A second platform builds its own root filesystem, because its kernel modules and platform packages differ.
- The per-image step must not change the shared root filesystem (it writes into that image's partition files), so images can't leak into each other.
- Each profile lists its valid combinations (RAM types, panels, device trees) explicitly. Nothing is generated as a cross product.
- **RG35XX H regression check:** the H image built from the branch must match the previous release's file for file, except for the model ID and files deliberately changed. Checked with a file list and checksum diff.
- Image names: `handtop-<date>-<version>-<model>.img.xz`, with `-DDR3` where needed ([docs/building.md](../docs/building.md)).

## Screen sizes

Sizes supported: 640×480 (RG35XX H and others), 720×720 (CubeXX), 720×480 (RG34XX family), and rotated panels where a model needs them. Every component takes its size from the real output or the model's profile, never from a constant (`AGENTS.md`), and every size is checked in every built-in theme; High contrast (larger text, thicker lines) is the hardest fit.

### Virtual test platform

Built from a profile, no hardware needed: `tools/virtual-test.sh` runs labwc at the model's screen size, opens every app and status screen, and saves screenshots per theme ([docs/virtual-test.md](../docs/virtual-test.md)). What only hardware can show (panel, input devices, radios, power, motor) stays in the hardware test list ([testing/checklist.md](testing/checklist.md)).

## Candidates (H700, ROCKNIX 20261001)

Full evidence per model, with sources and what is not confirmed: [evidence/](evidence/README.md). The table below is the short version.

| Model | Notes |
|---|---|
| RG35XX H | The first device; the regression baseline |
| RG CubeXX | 720×720 screen; device tree inherits from the RG35XX Plus's (four stick axes, right axis inverted in the device tree, motor, UART, RGB LED) |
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

The statuses, what moves a model from one to the next, and how reports are handled: [README.md](README.md). The tester's side: [docs/testing.md](../docs/testing.md) and [testing/checklist.md](testing/checklist.md). Reports from the handheld go through the Reporter ([docs/apps/reporter.md](../docs/apps/reporter.md)).

## Safety

The hardware-safety rules and the reliability checklist apply unchanged to every model. "Test required" only means nobody has run the image on that hardware yet; it is no exception to those rules. On models nobody has tested: no endless vibration, no writes to the power chip, no device hand-over that doesn't wait for the old owner, no hardware check the profile doesn't name.
