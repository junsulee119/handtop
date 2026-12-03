"""Issue text shared by the on-device preview and the relay."""

import re
import unicodedata

from . import _profile_tools

_DEVICE_ROWS = (
    ("Model", "model"),
    ("RAM", "ram"),
    ("Panel", "variant"),
    ("Platform", "platform"),
    ("Handtop", "handtop"),
    ("Image", "image"),
)


def _mention(match):
    char = match[1]
    category = unicodedata.category(char)
    return "@\u200b" if char in "-_" or category.startswith("L") or category == "Nd" else "@"


def _escape(value, cell=False):
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    value = re.sub(r"@(?=(.))", _mention, value)
    return value.replace("|", r"\|") if cell else value


def _backticks(value, minimum):
    return "`" * max(minimum, 1 + max((len(run) for run in re.findall(r"`+", value)), default=0))


def _unit_item(unit):
    fence = _backticks(unit, 1)
    if unit.startswith(("`", " ")) or unit.endswith(("`", " ")):
        unit = f" {unit} "
    return f"- {fence}{unit}{fence}"


def _known_model(model):
    if model is None:
        return False
    try:
        profiles = _profile_tools()
        return profiles is not None and model in profiles.models()
    except (OSError, ValueError):
        return False


def render(report) -> tuple[str, str, list[str]]:
    """Render the issue, including a provisional footer if Submit has yet to assign an ID."""
    problem = report["kind"] == "problem"
    area = report["area"]
    device = report["device"]
    # GitHub shows titles as plain text: entities or zero-width spaces would appear literally.
    title = report["title"]
    parts = [
        _escape(report.get("text", "")) or "_No description._",
        "\n".join([
            "| Field | Value |",
            "| --- | --- |",
            *(f"| {label} | {_escape(device[key] if device[key] is not None else 'unknown', cell=True)} |"
              for label, key in _DEVICE_ROWS),
            f"| Area | {_escape(area, cell=True)} |",
        ]),
    ]
    if problem:
        units = "\n".join(_unit_item(unit) for unit in report["failed_units"]) or "none"
        parts.append(f"### Failed units\n\n{units}")
        events = report["events"]
        lines = "\n".join(f"{event['source']}: {event['line']}" for event in events)
        fence = _backticks(lines, 3)
        block = f"{fence}text\n" + (f"{lines}\n" if lines else "") + fence
        parts.append(f"<details><summary>Recent events ({len(events)} lines)</summary>\n\n"
                     f"{block}\n\n</details>")

    report_id = report.get("report_id", "(assigned on submission)")
    parts.append(f"<sub>Sent from the Handtop reporter · report {report_id}</sub>")
    labels = ["bug" if problem else "enhancement", f"area:{area}"]
    model = device["model"]
    known = _known_model(model)
    if known:
        labels.append(f"device:{model}")
    if area == "other" or not known:
        labels.append("needs-triage")
    return title, "\n\n".join(parts), labels
