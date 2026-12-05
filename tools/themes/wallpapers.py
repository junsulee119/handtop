"""Screen sizes for the wallpaper and boot-screen generators."""
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src/theme"))
from handtop_theme.schema import wallpaper_file  # noqa: E402

LEGACY_SIZE = (640, 480)


def screen_sizes():
    # Keep the legacy canvas and the wide layout even before a wide model profile ships.
    sizes = {LEGACY_SIZE, (720, 480)}
    for path in (REPO / "ports/profiles/models").glob("*.toml"):
        with path.open("rb") as f:
            display = tomllib.load(f)["display"]
        sizes.add((display["width"], display["height"]))
    return [LEGACY_SIZE, *sorted(sizes - {LEGACY_SIZE})]


def save_variants(theme_dir, draw):
    for size in screen_sizes()[1:]:
        path = Path(theme_dir) / wallpaper_file(size)
        path.parent.mkdir(parents=True, exist_ok=True)
        draw(*size).save(path, optimize=True)
