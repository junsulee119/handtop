"""Device capabilities used by Controls."""
import logging
import sys

sys.path.append("/usr/local/lib/handtop-profile")


def capabilities():
    """Return (stick count: 0, 1 = the left one, or 2; has a lid) once when the window is built."""
    try:
        from handtop_profile import load
        from handtop_profile import display
    except ImportError:
        logging.getLogger(__name__).warning("Controls: profile helper unavailable; using RG35XX H controls")
        return 2, False

    profile = load()
    if profile is None:
        return 2, False
    return display.stick_count(), profile.get("input.lid", False)


def initial_size():
    """(width, height) for a new main window: the internal screen less the taskbar. labwc maximizes
    normal windows only after they map, so without this the window shows at its small natural size
    first. 640x440 on the RG35XX H, the size these apps always opened at."""
    try:
        from gi.repository import Gdk
        if "/usr/local/lib/handtop-profile" not in sys.path:
            sys.path.append("/usr/local/lib/handtop-profile")
        from handtop_profile.display import internal_output
        name = internal_output()
        display = Gdk.Display.get_default()
        screen = display.get_default_screen()
        for i in range(display.get_n_monitors()):
            if screen.get_monitor_plug_name(i) == name:
                geometry = display.get_monitor(i).get_geometry()
                return geometry.width, max(1, geometry.height - 40)
    except Exception:  # noqa: BLE001 - a window size is never worth failing to open the app
        pass
    return 640, 440
