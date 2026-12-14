# AGENTS.md

Guide for coding agents and contributors working on Handtop. Read it before you change anything. It also applies to pull requests written by hand.

Handtop is a Debian 13 (arm64) desktop for Anbernic H700 handhelds, first the RG35XX H: ROCKNIX's kernel, U-Boot, device trees and firmware, a Debian userspace, labwc + Waybar + nwg-drawer + wlogout at the model's screen size, and a custom input daemon that turns the gamepad into a mouse and keyboard. Start with [README.md](README.md) and [docs/README.md](docs/README.md). Other models are built from profiles: how that works, the profiles, the evidence and each model's test status are in [ports/](ports/README.md) ([ports/DESIGN.md](ports/DESIGN.md)).

## Read this first: hardware safety

Code here runs on a handheld with a fragile kernel driver stack. A careless change to anything that **holds hardware** (gamepad, vibration motor, power button, USB gadget, Bluetooth / Wi-Fi radio, framebuffer, backlight, CPU cores), **changes power states**, or **starts and stops the processes that do** can freeze the whole device. It has happened. After a forced power-off, the power chip can then stay latched until the battery is physically disconnected.

- Follow **[docs/hardware-safety.md](docs/hardware-safety.md)** and go through its checklist for every such change. Copy the checklist into the PR description with your answers.
- Read the per-component rules before editing a component, for example "Stopping, restarting, one instance" in [docs/services/input-daemon.md](docs/services/input-daemon.md).
- Never write to the power chip, regulators or charging limits (`axp*`, `regulator`, `input_current_limit`, `/dev/mem`, `i2cset`).
- Never run the input daemon, or anything that opens `/dev/input` or `/dev/uinput`, inside the build chroot or on the build host.

## Trade-offs: ask before you implement

When a fix or a design choice works against intended behaviour or makes the experience worse, **stop before implementing it**: describe the trade-off to the user or maintainer and let them decide. This covers, for example:

- a feature that is lost or limited;
- an extra step, a slower path or a new confirmation;
- a changed default;
- something on screen that gets hidden or covered;
- a cost in battery life, memory or speed.

A safety fix is no exception: it is still their call how much experience to give up for it. Lay out the options, including keeping the current behaviour, with what each costs, and recommend one. In a PR, list every trade-off under its own heading in the description, with what was chosen and why; never let one slip in silently. Who approved it isn't recorded in the PR. Record accepted trade-offs in the component's doc (for example: with both open, the on-screen keyboard covers the launcher's bottom rows).

## Before every PR: think through the failure scenarios

Go through **[docs/reliability-checklist.md](docs/reliability-checklist.md)** for every piece your change touches: power cut at each write, interrupted by a shutdown, run twice, restart loops, first boot, files edited on Windows or by hand, other units (DDR3, rev6 panel, a card moved to another handheld), failing readings and subprocesses, where a user sees the failure and how to recover from a PC. Write the scenarios that apply, with your answers, in the PR description. Then read your code once more only for failure paths: that pass has found real bugs while the tests were green.

## Repository layout

| Path | What |
|---|---|
| `build/` | Image build: numbered steps `00`–`10`, run by `build-rootfs.sh` then `10-image.sh`; settings in `config.sh`; pinned pieces outside apt in `upstreams.conf`; package lists in `packages/`; helpers in `lib/` (`safety.sh`) |
| `overlay/` | Files copied as-is into the root filesystem (`/etc`, `/usr/local/bin`, `/usr/local/sbin`, systemd units, udev rules, icons) |
| `src/inputd/` | Input daemon (Python): `core.py` (pure logic, unit-tested), `daemon.py` (devices, motor, modes), `ui.py` + `osk.py` (on-screen keyboard and other windows, in a separate process), `config.py`, `tests/` |
| `src/osd/`, `src/bootsplash/` | Small C programs (volume / brightness bar, boot screen), cross-compiled by the build |
| `tests/` | Unit tests for the External Controller services (`overlay/usr/local/sbin`), with D-Bus, evdev and GLib faked; run by CI |
| `tools/` | Test helpers (QEMU, headless screenshots); `tools/icons/`: generators for all pixel-art icons, cursors, logo and wallpapers |
| `docs/` | One document per app or background service, plus general topics |
| `ports/` | Support for more handhelds: how it works (`DESIGN.md`), model and platform profiles, evidence from public sources, test status and reports |
| `boot-files/`, `media/` | Boot partition files; logo and README images |
| `.github/workflows/` | CI on every push and pull request (`ci.yml`), weekly upstream drift check (`upstreams.yml`) |
| `CHANGELOG.md` | User-facing changes, newest first, under `## Unreleased` |

## Build and test

- Build (Debian/Ubuntu host, root, about 20 GB free for one image, more for every model: [docs/building.md](docs/building.md)): `sudo bash build/build-rootfs.sh && sudo bash build/10-image.sh`. `10-image.sh` makes each model's DDR4 and DDR3 images from one root filesystem (`MODELS` and `RAM_TYPES` pick). Details: [docs/building.md](docs/building.md). Windows cannot build the image.
- **CI** runs `tools/ci-checks.sh` on every push and pull request (shell syntax under dash / bash, shellcheck warnings and errors, py_compile, every component's tests). Run it locally before a PR; it must pass. What it needs, what it checks and what it skips when a tool is missing: [docs/ci.md](docs/ci.md).
- Input daemon unit tests (no hardware needed): `cd src/inputd && python3 -m pytest -q tests`. All must pass. Keep the `if __name__ == "__main__"` block at the end of `tests/test_core.py` and add new tests above it: the image build runs the file directly, and only tests defined before that block run there.
- Without the device: `tools/qemu-test.sh`, `tools/headless-test.sh`, `tools/waybar-test.sh`, `tools/osk-test.sh`.
- Shell scripts that run as `/bin/sh` run under **dash**: check them with `dash -n` and test them with `dash`, not bash (`kill -- -PGID` fails there, for example).
- Python: `python3 -m py_compile` on every file you touch.
- **Kernel modules use ROCKNIX's compiler.** `KTOOLCHAIN_VERSION` must be the same GCC release ROCKNIX built that kernel with. Don't bump `ROCKNIX_VERSION` without checking this; what to do while they differ is in [docs/kernel.md](docs/kernel.md).
- **On the device:** anything that touches hardware, power, the session or controller modes must be tested on a real RG35XX H before it is merged. Say in the PR what you tested, on which unit (DDR4 or DDR3) and how. Test the stop and start paths by hand first, run `sync` before a test that may freeze the device, and if it does freeze, keep the card and read its journal (`/var/log/journal`) before re-flashing.
- **Models nobody here owns ("Test required").** The rule above stays in full for the RG35XX H and for all shared code: a change that runs on an RG35XX H is tested on one, and the regression list in [ports/testing/rg35xx-h-baseline.md](ports/testing/rg35xx-h-baseline.md) is run when shared code changes for another model. Only what runs **on another model alone** (its profile, a check its profile switches on) may be merged without a test on that hardware, when: every claim in the profile cites a source in `ports/evidence/`, the build checks pass, the virtual test platform passes at its screen size, and the hardware-safety checklist is answered in the PR. Its images are released as "Test required" until community reports confirm them ([ports/README.md](ports/README.md)). This is not an exception to the hardware-safety rules.

## Conventions

**Files on the device**
- Install with explicit modes (`install -m644` / `-m755`). Copies that keep modes (`tar`, `cp -p`) from a Windows checkout can make configs unreadable.
- `.gitattributes` enforces LF line endings. New executable scripts need the executable bit in git (`git add --chmod=+x`).
- System-wide defaults go in `/etc/xdg/` or `/etc/rg35xxh/`; users override in `~/.config/`. Boot-partition files (FAT, editable from Windows) override `/etc` copies where documented.
- Runtime flags and sockets go in `$XDG_RUNTIME_DIR` (session) or `/run` (system); logs in `~/.local/state/session/`.

**Session and processes**
- The labwc autostart (`overlay/etc/xdg/labwc/autostart`) starts every session helper. Read its comments before adding one, and make sure a log-out can stop it (see the hardware safety rules).
- Signal Waybar (`SIGRTMIN+N`) only when it has been running for at least 3 s, as the existing senders do.
- Find processes by exact command line, PID file or lock, never by a loose `pkill -f` prefix.
- Python GUI code uses `GLib.MainLoop`, never `Gtk.main()`. Keep GTK out of processes that hold hardware.

**Look and feel**
- Every user-facing look comes from the **current theme**: components read the files `rg35xxh-theme` renders into `~/.local/state/rg35xxh/theme/` (configs, `theme.env`, `icons/`), never a theme file, and fall back to Handtop dark's copies when nothing is rendered. A new colour or image is a new key or slot in `src/theme/handtop_theme/schema.py` ([docs/apps/theme.md](docs/apps/theme.md)).
- **Every visual change supports all ten built-in themes** (`src/theme/themes/`: Handtop dark, Handtop light, Debian, Retro, Glass, Pocket, Signal, Christmas Eve, High contrast, Grayscale). Fill a new key or slot in each of them, drawn in that theme's own style (its generator in `tools/themes/` or `tools/icons/gen_grayscale.py`), not only recoloured; make sure the layout still fits with High contrast's larger text and thicker lines; and check the result in every theme, on the device or headless. The PR description says how each theme was checked.
- Icons are **pixel art generated by scripts** in `tools/icons/`, never hand-edited PNGs. Change the generator, re-run it, and commit both. Document new generators in `tools/icons/README.md`.
- **Theme images must be centred in their canvas** (bounding box of the drawn pixels in the image's middle, width parity matching the image's, icon sets that change sharing one baseline), and checked on the device's taskbar and app drawer, not only as PNGs. The full list, with the mistakes that led to it, is "Drawing tips" in the theme guide (`GUIDE.md`, generated by `src/theme/handtop_theme/guide.py`); `tools/themes/gen_retro.py` centres its drawings with `Art.centred()`.
- **Screen size comes from the model, not from a constant.** The RG35XX H is 640×480; other models are 720×720, 720×480 or rotated ([ports/DESIGN.md](ports/DESIGN.md)). New code must not assume 640×480 or the `DSI-1` output name: take the size from the real output or the model profile (`handtop_profile.display`, [ports/profiles/README.md](ports/profiles/README.md#runtime-helper)). Every UI must be usable with the D-pad and A alone.

**Pinned upstreams**
- Anything the build downloads or builds outside apt (a source tree, a toolchain, a driver) gets a section in `build/upstreams.conf` in the same PR, with a check that finds its upstream; the weekly drift check reports it when it falls behind ([docs/upstreams.md](docs/upstreams.md)).
- A security fix in such a piece gets a CHANGELOG line that says so. Handhelds get it through Apps → Update, unless it is in the boot layer (kernel, U-Boot, device trees, firmware), which needs a new image ([docs/upstreams.md](docs/upstreams.md)).

**Docs and changelog**
- Each app or service has its own doc under `docs/apps/` or `docs/services/`; add one for a new component and link it from `docs/README.md`.
- Update the docs in the same PR as the code. Record why a choice was made and what was tried and rejected, not only what the code does.
- User-visible changes get a line under `## Unreleased` in `CHANGELOG.md`.
- Never put credentials (Wi-Fi passwords, SSH keys, tokens) in the repo, the docs or logs.

**Commits and PRs**
- Commit subject: `Area: what changed` (for example `Input daemon: …`, `Session: …`, `build: …`, `Docs: …`), under about 90 characters.
- Commit body: the problem, the cause, the fix (one bullet per change), and **how it was tested** (on the device or not).
- One topic per PR. Don't mix a refactor with a behaviour change.
- **Branches are named for the work, never owned by a device.** `main` holds released and release-ready code; v0.x fixes go there directly. Larger work may live on a shared branch, split into short-lived task branches named for the task (`profiles/loader`), each merged back by a PR once CI passes. A model or platform bring-up may get its own branch (`port/rgcubexx`, `platform/rk3566`) only until it builds and passes the checks; every model's lasting home is its profile on the shared branch. Shared branches take `main` by merging, not rebasing, once other branches start from them.
- The PR description includes: what and why; **trade-offs** and what was chosen (see "Trade-offs: ask before you implement"); how it was tested (unit tests, QEMU or headless, device model); the scenarios from the reliability checklist that apply, with answers; the hardware-safety checklist with answers, if the change touches anything listed under "Read this first".

## Do not

- Do not delete files outside `work/` from build scripts (use `safe_rm`); no `rm` inside chroot commands.
- Do not add endless or rapidly re-uploaded vibration effects; all vibration goes through the input daemon's motor gate.
- Do not start a second instance of something that owns a device, and do not kill a hardware owner without waiting for it to exit.
- Do not merge hardware-facing changes that were only tested in QEMU or headless. The one exception, code that runs only on a "Test required" model, and its conditions are under "Build and test".
- Do not implement a trade-off against intended behaviour or the user experience without the user's or maintainer's decision.
