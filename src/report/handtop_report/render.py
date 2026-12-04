"""Issue text shared by the on-device preview and the relay."""

import re
import unicodedata

from . import _profile_tools
from .format import AREAS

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


_MARKS = {"error": "E", "warning": "W", "info": " "}


def event_text(events) -> str:
    """Format 2 events as plain text: a heading per boot, then "time mark group: line", where a line
    from the same group as the one above is indented under it instead of repeating the group."""
    lines, boot, group = [], None, None
    for event in events:
        if event["boot"] != boot:
            boot, group = event["boot"], None
            lines.append("--- previous boot ---" if boot == -1 else "--- this boot ---")
        name = event["group"] or event["source"]
        head = " " * (len(name) + 1) if name == group else name + ":"
        group = name
        lines.append(f'{event["time"] or "--:--:--"} {_MARKS[event["level"]]} {head} {event["line"]}')
    return "\n".join(lines)


def _events_block(events, summary):
    fence = _backticks(events, 3)
    block = f"{fence}text\n" + (f"{events}\n" if events else "") + fence
    return f"<details><summary>{summary}</summary>\n\n{block}\n\n</details>"


def render(report) -> tuple[str, str, list[str]]:
    """Render the issue, including a provisional footer if Submit has yet to assign an ID."""
    problem = report["kind"] == "problem"
    area = report["area"]
    device = report["device"]
    version2 = report["format"] == 2
    # GitHub shows titles as plain text: entities or zero-width spaces would appear literally.
    title = report["title"]
    rows = [f"| {label} | {_escape(device[key] if device[key] is not None else 'unknown', cell=True)} |"
            for label, key in _DEVICE_ROWS]
    if version2:
        rows.append(f"| Category | {AREAS[area] if area else 'none'} |")
    else:
        rows.append(f"| Area | {_escape(area, cell=True)} |")
    parts = [
        _escape(report.get("text", "")) or "_No description._",
        "\n".join(["| Field | Value |", "| --- | --- |", *rows]),
    ]
    if problem and version2:
        if report["failed_units"]:
            units = "\n".join(_unit_item(unit) for unit in report["failed_units"])
            parts.append(f"### Failed services\n\n{units}")
        events = report["events"]
        parts.append(_events_block(event_text(events),
                                   f"Recent events ({len(events)} lines, times in UTC)"))
    elif problem:
        units = "\n".join(_unit_item(unit) for unit in report["failed_units"]) or "none"
        parts.append(f"### Failed units\n\n{units}")
        events = report["events"]
        lines = "\n".join(f"{event['source']}: {event['line']}" for event in events)
        parts.append(_events_block(lines, f"Recent events ({len(events)} lines)"))

    report_id = report.get("report_id", "(assigned on submission)")
    parts.append(f"<sub>Sent from the Handtop reporter · report {report_id}</sub>")
    labels = ["bug" if problem else "enhancement"]
    if area:
        labels.append(f"area:{area}")
    model = device["model"]
    known = _known_model(model)
    if known:
        labels.append(f"device:{model}")
    if area in (None, "other") or not known:
        labels.append("needs-triage")
    return title, "\n\n".join(parts), labels
