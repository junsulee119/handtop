# Writing a Handtop profile

Add `models/<id>.toml` using the suffix of the model’s ROCKNIX device-tree name.
Reference its platform by ID and put shared values in `platforms/<id>.toml`.
Record new findings in the evidence pages and check device tree names against
its pinned ROCKNIX inventory. [Profile format](../P2-spec.md#profile-format) · [Evidence](../evidence/README.md)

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
