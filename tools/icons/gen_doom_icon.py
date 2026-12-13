"""Draw the Doom hub's dungeon doors. Run from the checkout with Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[2]


def door(style):
    image = Image.new("RGBA", (28, 28))
    d = ImageDraw.Draw(image)
    dark = "#191928"
    if style == "high-contrast":
        d.rounded_rectangle((2, 2, 25, 25), 4, "black", "white", width=2)
        d.polygon([(7, 21), (7, 10), (13, 5), (20, 10), (20, 21)], "#ffea00")
        d.rectangle((10, 13, 17, 21), "black")
    elif style == "debian":
        d.rounded_rectangle((3, 2, 24, 25), 5, "#a80030")
        d.rounded_rectangle((7, 6, 20, 23), 6, "#fff6ed")
        d.rectangle((7, 14, 20, 25), "#fff6ed")
        d.rectangle((10, 14, 17, 25), dark)
        d.rectangle((12, 9, 15, 11), "#a80030")
    else:
        stone, edge = ("#757999", "#babcd7") if style == "light" else ("#9b9bb7", "#eeedff")
        d.rectangle((2, 2, 25, 25), dark)
        for y in range(3, 24, 5):
            for x in (3, 19):
                d.rectangle((x, y, x + 5, min(y + 3, 24)), stone)
                d.line((x, y, x + 5, y), edge)
        for x in (9, 14):
            d.rectangle((x, 3, x + 4, 7), stone)
        d.polygon([(11, 3), (16, 3), (15, 9), (12, 9)], "#ffc557")
        d.polygon([(10, 23), (10, 13), (13, 10), (17, 13), (17, 23)], "#e84e3b")
        d.rectangle((12, 15, 15, 22), "#ffaf36")
        d.line((8, 23, 19, 23), "#ffdf86")
    return image.resize((56, 56), Image.Resampling.NEAREST)


if __name__ == "__main__":
    icons = ROOT / "overlay/usr/local/share/rg35xxh/icons"
    door("dark").save(icons / "app-doom.png", optimize=True)
    door("light").save(icons / "app-doom-light.png", optimize=True)
    for style in ("debian", "high-contrast"):
        door(style).save(ROOT / f"src/theme/themes/handtop-{style}/icons/apps/doom.png", optimize=True)
