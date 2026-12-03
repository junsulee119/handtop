"""Device capabilities used by Controls."""
import logging
import sys

sys.path.append("/usr/local/lib/handtop-profile")


def capabilities():
    """Return (has sticks, has a lid) once when the window is built."""
    try:
        from handtop_profile import load
        from handtop_profile.display import has_sticks
    except ImportError:
        logging.getLogger(__name__).warning("Controls: profile helper unavailable; using RG35XX H controls")
        return True, False

    profile = load()
    if profile is None:
        return True, False
    return has_sticks(), profile.get("input.lid", False)
