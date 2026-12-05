"""Draw the Debian and High contrast wallpapers in their theme's solid colour."""
import json

from PIL import Image

from wallpapers import REPO, save_variants


def main():
    for name in ("debian", "high-contrast"):
        folder = REPO / "src/theme/themes" / f"handtop-{name}"
        data = json.loads((folder / "theme.json").read_text(encoding="utf-8"))
        color = data["wallpaper"]["color"]
        save_variants(folder, lambda w, h: Image.new("RGB", (w, h), color))


if __name__ == "__main__":
    main()
