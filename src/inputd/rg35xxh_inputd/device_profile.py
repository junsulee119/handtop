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


@cache
def current():
    # Installed next to the input daemon's library. An earlier PYTHONPATH can supply a test copy.
    sys.path.append("/usr/local/lib/handtop-profile")
    try:
        from handtop_profile import display, load
    except ImportError:
        log.warning("device profile helper unavailable; using RG35XX H input defaults")
        return DeviceProfile(True, False, _fallback_output(), "/sys/class/leds/red:status")

    profile = load()
    if profile is None:  # The loader has logged the failure. No profile names an LED or lid.
        return DeviceProfile(True, False, _fallback_output(), None)
    return DeviceProfile(display.has_sticks(), profile.get("input.lid") is True,
                         display.internal_output(), display.led_path("status"))


def _fallback_output():
    return os.environ.get("HANDTOP_INTERNAL_OUTPUT") or "DSI-1"
