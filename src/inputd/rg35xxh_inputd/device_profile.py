"""The device profile used for this session's input hardware and defaults."""

import logging
import os
import sys
from functools import cache
from typing import NamedTuple

log = logging.getLogger("rg35xxh-inputd")


class DeviceProfile(NamedTuple):
    has_sticks: bool
    has_lid: bool
    internal_output: str
    status_led: str | None
    sticks: int = 2     # 0, 1 (the left stick only) or 2


@cache
def current():
    # Installed next to the input daemon's library. An earlier PYTHONPATH can supply a test copy.
    sys.path.append("/usr/local/lib/handtop-profile")
    try:
        from handtop_profile import display, load
    except ImportError:
        log.warning("device profile helper unavailable; using RG35XX H input defaults")
        return DeviceProfile(True, False, _fallback_output(), "/sys/class/leds/red:status", 2)

    profile = load()
    if profile is None:  # The loader has logged the failure. No profile names an LED or lid.
        return DeviceProfile(True, False, _fallback_output(), None, 2)
    sticks = display.stick_count() if hasattr(display, "stick_count") else (2 if display.has_sticks() else 0)
    return DeviceProfile(sticks > 0, profile.get("input.lid") is True,
                         display.internal_output(), display.led_path("status"), sticks)


def _fallback_output():
    return os.environ.get("HANDTOP_INTERNAL_OUTPUT") or "DSI-1"
