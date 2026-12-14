# Writing a Handtop profile

Add `models/<id>.toml` using the suffix of the model’s ROCKNIX device-tree name.
Reference its platform by ID and put shared values in `platforms/<id>.toml`.
Record new findings in the evidence pages and check device tree names against
its pinned ROCKNIX inventory. [Profile format](#reference) · [How models are supported](../DESIGN.md) · [Evidence](../evidence/README.md)

Give every value a quoted dotted key in `[sources]` or `[unconfirmed]`.
`schema`, `id`, `name` and `platform` are exempt. A source is a path relative to
`ports/`, such as `evidence/h700.md#usb`. Copy the anchor from the rendered
heading. [GitHub section links](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#section-links)

Cite arrays of scalars as a whole (`"display.size_mm"`). For USB port tables,
use a zero-based decimal index in brackets and cite each field individually
(`"usb.ports[0].name"`, `"usb.ports[0].role"`, `"usb.ports[0].host_mode"`). Cite
an empty list as `"usb.ports"`.

For a value the spec allows to be unconfirmed, use its safe value and put the
reason in `[unconfirmed]`. For example, `"usb.ports[0].host_mode" = "Host mode needs a hardware test."`
If a model has multiple variants and leaves out `[boot.check]`, give the reason
under `"boot.check"` in `[unconfirmed]`.

## Schema 2

Schema 1 profiles still load. Set `schema = 2` to add the fields below to a
profile. Each field needs a `[sources]` entry.

| Profile | Key | Value |
|---|---|---|
| Platform | `display.internal_output` | Internal Wayland connector name (`"DSI-1"` on H700) |
| Platform | `leds.power`, `leds.status` | LED function suffixes such as `"power"` and `"status"` |
| Model | `outputs.rgb_leds` | Boolean indicating the presence of RGB stick LEDs |

Run `tools/profiles/check.py` from the repository root. Pass `--root DIR` to
check another profile tree against the same repository evidence and defaults.
For schema 2 platform profiles, the check compares `display.internal_output`
with labwc's `MoveToOutput` targets and kanshi's internal output directives.
Both the `handheld` and `docked` kanshi profiles must name that output.

## Runtime helper

On a device, `handtop_profile.display` reads the same model and profile files
as `handtop-profile`. In a test, set `HANDTOP_MODEL_FILE` and
`HANDTOP_PROFILE_ROOT` to select the model and profile tree.

- `internal_output()` uses `HANDTOP_INTERNAL_OUTPUT` (for example `HEADLESS-1`),
  then the platform's connector name, then `DSI-1`.
- `internal_size(outputs=None)` uses the internal connector's current pixel
  mode from `wlr-randr --json` even when the connector is disabled and still
  reports a current mode. It falls back to the model's dimensions, then
  640×480. Pass the decoded list to skip the command in tests.
- `has_sticks()` reads the model's stick count and defaults to true when the
  profile is unavailable.
- `led_path(function)` looks up a function declared by the platform, matching
  a literal `:<function>` suffix under `/sys/class/leds`. It returns `None`
  when there is no match. `HANDTOP_SYSFS_ROOT` replaces `/sys` in tests.

The helper logs the first fallback in each process.

## Reference

The profile format in full: where each layer lives, the platform and model profiles, the loader, the command and the validator. Schema 2 adds the fields above.

### Layers in files

| Layer | Source in the repo | On the card |
|---|---|---|
| Platform, build values | `build/platforms/<platform>.sh` (shell, sourced by `build/config.sh`) | not shipped |
| Platform, runtime values | `ports/profiles/platforms/<platform>.toml` | `/usr/local/share/handtop/profiles/platforms/<platform>.toml` |
| Model | `ports/profiles/models/<model>.toml` | `/usr/local/share/handtop/profiles/models/<model>.toml` |
| Which model this card is | written by the build | `/etc/handtop/model` (exists since v0.5.0: `model=` and `ram=`) |
| Which kernel and platform the boot partition has | written by the build | `/etc/handtop/boot-abi` (exists since v0.5.0: `platform=`, `kernel=`, `kernel_sha256=`, `rocknix=`) |

Build-only values (ROCKNIX image name, kernel version, toolchain, bootloader file and offset, `cma=`, the video-engine overlay) stay in shell because the build is shell; they never reach the card. Everything a program on the card may need goes in the TOML profiles.

IDs are lower case with hyphens. A model ID is the suffix of its ROCKNIX device tree name (`sun50i-h700-anbernic-<id>.dtb`): `rg35xx-h` (already in use), `rg40xx-v`, `rgcubexx`, `rg35xx-sp`. Platform ID: `h700`, the same word `boot-abi` already uses.

### Profile format

TOML (read with Python's `tomllib`, standard since 3.11; Debian 13 has 3.13). Chosen over JSON because profiles are edited by hand and need comments next to the values.

#### Every claim has a source

A profile is a set of claims about hardware, so each value is either sourced or marked as not confirmed:

```toml
[sources]                         # key path -> evidence page (and anchor), relative to ports/
"display.width"  = "evidence/rgcubexx.md"
"input.sticks"   = "evidence/rgcubexx.md"

[unconfirmed]                     # key path -> why; the value given is the safe default
"usb.ports[0].host_mode" = "only the OTG port; host mode untested (evidence/h700.md#usb)"
```

The validator fails if any value (except `id`, `name`, `platform`, `schema`) is in neither table, or in both. A sourced key's page must exist. "Safe default" means the value the code can act on without risk: for example `host_mode = "off"` and no variant check.

#### Platform profile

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

#### Model profile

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

A key may be added in a later schema version; the loader rejects profiles with a `schema` it doesn't know.

### Loader, reader, validator

Python 3 standard library only (the card has no extra Python packages for this).

#### Module `handtop_profile` (`src/profile/handtop_profile/`)

```python
SCHEMA = 1
DEFAULT_ROOT = "/usr/local/share/handtop/profiles"   # env HANDTOP_PROFILE_ROOT overrides
MODEL_FILE = "/etc/handtop/model"                     # env HANDTOP_MODEL_FILE overrides

class ProfileError(Exception): ...

def read_identity(path=None) -> dict | None
    # {"model": "rg35xx-h", "ram": "DDR4"} from /etc/handtop/model; None if missing or unreadable

def load_files(model_path, platform_path) -> Profile
    # parse and check both files against the schema; raises ProfileError with every problem found

def load(model_id=None, root=None) -> Profile | None
    # model_id None: from read_identity(). Never raises: on any problem it logs one line to stderr
    # (or syslog when there is no terminal) and returns None, so callers change nothing.

def models(root=None, platform=None) -> list[str]
    # model IDs found under root, sorted; only those of one platform if given

class Profile:
    id: str              # model ID
    platform_id: str
    model: dict          # the model file as parsed
    platform: dict       # the platform file as parsed
    def get(self, key, default=None)
        # dotted key; "platform.<key>" reads the platform profile, anything else the model;
        # [sources] and [unconfirmed] are not values and can't be read with get()
    def unconfirmed(self) -> dict   # model and platform [unconfirmed] tables, keys prefixed the same way
```

`src/profile/handtop_profile/validate.py` holds the rules of this spec as `validate(root, evidence_dir=None, facts=None) -> list[str]` (empty list = valid), so the card, the build and CI share one implementation.

#### Command `handtop-profile` (`overlay/usr/local/bin/handtop-profile`)

```
handtop-profile [--root DIR] [--model ID] get KEY        # scalar: printed; list: one item per line;
                                                         # table: its keys, one per line
handtop-profile [--root DIR] [--model ID] model          # the model ID in use
handtop-profile [--root DIR] models [--platform ID]      # model IDs, one per line
exit 0: done; 2: usage; 3: no usable profile, or no such key
```

It imports the module from `/usr/local/lib/handtop-profile` on the card, or from `src/profile` next to it in a repository checkout (resolved from the script's own path), so the build host can use the same command: `overlay/usr/local/bin/handtop-profile --root ports/profiles --model rgcubexx get boot.default`.

#### Validator `tools/profiles/check.py`

`tools/profiles/check.py [--root ports/profiles]`: runs `validate()` with `ports/evidence/` and `ports/evidence/h700-20261001-facts.json`, prints each problem as `file: key: message`, exits 1 if there is any. Run by `tools/ci-checks.sh`.

#### Values that are not confirmed

A key listed in `[unconfirmed]` holds the value that keeps every function reachable with the D-pad and A and touches no hardware the model may not have:

| Key | Safe value |
|---|---|
| `input.sticks` | `0` |
| `input.l3_r3`, `input.lid` | `false` |
| `outputs.motor` | `false` |
| `outputs.leds` | `[]` |
| `usb.ports[<n>].host_mode` (zero-based index, one entry per port) | `"off"` |
| `boot.check` | left out; the default variant is used |

Other keys must be sourced; the validator refuses them in `[unconfirmed]`.
