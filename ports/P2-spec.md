# P2: profiles and build (spec)

**Status (2026-12-01): draft for Jason's review.** Once the open questions at the end are decided, this file is the contract the P2 tasks follow; a task that needs to break it stops and says so instead of inventing its own rule. Background and the decisions behind it: [PLAN.md](PLAN.md).

## Scope

P2 adds data and the build around it. **No program reads a profile yet** (that is P3), so an RG35XX H built from this branch must behave exactly like v0.5.1.

In P2:
- the profile format, a loader, a validator and a command-line reader;
- the H700 platform profile and four model profiles: RG35XX H, RG40XX V, RG CubeXX, RG35XX SP;
- the `handtop-profiles` package and the virtual `handtop-platform` package;
- a build that makes one root filesystem per platform and one image per model and RAM type;
- a regression check: the new RG35XX H image against v0.5.1, file by file;
- one safety guard: hardware checks written for the RG35XX H do nothing on another model.

Not in P2: code reading profiles, screen sizes other than 640×480, the virtual test platform, the reporter app, releasing other models' images (P5), a second platform.

## Layers in files

| Layer | Source in the repo | On the card |
|---|---|---|
| Platform, build values | `build/platforms/<platform>.sh` (shell, sourced by `build/config.sh`) | not shipped |
| Platform, runtime values | `ports/profiles/platforms/<platform>.toml` | `/usr/share/handtop/profiles/platforms/<platform>.toml` |
| Model | `ports/profiles/models/<model>.toml` | `/usr/share/handtop/profiles/models/<model>.toml` |
| Which model this card is | written by the build | `/etc/handtop/model` (exists since v0.5.0: `model=` and `ram=`) |
| Which kernel and platform the boot partition has | written by the build | `/etc/handtop/boot-abi` (exists since v0.5.0: `platform=`, `kernel=`, `kernel_sha256=`, `rocknix=`) |

Build-only values (ROCKNIX image name, kernel version, toolchain, bootloader file and offset, `cma=`, the video-engine overlay) stay in shell because the build is shell; they never reach the card. Everything a program on the card may need goes in the TOML profiles.

IDs are lower case with hyphens. A model ID is the suffix of its ROCKNIX device tree name (`sun50i-h700-anbernic-<id>.dtb`): `rg35xx-h` (already in use), `rg40xx-v`, `rgcubexx`, `rg35xx-sp`. Platform ID: `h700`, the same word `boot-abi` already uses.

## Profile format

TOML (read with Python's `tomllib`, standard since 3.11; Debian 13 has 3.13). Chosen over JSON because profiles are edited by hand and need comments next to the values.

### Every claim has a source

A profile is a set of claims about hardware, so each value is either sourced or marked as not confirmed:

```toml
[sources]                         # key path -> evidence page (and anchor), relative to ports/
"display.width"  = "evidence/rgcubexx.md"
"input.sticks"   = "evidence/rgcubexx.md"

[unconfirmed]                     # key path -> why; the value given is the safe default
"usb.host_mode"  = "only the OTG port; host mode untested (evidence/h700.md#usb)"
```

The validator fails if any value (except `id`, `name`, `platform`, `schema`) is in neither table, or in both. A sourced key's page must exist. "Safe default" means the value P3 code can act on without risk: for example `host_mode = "off"` and no variant check.

### Platform profile

```toml
schema   = 1
id       = "h700"
name     = "Allwinner H700"

[kernel]
modules_package = "handtop-modules-h700"   # + "-<kernel release>"
platform_package = "handtop-platform-h700"

[gamepad]
device_name = "H700 Gamepad"               # rocknix-singleadc-joypad, same on every H700 model
driver      = "rocknix-singleadc-joypad"

[power]
pmic        = "axp717"                     # read only; Handtop never writes to it

[video]
decoder     = "cedrus"                     # hardware decoding through Handtop's VA driver

[recovery]
options     = ["joypad", "handtop"]        # the recovery.txt keys this platform supports

[ram]
types       = ["DDR4", "DDR3"]             # bootloaders ROCKNIX ships for the platform
```

### Model profile

```toml
schema   = 1
id       = "rg35xx-h"
name     = "Anbernic RG35XX H"
platform = "h700"
ram      = ["DDR4", "DDR3"]                # images built; subset of the platform's

[display]
width     = 640
height    = 480
rotation  = 0                              # 0, 90, 180 or 270, as the panel is mounted
size_mm   = [70, 53]

[boot]                                     # device trees, all from the ROCKNIX release
default   = "regular"
[boot.variants.regular]
dtb       = "sun50i-h700-anbernic-rg35xx-h.dtb"
[boot.variants.rev6]
dtb       = "sun50i-h700-anbernic-rg35xx-h-rev6-panel.dtb"

[boot.check]                               # leave out when the model has one device tree
kind      = "gpio"
pin       = "PE6"
pull      = "up"                           # "up" (RG35XX H) or "none" (RG40XX, RG35XX SP: stock reads without changing it)
high      = "regular"
low       = "rev6"

[input]
sticks    = 2                              # 0, 1 or 2
l3_r3     = true                           # the stick buttons exist
lid       = false
volume_keys = true

[outputs]
hdmi      = true
motor     = true
leds      = ["power", "status"]            # LED names from the device tree that Handtop may use

[radios]
wifi      = true
bluetooth = true

[usb]                                      # one entry per physical port
ports = [
  { name = "left",  role = "host", host_mode = "on"  },
  { name = "right", role = "otg",  host_mode = "off" },
]
```

The values above show the shape only. The real values, and their sources, come from `ports/evidence/`. Rules the validator enforces:
- `platform` names an existing platform profile; `ram` is a subset of its `ram.types`;
- every `boot.variants.*.dtb` is in `ports/evidence/h700-20261001-facts.json` (the device trees of the ROCKNIX release Handtop builds from); `boot.default` and the check's `high` / `low` name existing variants; a model with more than one variant has a `boot.check`, or a note in `[unconfirmed]` saying why not;
- `boot.check.pin` is one the platform allows reading (H700: PE6 only, for now);
- types and ranges as shown; unknown keys are errors, so a typo can't hide a value.

A key may be added in a later schema version; P2 code rejects profiles with a `schema` it doesn't know.

## Loader, reader, validator

- **`handtop_profile`** (Python, in `src/profile/`): `load(model_id=None)` reads `/etc/handtop/model` when no ID is given and returns the model and its platform. Missing or unknown model, missing platform, unreadable or invalid file: returns `None` and logs one line; it never raises into the caller, so P3 code falls back to changing nothing.
- **`handtop-profile`** (command): `handtop-profile get display.width`, `handtop-profile get platform.gamepad.device_name`, `handtop-profile model`. Exit 0 with the value, exit 3 when there is no usable profile. For shell scripts and session-start rendering in P3.
- **Validator** (`tools/profiles/check.py`): all of the rules above, for every file in `ports/profiles/`; run by `tools/ci-checks.sh`. It uses the same loader, so the card and CI can't disagree.
- Test root: `HANDTOP_PROFILE_ROOT` and `HANDTOP_MODEL_FILE` override the paths for tests.

## Packaging and the update system

- **`handtop-profiles`** (Architecture all, version = the release): the loader, the command and every platform and model profile. Owned through `build/pkg/classes.txt` like the other Handtop files. The `handtop` metapackage depends on `handtop-profiles (= <version>)`.
- **Virtual platform package:** `handtop-platform-h700` gets `Provides: handtop-platform (= <version>)` and `Conflicts: handtop-platform`. The `handtop` metapackage depends on `handtop-platform (= <version>)` instead of `handtop-platform-h700 (= <version>)`. Effect: an update can never pull in another platform's packages, and a second platform only adds its own `handtop-platform-<soc>`.
- **`handtop-update`:** `MIGRATE_TARGETS` takes the platform package from `/etc/handtop/boot-abi` (`platform=`), not a constant. The worker refuses a plan whose platform package doesn't match `boot-abi` (the modules package's kernel check stays as a second guard).
- **Going back:** `handtop=previous` from the first release with `handtop-profiles` to v0.5.1 must remove `handtop-profiles` and leave the platform packages as v0.5.1 had them. `tools/update-test.sh` gets that case; `tools/migrate-test.sh` checks a moved v0.4.x card ends with `handtop-profiles` installed.
- Because this touches packaging and the worker, it needs the root test round (`update-test`, `migrate-test` v0.4.0 and v0.4.1, `repo-test`) before merge, as in the release checklist.

## Build

- `build/config.sh` reads `PLATFORM` (default `h700`) and sources `build/platforms/$PLATFORM.sh`, which holds what is H700-specific today: `ROCKNIX_IMAGE` (with `RAM_TYPE`), `KVER`, the kernel toolchain, the joypad driver pin, `CMA_SIZE`, the bootloader file and its offset, the video-engine overlay. Values and results for the H700 stay exactly as now.
- **One root filesystem per platform**, built once (steps 00–09b) as today. The steps that read `$RAM_TYPE` only for the bootloader file must not change the root filesystem; step 02 extracts the bootloader of every RAM type the platform has (from one ROCKNIX image if it carries them all, otherwise from each RAM type's image), so making a DDR3 image no longer means rebuilding anything.
- **Image loop** (`build/10-image.sh` split into a once-per-platform part and a per-image part):
  1. once per platform: finish the root filesystem (empty `machine-id`, no SSH host keys, fresh home), then make `root.ext4` once;
  2. per model and RAM type: copy `root.ext4` and write `/etc/handtop/model` into the copy with `debugfs -w` (the shared root filesystem directory is never touched per image); build the boot partition from the model's profile: every variant's device tree from the ROCKNIX release with the video-engine overlay as `dtb-<variant>.img`, the default copied to `dtb.img`, the original default as `dtb-rocknix.img`; then the bootloader for that RAM type; then compress and checksum.
  3. The RG35XX H keeps its file names (`dtb-regular.img`, `dtb-rev6.img`): its variants are named `regular` and `rev6`.
- `MODELS` (default: every model profile of the platform) and `RAM_TYPES` choose what gets built; `release-build.sh` builds all of them.
- **Safety guard:** `rg35xxh-panel` reads PE6 and replaces `dtb.img`. Until P3 makes it follow the profile, it exits without doing anything unless `/etc/handtop/model` says `model=rg35xx-h`. The same check for anything else written for the H that touches hardware at boot (to be listed by the build task; `rg35xxh-hwinit` uses H700 quirks and stays).
- Build time target: about 1.5 minutes per extra image (measured 2026-11-18), so four models with two RAM types each add roughly 10–12 minutes.

## Regression check

`tools/image-diff.py <old.img[.xz]> <new.img[.xz]> --allow <file>` (no root, no mounts: partitions are read at their offsets with `debugfs` and `mtools`). For both partitions it compares path, type, mode, owner, size, SHA-256 and link target, and the bootloader area. Allowed differences are listed in `ports/testing/rg35xx-h-p2-allow.txt` with a reason per line (expected: the profiles files and their dpkg entries, the `handtop` metapackage's control data, per-build files the release checklist already lists). Anything else fails. Run on the RG35XX H DDR4 and DDR3 images against v0.5.1.

## Tasks (parallel, one input and one output file each)

| Task | Writes | Reads only |
|---|---|---|
| T1 Loader, reader, validator | `src/profile/`, `tools/profiles/`, its tests, one line in `tools/ci-checks.sh` | this spec |
| T2 H700 platform + RG35XX H profiles, regression tool | `ports/profiles/platforms/h700.toml`, `ports/profiles/models/rg35xx-h.toml`, `tools/image-diff.py`, `ports/testing/rg35xx-h-p2-allow.txt` | evidence, `build/` |
| T3 RG40XX V profile | `ports/profiles/models/rg40xx-v.toml` | evidence |
| T4 RG CubeXX profile | `ports/profiles/models/rgcubexx.toml` | evidence |
| T5 RG35XX SP profile | `ports/profiles/models/rg35xx-sp.toml` | evidence |
| T6 Build loop | `build/config.sh`, `build/platforms/`, `build/02-*.sh`, `build/10-image.sh` (split), `rg35xxh-panel` guard | profiles (format only) |
| T7 Packaging and update system | `build/pkg/*`, `build/09b-packages.sh`, `overlay/usr/local/sbin/handtop-update`, `tools/update-test.sh`, `tools/migrate-test.sh` | this spec |

No two tasks write the same file. T3–T5 can't run the validator before integration; they follow this spec and say in their output which values they left unconfirmed. Integration, builds and the root tests are done afterwards on the build server.

## Open questions for Jason

1. **Image names.** Proposed: `handtop-<date>-v<version>-<model>.img.xz` (+ `-DDR3`), and the RG35XX H keeps its current name, so its download links and docs don't change.
2. **DDR3 images for every model**, or only for the H until a report says another model has DDR3 units? Proposed: build both for every model (cheap), release both in P5 with the same "no LED at all" rule.
3. **Format:** TOML as above, or JSON?
4. **Hostname and labels** stay `rg35xxh` / `rg35xxh-root` on every model in P2 (renaming is not a goal of the plan). Revisit in P3 if a model's owners find it confusing?
