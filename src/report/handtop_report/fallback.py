"""Prepare a manual issue from the saved report."""

from pathlib import Path
import subprocess
from urllib.parse import urlencode

from . import _profile_tools, config, queue, render
from .format import AREAS

_TEMPLATES = {"problem": ("problem.yml", "happened"), "suggestion": ("suggestion.yml", "suggestion")}


def _model_option(model):
    """The issue form's option for a model: "RG35XX H (rg35xx-h)", from the profile's name."""
    if not model:
        return "Other or unknown"
    try:
        profiles = _profile_tools()
        profile = profiles.load(model) if profiles is not None else None
        name = profile.get("name", None) if profile is not None else None
    except Exception:
        name = None
    if not isinstance(name, str) or not name:
        return "Other or unknown"
    return f"{name.removeprefix('Anbernic ')} ({model})"


def _issue_url(report, title):
    """GitHub's issue form for the report's kind, with the title and device fields filled in, and
    the description when it fits. The full report goes into the form's "Report from the handheld"
    field by hand (clipboard / saved file): a URL can't carry it. No labels: the form adds its own."""
    template, text_field = _TEMPLATES[report["kind"]]
    device = report["device"]
    area = report["area"]
    fields = [("template", template), ("title", title)]
    if area in AREAS:
        fields.append(("area", AREAS[area]))
    fields.append(("model", _model_option(device.get("model"))))
    ram = (device.get("ram") or "").upper()
    fields.append(("ram", ram if ram in ("DDR3", "DDR4") else "Unknown"))
    optional = [("panel", device.get("variant")), ("handtop", device.get("handtop")),
                ("image", device.get("image")), (text_field, report.get("text") or None)]
    base = "https://github.com/" + config._repository() + "/issues/new?"
    for name, value in optional:
        if value and len(base + urlencode(fields + [(name, value)])) <= 2000:
            fields.append((name, value))
    return base + urlencode(fields)


def fallback(report_id) -> dict:
    path = queue._path("failed", report_id)
    try:
        record = queue._read_record(path)
    except OSError:
        raise OSError("Could not read the saved report.") from None
    if record is None:
        raise ValueError("Could not find the failed report.")

    report = record["report"]
    title, text, _labels = render.render(report)
    url = _issue_url(report, title)
    documents = Path.home() / "Documents"
    destination = documents / f"handtop-report-{report_id}.md"
    try:
        queue._mkdir(documents)
        queue._write_atomic(destination, text.encode("utf-8"))
    except OSError:
        raise OSError("Could not save the report in Documents.") from None
    return {"url": url, "text": text, "path": str(destination)}


def copy_to_clipboard(text) -> bool:
    try:
        subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"],
                       input=text.encode("utf-8"), stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
    return True


def qr_png(url, path) -> bool:
    try:
        result = subprocess.run(["qrencode", "-o", "-"], input=url.encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=5, check=True)
        queue._write_atomic(Path(path), result.stdout)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
    return True
