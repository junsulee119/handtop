"""The per-user taskbar clock preference. Waybar decides whether to use it."""

import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile


FORMATS = ("24", "12")


def _waybar(option):
    return subprocess.run(
        ["rg35xxh-waybar", option], capture_output=True, text=True,
        errors="replace", check=True, timeout=3,
    ).stdout.strip()


def current_format():
    return _waybar("--clock-format")


def _write_preference(value):
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rg35xxh"
    config.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=config, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(value + "\n")
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staged.replace(config / "clock-format")
            directory = os.open(config, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            staged.unlink(missing_ok=True)


def set_format(value):
    """Return the active preference and whether Waybar accepted the reload request."""
    if value not in FORMATS:
        raise ValueError(f"invalid clock format: {value!r}")
    existing = current_format()
    if existing == "custom" or existing == value:
        return existing, True

    _write_preference(value)
    try:
        _waybar("--reload")
    except (OSError, subprocess.SubprocessError):
        return value, False
    return value, True
