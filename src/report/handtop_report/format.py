"""Validation for the report sent to the relay: format 2 (made by this version) and format 1."""

import json
import re
from datetime import datetime

AREAS = {
    "display": "Display",
    "controls": "Controls",
    "sound": "Sound",
    "wifi": "Wi-Fi",
    "bluetooth": "Bluetooth",
    "video": "Video",
    "sleep": "Sleep",
    "update": "Update",
    "apps": "Apps",
    "other": "Other",
}
KINDS = ("problem", "suggestion")
LIMITS = {"title": 120, "text": 4000, "events": 200, "line": 300, "body": 32 * 1024}
DEVICE_FIELDS = ("model", "ram", "variant", "platform", "handtop", "image")
SOURCES = ("journal", "kernel", "handtop", "session")
FORMAT = 2
LEVELS = ("error", "warning", "info")
BOOTS = (0, -1)   # this boot, the previous one
_TIME = re.compile(r"[0-2][0-9]:[0-5][0-9]:[0-5][0-9]")
_GROUP = re.compile(r"[A-Za-z0-9@._:()/+-]{1,64}")
MODEL_ID = re.compile(r"[a-z0-9-]{1,32}")

_REPORT_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_CREATED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")
_SINGLE_LINE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
_MULTILINE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_FIELDS = {"format", "report_id", "created", "kind", "area", "title", "text", "device",
           "failed_units", "events"}


def _string(value, minimum=0, maximum=None, multiline=False):
    banned = _MULTILINE if multiline else _SINGLE_LINE
    return (isinstance(value, str) and minimum <= len(value)
            and (maximum is None or len(value) <= maximum) and not banned.search(value))


def _created(value):
    if not isinstance(value, str) or not _CREATED.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _json_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _check_device(device, errors):
    if not isinstance(device, dict) or device.keys() != set(DEVICE_FIELDS):
        errors.append("device must contain model, ram, variant, platform, handtop and image")
        return
    for field, value in device.items():
        if value is not None and not _string(value):
            errors.append(f"device.{field} must be a UTF-8 string without control characters or null")
    model = device["model"]
    if isinstance(model, str) and not MODEL_ID.fullmatch(model):
        errors.append("device.model must be a model ID or null")


def _check_problem(report, errors):
    units = report.get("failed_units")
    if not isinstance(units, list) or any(not _string(unit, 1) for unit in units):
        errors.append("failed_units must be a list of nonempty unit names without control characters")

    events = report.get("events")
    if not isinstance(events, list) or len(events) > LIMITS["events"]:
        errors.append(f'events must be a list of at most {LIMITS["events"]} entries')
        return
    keys = {"source", "line"} if report.get("format") == 1 else {"source", "line", "boot", "time", "level", "group"}
    for index, event in enumerate(events):
        if not isinstance(event, dict) or event.keys() != keys:
            errors.append(f"events[{index}] must contain " + ", ".join(sorted(keys)))
        elif event["source"] not in SOURCES or not _string(event["line"], maximum=LIMITS["line"]):
            errors.append(f'events[{index}] needs a known source and a line of at most {LIMITS["line"]} characters without controls')
        elif keys != {"source", "line"} and (
                type(event["boot"]) is not int or event["boot"] not in BOOTS
                or event["level"] not in LEVELS
                or not (event["time"] is None or (isinstance(event["time"], str) and _TIME.fullmatch(event["time"])))
                or not (event["group"] is None or (isinstance(event["group"], str) and _GROUP.fullmatch(event["group"])))):
            errors.append(f"events[{index}] needs boot 0 or -1, a level, an HH:MM:SS time or null and a group name or null")


def validate(report) -> list[str]:
    """Return errors for a submitted report, without including the report's content."""
    if not isinstance(report, dict):
        return ["report must be an object"]

    errors = []
    if report.keys() - _FIELDS:
        errors.append("report contains unknown fields")
    version = report.get("format")
    if type(version) is not int or version not in (1, 2):
        errors.append("format must be 1 or 2")
    report_id = report.get("report_id")
    if not isinstance(report_id, str) or not _REPORT_ID.fullmatch(report_id):
        errors.append("report_id must be a UUID4")
    if not _created(report.get("created")):
        errors.append("created must be a UTC timestamp ending in Z")

    kind = report.get("kind")
    if kind not in KINDS:
        errors.append("kind must be problem or suggestion")
    area = report.get("area")
    # Format 2: the area is an optional tag the user may set; format 1 always had one.
    if not ((isinstance(area, str) and area in AREAS) or (area is None and version == 2)):
        errors.append("area must be a known area" + (" or null" if version == 2 else ""))
    if not _string(report.get("title"), 1, LIMITS["title"]):
        errors.append(f'title must be 1 to {LIMITS["title"]} characters without controls')
    if not _string(report.get("text", ""), maximum=LIMITS["text"], multiline=True):
        errors.append(f'text must be at most {LIMITS["text"]} characters with only newline allowed as a control')
    _check_device(report.get("device"), errors)
    if kind == "problem":
        _check_problem(report, errors)
    elif kind == "suggestion" and ("failed_units" in report or "events" in report):
        errors.append("a suggestion cannot contain failed_units or events")

    if not errors and _json_size(report) > LIMITS["body"]:
        errors.append(f'compact UTF-8 JSON must be at most {LIMITS["body"]} bytes')
    return errors
