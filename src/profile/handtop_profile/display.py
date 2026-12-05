"""Read the internal display, stick count and LED paths for this device."""

import json
import os
import subprocess
from pathlib import Path
from threading import Lock

from . import _load_selected, _log_error
from .validate import _positive_int

_DEFAULT_OUTPUT = "DSI-1"
_DEFAULT_SIZE = (640, 480)
_fallback_lock = Lock()
_fallback_logged = False


def _log_fallback(message):
    global _fallback_logged
    with _fallback_lock:
        if _fallback_logged:
            return
        _fallback_logged = True
    _log_error(f"display: {message}")


def _profile():
    try:
        return _load_selected()
    except Exception as error:
        _log_fallback(f"profile unavailable: {error}")
        return None


def _profile_output(profile):
    name = profile.get("platform.display.internal_output") if profile is not None else None
    if name is None:
        _log_fallback(f"no internal output in the platform profile, using {_DEFAULT_OUTPUT}")
        return _DEFAULT_OUTPUT
    return name


def internal_output() -> str:
    """Return the internal output name, including the headless test override."""
    return os.environ.get("HANDTOP_INTERNAL_OUTPUT") or _profile_output(_profile())


def _read_outputs():
    try:
        result = subprocess.run(
            ["wlr-randr", "--json"], capture_output=True, check=True, timeout=5,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        return None


def _current_size(outputs, name):
    if not isinstance(outputs, list):
        return None
    for output in outputs:
        if not isinstance(output, dict) or output.get("name") != name:
            continue
        modes = output.get("modes")
        if not isinstance(modes, list):
            continue
        # A disabled output can still report its current mode.
        for mode in modes:
            if isinstance(mode, dict) and mode.get("current") is True:
                width, height = mode.get("width"), mode.get("height")
                if _positive_int(width) and _positive_int(height):
                    return width, height
    return None


def internal_size(outputs=None) -> tuple[int, int]:
    """Return the current mode in pixels, then the profile or legacy size."""
    override = os.environ.get("HANDTOP_INTERNAL_OUTPUT")
    profile = None if override else _profile()
    name = override or _profile_output(profile)
    size = _current_size(_read_outputs() if outputs is None else outputs, name)
    if size is not None:
        return size
    if override:
        profile = _profile()
    if profile is None:
        size = _DEFAULT_SIZE
    else:
        size = profile.get("display.width"), profile.get("display.height")
    _log_fallback(f"no current mode for {name}, using {size[0]}x{size[1]}")
    return size


def stick_count() -> int:
    """Return how many analog sticks the selected model has: 0, 1 (the left one) or 2. Without a
    profile: 2, the RG35XX H."""
    profile = _profile()
    return 2 if profile is None else profile.get("input.sticks")


def has_sticks() -> bool:
    """Return whether the selected model has analog sticks."""
    return stick_count() > 0


def led_path(function) -> str | None:
    """Find a sysfs LED with a function named by the platform profile."""
    profile = _profile()
    functions = profile.get("platform.leds", {}) if profile is not None else {}
    if not isinstance(function, str) or function not in functions.values():
        _log_fallback("LED function is absent from the platform profile")
        return None

    directory = Path(os.environ.get("HANDTOP_SYSFS_ROOT", "/sys")) / "class/leds"
    suffix = f":{function}"
    try:
        match = min((path for path in directory.iterdir() if path.name.endswith(suffix)), default=None)
    except (OSError, ValueError) as error:
        _log_fallback(f"cannot read {directory}: {error}")
        return None
    if match is None:
        _log_fallback(f"LED function {function!r} was not found in {directory}")
        return None
    return str(match)
