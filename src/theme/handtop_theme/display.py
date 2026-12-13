"""The internal display size used to render a theme and its previews."""
import os
import socket
import sys
from functools import cache

DEFAULT_SIZE = (640, 480)


def wallpaper_address():
    # Linux abstract sockets go away with their owner, even after a crash.
    display = os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
    return f"\0handtop-wallpaper-{os.getuid()}-{display}"


def refresh_wallpaper():
    """Wake the session's wallpaper helper. A full socket already has a refresh pending."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.sendto(b"refresh", wallpaper_address())
    except BlockingIOError:
        pass
    except OSError:
        return False
    return True


@cache
def screen_size():
    """Take one size per invocation so the renderer and its stamp use the same mode."""
    sys.path.append("/usr/local/lib/handtop-profile")
    try:
        from handtop_profile.display import internal_size
    except ImportError:
        print("rg35xxh-theme: display helper unavailable, using 640x480", file=sys.stderr)
        return DEFAULT_SIZE
    return internal_size()
