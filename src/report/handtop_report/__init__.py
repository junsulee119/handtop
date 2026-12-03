"""Handtop's public issue reporter."""

import importlib
import sys
from pathlib import Path

_PROFILE_LIBRARY = "/usr/local/lib/handtop-profile"


def _profile_tools():
    # The profile reader is shipped in its own package, outside Python's default search path.
    if _PROFILE_LIBRARY not in sys.path and Path(_PROFILE_LIBRARY).is_dir():
        sys.path.append(_PROFILE_LIBRARY)
    try:
        return importlib.import_module("handtop_profile")
    except ImportError:
        return None
