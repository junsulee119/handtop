"""The Reporter's app icon for Handtop dark and light (pixel art, nearest-neighbour): a yellow light
bulb with a dark "!" (a problem or an idea), a grey screw base and a 1 px dark outline, which holds on
the dark and the light drawer alike, so both files are the same drawing.

  app-reporter[-light].png   app drawer, 56x56 (27x27 art x2 + 1 px margin)

The other built-in themes draw their own (tools/themes/gen_*.py; Grayscale greys this one).

The Reporter's start screen uses two larger drawings in the same style, 27x27 art x4 = 108x108,
shipped with the app (src/report/handtop_report/icons/):

  problem.png   Report a problem: a red warning triangle with the same dark "!"
  idea.png      Suggest a feature: the app icon's bulb without the "!" (an idea, not an alert)

Usage: python3 gen_reporter_icon.py <icon folder> [<card icon folder>]
       (overlay/usr/local/share/rg35xxh/icons, src/report/handtop_report/icons)"""
import sys

from PIL import Image

EN = 27
YEL, YEL_HI, YEL_SH = (255, 206, 64), (255, 236, 150), (226, 160, 30)
METAL, METAL_D, INK, WHITE = (176, 184, 196), (120, 128, 142), (30, 36, 48), (255, 255, 255)
RED, RED_HI, RED_SH = (224, 72, 64), (240, 120, 108), (184, 48, 44)   # Update's "failed" red

def grid(mark=True):
    g = {}
    cx, cy, r = 13, 10, 9.3
    for y in range(EN):
        for x in range(EN):
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if d <= r and y <= 17:
                g[(x, y)] = "Y"
    # neck: narrows from the glass to the screw base
    for y, (x0, x1) in {17: (7, 19), 18: (8, 18), 19: (9, 17)}.items():
        for x in range(x0, x1 + 1):
            g[(x, y)] = "Y"
    # shading: lower right darker, upper left highlight
    for (x, y), c in list(g.items()):
        if c == "Y" and (x - cx) + (y - cy) > 8:
            g[(x, y)] = "S"
    for (x, y) in ((7, 5), (6, 6), (6, 7), (7, 6), (8, 4), (9, 4)):
        g[(x, y)] = "H"
    # screw base: three metal rows with dark grooves, then the tip
    for i, y in enumerate(range(20, 25)):
        for x in range(9, 18):
            g[(x, y)] = "D" if i % 2 else "M"
    for x in range(11, 16):
        g[(x, 25)] = "D"
    if not mark:
        return g
    # the "!": a bar and a dot, in ink, in the middle of the glass
    for y in range(4, 12):
        for x in (12, 13, 14):
            g[(x, y)] = "K"
    for y in (14, 15):
        for x in (12, 13, 14):
            g[(x, y)] = "K"
    return g

def warning_grid():
    """A red warning triangle, apex up, with the bulb's "!" in ink."""
    g = {}
    for y in range(2, 25):
        half = (y - 2) * 12.0 / 22                       # 0 at the apex, 12 at the base
        for x in range(EN):
            if abs(x - 13) <= half + 0.3:
                g[(x, y)] = "R"
    for (x, y), c in list(g.items()):                    # shade the right side, light the left edge
        if x - 13 > (y - 2) * 12.0 / 22 - 3:
            g[(x, y)] = "s"
        elif 13 - x > (y - 2) * 12.0 / 22 - 1.5 and y > 6:
            g[(x, y)] = "h"
    for y in range(9, 18):
        for x in (12, 13, 14):
            g[(x, y)] = "K"
    for y in (20, 21):
        for x in (12, 13, 14):
            g[(x, y)] = "K"
    return g


COLORS = dict(Y=YEL, S=YEL_SH, H=YEL_HI, M=METAL, D=METAL_D, K=INK, R=RED, s=RED_SH, h=RED_HI)


def art(g):
    """27x27 pixels from a grid, with a 1 px ink outline around the whole drawing so it holds on light
    and dark backgrounds."""
    im = Image.new("RGBA", (EN, EN), (0, 0, 0, 0))
    for (x, y), c in g.items():
        im.putpixel((x, y), COLORS[c] + (255,))
    src = im.copy()
    for y in range(EN):
        for x in range(EN):
            if src.getpixel((x, y))[3]:
                continue
            if any(0 <= x + dx < EN and 0 <= y + dy < EN and src.getpixel((x + dx, y + dy))[3]
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                im.putpixel((x, y), INK + (255,))
    return im


def reporter_icon():
    out = Image.new("RGBA", (56, 56), (0, 0, 0, 0))
    out.paste(art(grid()).resize((EN * 2, EN * 2), Image.NEAREST), (1, 1))
    return out


def card_icon(g):
    return art(g).resize((EN * 4, EN * 4), Image.NEAREST)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    icon = reporter_icon()
    for sfx in ("", "-light"):
        icon.save(f"{out}/app-reporter{sfx}.png", optimize=True)
    if len(sys.argv) > 2:
        card_icon(warning_grid()).save(f"{sys.argv[2]}/problem.png", optimize=True)
        card_icon(grid(mark=False)).save(f"{sys.argv[2]}/idea.png", optimize=True)
