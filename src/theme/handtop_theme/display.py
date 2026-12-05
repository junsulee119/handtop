"""The internal display size used to render a theme and its previews."""
import sys
from functools import cache

DEFAULT_SIZE = (640, 480)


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
