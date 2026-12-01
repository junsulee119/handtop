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

Run `tools/profiles/check.py` from the repository root. Pass `--root DIR` to
check another profile tree against the same repository evidence.
