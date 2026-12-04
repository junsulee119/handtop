"""Prepare a manual issue from the saved report."""

from html import escape
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode

from . import config, queue, render
from .format import AREAS

_DEVICE_FIELDS = (("model", "Model"), ("ram", "RAM"), ("variant", "Panel"),
                  ("platform", "Platform"), ("handtop", "Handtop"), ("image", "Image"))


def _cell(value):
    escaped = escape(value if value is not None else "unknown", quote=False).replace("|", r"\|")
    return re.sub(r"@(?=[\w-])", "@\u200b", escaped)


def _issue_url(report, title):
    base = "https://github.com/" + config._repository() + "/issues/new?"
    area = report["area"]
    tag = AREAS[area] if report["format"] == 2 and area in AREAS else area if area else "none"
    rows = ["| Field | Value |", "| --- | --- |",
            f"| {'Tag' if report['format'] == 2 else 'Area'} | {_cell(tag)} |"]

    def url(table):
        # No labels: GitHub drops them for people without triage access to the repository.
        return base + urlencode({"title": title, "body": "\n".join(table)})

    for key, label in _DEVICE_FIELDS:
        row = f"| {label} | {_cell(report['device'].get(key))} |"
        if len(url(rows + [row])) <= 2000:
            rows.append(row)
    return url(rows)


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
