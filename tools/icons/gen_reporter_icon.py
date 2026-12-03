"""Draw the Reporter's 56 px hicolor app icon on the usual 27 px art grid."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw

from gen_app_icons import EN, _tile


def reporter_icon():
    image = Image.new("RGBA", (EN, EN))
    pixels = ImageDraw.Draw(image)
    # The ink outline and light paper keep the speech bubble distinct on light and dark tiles.
    pixels.polygon([(5, 3), (21, 3), (23, 5), (23, 17), (21, 19), (11, 19),
                    (6, 23), (5, 23), (5, 19), (3, 17), (3, 5)], fill="#24272e")
    pixels.polygon([(5, 5), (21, 5), (21, 17), (10, 17), (7, 20), (7, 17), (5, 17)],
                   fill="#f3f4f6")
    pixels.line([(6, 16), (20, 16)], fill="#c6cbd4")
    pixels.rectangle((8, 8, 18, 9), fill="#24272e")
    pixels.rectangle((8, 12, 15, 13), fill="#24272e")
    return _tile(image)


if __name__ == "__main__":
    reporter_icon().save(Path(sys.argv[1]) / "handtop-report.png")
