# Building the Image

## Build host

- Debian or Ubuntu, x86_64 or arm64, root (or sudo).
- About 20 GB free for a single image, plus space for the raw and compressed copies of additional images. Internet access (HTTPS to deb.debian.org, security.debian.org,
  dl.cloudsmith.io, pkgs.tailscale.com, github.com, go.dev, cdn.kernel.org, developer.arm.com, and Handtop's archive at junsulee119.github.io for FFmpeg's packages).
- On x86_64 the arm64 root filesystem is built under qemu-user emulation; an arm64 host is faster.
- The kernel-module steps (`06b`–`06e`) use Arm's GCC 15 release built for the host: x86_64 or arm64 (SHA-256 checked). Only an x86_64 host has run the full build. The arm64 compiler was checked on the x86_64 server under qemu-user (2026-11-02): same version string (`15.2.1 20251203`, Build arm-15.86), byte-identical object code for a test file, and the Cedrus module built with it has the same vermagic and the same 110 symbol versions as the x86_64 build. The symbol-version and vermagic checks in `06b` still stop the build if a module would not match ROCKNIX's kernel.
- Go for nwg-drawer: `00-host-deps.sh` downloads the Go release pinned in `build/config.sh` (SHA-256 checked) into `work/tools/go`, on x86_64 and arm64 hosts, and replaces it there when `GO_VERSION` changes. To use your own Go ≥ 1.25 instead, set `GO_TOOLCHAIN`.
- Windows cannot build the image (no Linux filesystems or ARM package scripts).

## Steps

```sh
sudo bash build/build-rootfs.sh     # 00–09b: fetch ROCKNIX and build the Debian rootfs once
sudo bash build/10-image.sh         # build all images for the platform in work/out/
```

`build-rootfs.sh` runs the numbered scripts in order; each step can be re-run on its own
(`04` recovers from an interrupted dpkg run). Everything is written below `work/` by default.

| Step | What |
|---|---|
| `00-host-deps.sh` | Build-host packages, ARM64 emulation |
| `01-fetch-rocknix.sh` / `02-extract-rocknix.sh` | Verify the ROCKNIX RAM images against their SHA-256 files. Extract both U-Boot files and the shared kernel, DTBs, modules and firmware from the DDR4 image. Check the other image’s kernel and raw U-Boot bytes |
| `03-debootstrap.sh` | Debian 13 trixie arm64 base |
| `04-install-packages.sh` | Package lists in `build/packages/`, Moonlight and Tailscale repositories |
| `04b-nwg-drawer.sh` | Cross-compiles nwg-drawer (not packaged in Debian) |
| `04e-va-api.sh` | Installs the VA-API driver that puts Chromium and VLC on the VPU ([video-decode.md](video-decode.md)) |
| `04c-v4l2-ffmpeg.sh` | FFmpeg with the V4L2 request-API hwaccels (Cedrus VPU), packaged under Debian's names (`+handtop<rev>`, `FFMPEG_HANDTOP_REV` in `config.sh`, kept in `work/pkg-ffmpeg/`): downloaded from Handtop's archive when that version is published, otherwise cross-built from Debian's own source package (`build/ffmpeg/`); then installed over Debian's ([video-decode.md](video-decode.md#packages)) |
| `05-configure-base.sh` | Overlay files, hostname, user, locale, timezone, fstab |
| `06-hardware.sh` / `06b-cedrus.sh` | ROCKNIX modules/firmware, H700 quirks; builds the video decoder modules (see `video-decode.md`) |
| `06c-ffs-xinput.sh` / `06d-joypad.sh` / `06e-uhid.sh` | The wired controller gadget, the patched joypad driver and `uhid` ([kernel.md](kernel.md)) |
| `07-desktop.sh` | Auto-login session and desktop configuration |
| `07b`–`07j` | The OSD and snow (C), the boot screen, the theme system, the media apps, the Update app, the profile reader, the Reporter, Date & time, Doom (each runs its component's tests first) |
| `08-input.sh` / `09-services.sh` | Input daemon, system services |
| `09b-packages.sh` | Handtop's own files become its eight packages (`build/pkg/`; full list in [services/update-internals.md](services/update-internals.md#packages-archive-and-releases)): `handtop-core`, `handtop-desktop`, `handtop-video` (VA driver), `handtop-profiles`, `handtop-keyring`, the kernel modules `handtop-modules-h700-<kernel>`, and the metapackages `handtop-platform-h700` and `handtop`. The version is `RELEASE_VERSION` when HEAD carries the tag `v$RELEASE_VERSION`, otherwise `RELEASE_VERSION+<date>.g<hash>`; `HANDTOP_RELEASE=1` makes a missing tag an error. The packages are installed back into the rootfs unchanged so dpkg owns them; packages kept in `work/pkg/` for the apt repository ([apt-repository.md](apt-repository.md)) |
| `10-image.sh` | Build `root.ext4` once, then copy it and write the model and RAM identity for each selected image. Build a boot partition from each model’s profile, assemble the images and compress and checksum them |

Shared settings such as user name and timezone are in `build/config.sh`. The selected
platform file in `build/platforms/` supplies the ROCKNIX version, toolchain, CMA size and boot layout.

## Selecting images

| Setting | Default | Use |
|---|---|---|
| `PLATFORM` | `h700` | Select the platform for both commands. Use a separate `WORK` directory per platform or independent build. |
| `MODELS` | Every model on the platform | Space-separated model IDs for `10-image.sh`. |
| `RAM_TYPES` | All RAM types listed by each selected model | Space-separated RAM types for `10-image.sh`. A model is built for the selected types listed in its profile. |
| `KEEP_RAW_IMAGES` | `0` | `1` keeps the uncompressed `.img` next to each `.img.xz` in `work/out` (about 3 GB each). |

The chroot uses the build host's DNS settings during package installation. Image assembly replaces `/etc/resolv.conf` with an empty regular file and checks it in the shared root partition. NetworkManager writes the DNS settings when the handheld connects to a network. Image assembly also removes the debootstrap log, which can contain build paths.

Run `build/10-image.sh --list` to print the planned `.img.xz` names without root or a built rootfs.
After building the rootfs, build just the RG40XX V for DDR4, for example.

```sh
MODELS=rg40xx-v RAM_TYPES=DDR4 bash build/10-image.sh --list
sudo env MODELS=rg40xx-v RAM_TYPES=DDR4 bash build/10-image.sh
```

The shared rootfs is prepared for first boot, with an empty machine ID, fresh home and no SSH host
keys. Each ext4 copy gets its own `/etc/handtop/model`. The boot partition contains
`dtb-<variant>.img` for each panel in the model profile and starts with its default as `dtb.img`.
Models with a `boot.check` carry `panel.txt`; `rg35xxh-panel` picks the variant from the profile's check, and
`panel.txt` overrides it. See [Screen panel check](services/panel.md).

Tagged releases use `handtop-<date>-v<version>-<model>.img.xz`. Development builds use
`<date>-<short-git-hash>` in place of `<date>-v<version>`. DDR3 adds `-DDR3` just before
`.img.xz`. For example, `handtop-20261201-v0.6.3-rg35xx-h.img.xz` and
`handtop-20261201-v0.6.3-rg40xx-v-DDR3.img.xz`. (Builds before v0.6.3 left the model ID out of the
RG35XX H names; its published v0.6.2 downloads were renamed to carry it.)
Each compressed image gets its `.img.xz.sha256`; the raw `.img` is kept only with `KEEP_RAW_IMAGES=1`.

If the build host is behind a TLS-inspecting proxy, set `BUILD_EXTRA_CA` to its CA file; it is
trusted only during the build and removed from the rootfs afterwards.

## Safety rules in the scripts

- All paths are absolute (from the script location, never `~`) and the scripts stop if `WORK` or
  `ROOTFS` is empty or outside the project (`build/lib/safety.sh`).
- Files are deleted only through `safe_rm`, and only inside `work/`.
- No `rm` inside chroot commands (bind mounts reach the host); `in_chroot` rejects them.

## Testing without the device

- `tools/qemu-test.sh` — boots the built rootfs in QEMU (arm64 `virt`, 640×480, Debian kernel)
  and checks first-boot services and the desktop.
- `tools/headless-test.sh`, `tools/waybar-test.sh`, `tools/osk-test.sh` — run labwc / Waybar /
  the on-screen keyboard headless inside the rootfs and save screenshots to `work/screens/`.
- `tools/test-wifi-import.sh` — tests `wifi.txt` parsing (BOM, CRLF, spaces).
- Input daemon unit tests: `python3 src/inputd/tests/test_core.py`.

## Debugging on the device

- `logs/boot-NNNN.txt` on the boot partition: written 60 s and 3 min after each boot (failed units,
  network, input devices, displays, battery, memory, session logs, kernel warnings); newest 5 kept.
- Persistent journal: `journalctl -b -1` after a reboot.
- Session logs: `~/.local/state/session/` (labwc, Waybar, input daemon).
- Input daemon key logging: `touch $XDG_RUNTIME_DIR/rg35xxh-inputd.debug` and restart the session.
- Kernel serial console on the UART header, `ttyS0` at 115200 baud.
