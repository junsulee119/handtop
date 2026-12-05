"""The Christmas Eve theme: a snowy village under the moon. Night blue with warm cream text and
four Christmas colours used sparingly: candle gold (the accent), holly red (the Apps button, the
power menu's chosen tile), fir green (the active title bar) and moonlit snow. Icons are cream
outlines with round ends and one gold (or red) detail, with a few Christmas touches: Apps is a
gift box, the taskbar's power button a candle, Theme a bauble, Reporter a string-light bulb,
Archives a wrapped present. The pointer is a red arrow; links get a red mitten; busy is a candy
cane. Nunito (OFL 1.1) for text, the system's Noto Sans Mono in the terminal. theme.json switches
on the snow effect ("effects": ["snow"], src/seasonal), so snow falls whenever it is applied.

Drawing helpers from gen_glass.py (V: anti-aliased shapes, round ends); images External
Controller enlarges with hard pixel scaling (input modes, battery, USB targets) are pixel-exact.
Every drawing is centred in its image. fonts/ is kept as it is (Nunito and its LICENSE.txt).

Usage: python3 tools/themes/gen_christmas.py [theme folder]   (src/theme/themes/handtop-christmas)
Needs Pillow."""
import json
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFilter

from wallpapers import save_variants

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_glass import V, centred, centred_in  # noqa: E402  (drawing helpers only)

NIGHT = (19, 26, 44)          # bg
PANEL = (14, 20, 36)          # taskbar
SURFACE = (27, 36, 64)
SURFACE_HI = (39, 49, 79)
LINE = (58, 70, 112)
CREAM = (243, 234, 216)
DIM = (155, 165, 189)
GOLD = (242, 181, 74)
GOLD_HI = (245, 196, 106)
RED = (184, 53, 44)           # holly red: Apps button, chosen power tile
RED_LIGHT = (224, 87, 74)     # red details on dark
FIR = (31, 74, 64)            # active title bar
GREEN = (124, 196, 154)
SNOW = (226, 233, 245)
HEX = lambda c, a=None: "#%02x%02x%02x" % c + ("%02x" % a if a is not None else "")  # noqa: E731

# ---- pixel-exact helper ---------------------------------------------------------------------------------
COL = {"C": CREAM, "G": GOLD, "R": RED_LIGHT, "D": DIM, "N": NIGHT}


def grid(rows, w=None, h=None):
    gw, gh = len(rows[0]), len(rows)
    assert all(len(r) == gw for r in rows), rows
    out = Image.new("RGBA", (w or gw, h or gh), (0, 0, 0, 0))
    ox, oy = ((w or gw) - gw) // 2, ((h or gh) - gh) // 2
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch in COL:
                out.putpixel((ox + x, oy + y), COL[ch] + (255,))
    return out


def rim(img, colour, r=1):
    """A rim of colour r px wide around the drawing, under it, so cream lines keep their edge on
    light hover tiles and on the red Apps button."""
    a = img.split()[3].filter(ImageFilter.MaxFilter(2 * r + 1))
    out = Image.new("RGBA", img.size, colour + (0,))
    out.putalpha(a)
    out.alpha_composite(img)
    return out


# ---- taskbar ----------------------------------------------------------------------------------------------
def panel_apps():
    """A gift box: cream box and lid, a gold ribbon and bow (on the red Apps button)."""
    return grid(["................",
                 "....GG....GG....",
                 ".....GG..GG.....",
                 "......GGGG......",
                 ".CCCCCCGGCCCCCC.",
                 ".CCCCCCGGCCCCCC.",
                 ".CCCCCCGGCCCCCC.",
                 "................",
                 "..CCCCCGGCCCCC..",
                 "..CCCCCGGCCCCC..",
                 "..CCCCCGGCCCCC..",
                 "..CCCCCGGCCCCC..",
                 "..CCCCCGGCCCCC..",
                 "..CCCCCGGCCCCC..",
                 "................",
                 "................"])


def panel_power():
    """A candle: a cream candle with a drip and a gold flame (the power button)."""
    v = V(24, 24)
    v.rrect(8.5, 10, 15.5, 21, 1, fill=CREAM)
    v.rrect(6, 20.5, 18, 22.5, 1, fill=DIM)                        # holder
    v.line([(12, 9.6), (12, 8)], 1.2, PANEL)                       # wick
    flame = [(12, 1.6), (14.6, 5.6), (13.6, 8.0), (12, 8.6), (10.4, 8.0), (9.4, 5.6)]
    v.poly(flame, GOLD)
    v.poly([(12, 4.6), (13.0, 6.6), (12, 7.8), (11.0, 6.6)], (255, 236, 190))
    v.rrect(13.2, 10, 14.6, 13.5, 0.7, fill=(255, 250, 238))       # a drip highlight
    return centred(v.final())


HANDHELD = [
    "CCCCCCCCCCCCCCCCCCC",
    "C.................C",
    "C.....CCCCCCC.....C",
    "C..C..C.....C..G..C",
    "C.CCC.C.....C.G.G.C",
    "C..C..C.....C..G..C",
    "C.....CCCCCCC.....C",
    "C.................C",
    "CCCCCCCCCCCCCCCCCCC",
]
MOUSE = ["..CCCCC..", ".C..G..C.", "C...G...C", "C...G...C", "CCCCCCCCC"] + ["C.......C"] * 7 + \
        [".C.....C.", "..CCCCC.."]
BT = ["..C..", "..CC.", "C.C.C", ".CCC.", "..C..", ".CCC.", "C.C.C", "..CC.", "..C.."]
PLUG = [".C.C.", "CCCCC", "CCCCC", ".CCC.", "..C..", "..C..", "..C.."]


def inputmode(mode):
    if mode == "desktop":
        return grid(MOUSE, 23, 23)
    if mode == "gamepad":
        return grid(HANDHELD, 23, 23)
    badge = [r.replace("C", "G") for r in BT] if mode == "bt" else PLUG
    pad = [r.center(19, ".") for r in badge]
    return grid(pad + ["." * 19] * 2 + HANDHELD, 23, 23)


def battery(n, charging=False, low=False, saver=False):
    """A rounded cream frame with five bars: red when low, hollow in Battery saver, a gold bolt
    while charging."""
    rows = [".CCCCCCCCCCCCCCCC...", "C................C..", "C................CC.",
            "C................CC.", "C................CC.", "C................CC.",
            "C................CC.", "C................CC.", "C................CC.",
            "C................C..", ".CCCCCCCCCCCCCCCC..."]
    rows = [list(r) for r in rows]
    seg = "R" if low else "C"
    for i in range(n):
        x0 = 2 + i * 3
        for y in range(2, 9):
            for x in (x0, x0 + 1):
                hollow = saver and 2 < y < 8 and x == x0 + 1
                rows[y][x] = "." if hollow else seg
    if charging:
        bolt = ["...GG", "..GG.", ".GGGG", "..GG.", ".GG..", "GG..."]
        for j, r in enumerate(bolt):
            for i, ch in enumerate(r):
                if ch == "G":
                    rows[2 + j][7 + i] = "G"
    return grid(["".join(r) for r in rows])


# ---- tray ---------------------------------------------------------------------------------------------------
def wifi(name):
    """Three cream arcs and a dot; a gold padlock when secure; a red cross with no connection."""
    v = V(23, 23)
    secure = name.endswith("-secure")
    base = name[:-7] if secure else name
    lit = 0
    if base.startswith("nm-signal-"):
        lit = {"00": 0, "25": 1, "50": 2, "75": 3, "100": 3}[base.split("-")[2]]
    elif base.startswith("nm-stage"):
        lit = int(base[-2:]) % 4
    cx, cy = 11.5, 18
    if base.startswith("nm-device-wired"):
        v.rrect(3, 4, 20, 14, 2, outline=CREAM, width=1.8)
        v.rrect(10, 14, 13, 17, 0, fill=CREAM)
        v.rrect(5, 17, 18, 19, 1, fill=CREAM)
    else:
        v.ellipse(cx - 1.8, cy - 1.8, cx + 1.8, cy + 1.8, fill=CREAM if base != "nm-no-connection" else DIM)
        for i in range(3):
            r = 5 + 4.5 * i
            on = i < lit and base != "nm-no-connection"
            v.arc(cx, cy, r, 225, 315, 2, CREAM if on else LINE)
        if base == "nm-no-connection":
            v.line([(16, 3), (20, 7)], 2, RED_LIGHT)
            v.line([(20, 3), (16, 7)], 2, RED_LIGHT)
    img = v.final() if secure else centred(v.final())
    if secure:
        lk = V(23, 23)
        lk.arc(18.5, 4.5, 2, 180, 360, 1.3, GOLD)
        lk.rrect(15.8, 4.5, 21.2, 8.8, 1, fill=GOLD)
        img.alpha_composite(lk.final())
    return img


def bluetooth(state):
    v = V(23, 23)
    c = DIM if state == "blueman-disabled" else CREAM
    h, cx, cy = 15, 11.5, 11.5
    q = h / 4
    v.line([(cx - q, cy - q), (cx + q, cy + q), (cx, cy + h / 2), (cx, cy - h / 2), (cx + q, cy - q),
            (cx - q, cy + q)], 1.9, c)
    img = centred(v.final())
    if state == "blueman-active":
        d = V(23, 23)
        d.ellipse(16.5, 16.5, 21.5, 21.5, fill=GOLD)
        img.alpha_composite(d.final())
    return img


def update_badge(failed=False):
    """The Update app's badge: a cream tray with a gold arrow (ready), or a red disc with a cream "!"
    (the last update failed)."""
    v = V(23, 23)
    v.line([(3.5, 13), (3.5, 19.5), (19.5, 19.5), (19.5, 13)], 2, CREAM)
    if failed:
        v.ellipse(6.5, 1.5, 16.5, 11.5, fill=RED_LIGHT)
        v.line([(11.5, 3.8), (11.5, 7.2)], 1.8, CREAM)
        v.ellipse(10.6, 8.4, 12.4, 10.2, fill=CREAM)
    else:
        v.line([(11.5, 2.5), (11.5, 12)], 2.4, GOLD)
        v.line([(7.5, 9), (11.5, 13.5), (15.5, 9)], 2.4, GOLD)
    return v.final()


def usbtarget(t):
    if t == "pc":
        rows = [".CCCCCCCCCCCCCCCCC.", "C.................C"] + ["C.................C"] * 7 + \
               ["C...............G.C", ".CCCCCCCCCCCCCCCCC.", "........C.C........", "......CCCCCCC......",
                "...................", ".CCCCCCCCCCCCCCCCC.", "C.C.C.C.C.C.C.C.C.C", ".CCCCCCCCCCCCCCCCC."]
    else:
        rows = [".CCCCCCCCCCCCCCCCCCC.", "C...................C"] + ["C...................C"] * 6 + \
               [".CCCCCCCCCCCCCCCCCCC.", ".....CC.......CC.....", ".....................",
                "....CCCCCCCCCCCCC....", "...C.............C...", "...C..CCC...GG...C...",
                "...C...C....GG...C...", "...C.............C...", "....CCCCCCCCCCCCC...."]
    return grid(rows, 23, 23)


# ---- app icons: cream outlines with round ends and one gold or red detail ---------------------------------------
def app_glyph(name, w=3.0):
    v = V(56, 56)
    C, G = CREAM, GOLD
    if name == "theme":                                            # a bauble on its hook
        v.ellipse(10, 16, 46, 52, outline=C, width=w)
        v.line([(12.5, 30), (18, 35), (23, 30), (28, 35), (33, 30), (38, 35), (43.5, 30)], w * 0.8, G)
        v.rrect(22, 10, 34, 17, 2, fill=G)
        v.arc(28, 7, 3.5, 180, 360, w * 0.7, C)
    elif name == "external-controller":                            # a pad: D-pad and two buttons
        v.rrect(5, 16, 51, 42, 12, outline=C, width=w)
        v.line([(13, 29), (24, 29)], w, C)
        v.line([(18.5, 23.5), (18.5, 34.5)], w, C)
        v.ellipse(33, 21, 39, 27, fill=G)
        v.ellipse(39, 29, 45, 35, fill=C)
    elif name == "display":                                        # a screen with a star on it
        v.rrect(8, 10, 48, 38, 3, outline=C, width=w)
        v.line([(28, 38), (28, 45)], w, C)
        v.line([(18, 46), (38, 46)], w, C)
        star(v, 28, 24, 8, G)
    elif name == "enable-ssh":                                     # a shell with a gold key
        v.rrect(5, 12, 37, 40, 3, outline=C, width=w)
        v.line([(11, 21), (17, 26), (11, 31)], w, C)
        v.line([(20, 32), (27, 32)], w, C)
        v.ellipse(36, 29, 46, 39, outline=G, width=w * 0.9)
        v.line([(44, 37), (52, 45)], w * 0.9, G)
        v.line([(48.5, 41.5), (46, 44)], w * 0.9, G)
    elif name == "controls":                                       # D-pad and a button over two sliders
        v.line([(9, 16), (23, 16)], w, C)
        v.line([(16, 9), (16, 23)], w, C)
        v.ellipse(34, 10, 46, 22, outline=C, width=w)
        v.line([(8, 34), (48, 34)], w, C)
        v.ellipse(13, 29.5, 22, 38.5, fill=G)
        v.line([(8, 45), (48, 45)], w, C)
        v.ellipse(32, 40.5, 41, 49.5, fill=C)
    elif name == "recenter-sticks":                                # a stick's ring around a gold snowflake
        v.ellipse(10, 10, 46, 46, outline=C, width=w)
        for a in range(0, 360, 60):
            x, y = 28 + 9 * math.cos(math.radians(a)), 28 + 9 * math.sin(math.radians(a))
            v.line([(28, 28), (x, y)], w * 0.75, G)
    elif name == "videos":                                         # a screen with a gold play
        v.rrect(7, 12, 49, 44, 4, outline=C, width=w)
        v.poly([(23, 20), (23, 36), (37, 28)], G)
    elif name == "music":                                          # two notes on one beam
        v.ellipse(10, 34, 22, 44, fill=C)
        v.ellipse(30, 30, 42, 40, fill=G)
        v.line([(20.5, 39), (20.5, 14)], w, C)
        v.line([(40.5, 35), (40.5, 10)], w, C)
        v.poly([(19, 12), (42, 8), (42, 15), (19, 19)], C)
    elif name == "update":                                         # a gold arrow down into a tray
        v.line([(10, 31), (10, 46), (46, 46), (46, 31)], w, C)
        v.line([(28, 8), (28, 33)], w * 1.2, G)
        v.line([(19, 25), (28, 35), (37, 25)], w * 1.2, G)
    elif name == "reporter":                                       # a string-light bulb with a "!"
        v.arc(28, 25, 13, 130, 410, w, C)
        v.line([(19.5, 34.5), (22.5, 39.5), (33.5, 39.5), (36.5, 34.5)], w, C)
        v.rrect(21.5, 40, 34.5, 48, 2, fill=G)
        v.line([(28, 16.5), (28, 26.5)], w * 1.1, G)
        v.ellipse(26.2, 30, 29.8, 33.6, fill=G)
    elif name == "foot":                                           # a terminal
        v.rrect(8, 11, 48, 45, 4, outline=C, width=w)
        v.line([(15, 21), (22, 28), (15, 35)], w, C)
        v.line([(26, 36), (37, 36)], w, G)
    elif name == "thunar":                                         # a folder with a gold tab
        v.line([(9, 18), (9, 44), (47, 44), (47, 20), (26, 20), (22, 15), (12, 15), (9, 18)], w, C)
        v.line([(12, 15), (22, 15), (26, 20)], w, G)
    elif name == "mousepad":                                       # a page of text
        v.rrect(13, 9, 43, 47, 3, outline=C, width=w)
        for y in (19, 26, 33):
            v.line([(19, y), (37, y)], w * 0.8, C)
        v.line([(19, 40), (30, 40)], w * 0.8, G)
    elif name == "chromium":                                       # a globe
        v.ellipse(9, 9, 47, 47, outline=C, width=w)
        v.ellipse(19, 9, 37, 47, outline=C, width=w * 0.8)
        v.line([(10, 28), (46, 28)], w * 0.8, C)
        v.arc(28, 6, 22, 60, 120, w * 0.8, G, caps=False)
    elif name == "htop":                                           # bars, the tallest gold
        for i, h in enumerate((14, 24, 18, 30)):
            v.rrect(10 + i * 10, 46 - h, 17 + i * 10, 46, 2, fill=G if i == 3 else C)
    elif name == "micro":                                          # </>
        v.line([(21, 16), (10, 28), (21, 40)], w, C)
        v.line([(35, 16), (46, 28), (35, 40)], w, C)
        v.line([(32, 12), (24, 44)], w, G)
    elif name == "qpdfview":                                       # a document with a gold band
        v.line([(13, 8), (33, 8), (43, 18), (43, 48), (13, 48), (13, 8)], w, C)
        v.line([(33, 8), (33, 18), (43, 18)], w * 0.8, C)
        v.rrect(13, 27, 43, 36, 0, fill=G)
    elif name == "xarchiver":                                      # a wrapped present
        v.rrect(9, 24, 47, 47, 2, outline=C, width=w)
        v.rrect(7, 17, 49, 24, 2, outline=C, width=w)
        v.line([(28, 17), (28, 47)], w * 1.1, G)                    # gold ribbon and bow (red would vanish
        v.line([(28, 17), (20, 10), (16, 14), (28, 17), (36, 10), (40, 14), (28, 17)], w * 0.8, G)   # on the red hover)
    elif name == "blueman":
        h, cx, cy = 34, 26, 28
        q = h / 4
        v.line([(cx - q, cy - q), (cx + q, cy + q), (cx, cy + h / 2), (cx, cy - h / 2), (cx + q, cy - q),
                (cx - q, cy + q)], w, C)
        v.ellipse(38, 36, 46, 44, fill=G)
    elif name == "ristretto":                                      # a picture: moon over a snowy hill
        v.rrect(8, 12, 48, 44, 3, outline=C, width=w)
        v.ellipse(33, 17, 42, 26, fill=G)
        v.poly([(10.5, 42), (22, 29), (34, 42)], C)
        v.poly([(24, 42), (34, 33), (45.5, 42)], C)
    return v.final()


def star(v, cx, cy, r, c):
    pts = []
    for i in range(10):
        rr = r if i % 2 == 0 else r * 0.45
        a = math.radians(-90 + i * 36)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    v.poly(pts, c)


def app(name):
    return rim(centred_in(app_glyph(name), (0, 0, 56, 56)), NIGHT, 2)


def app_small(name, size):
    """22 / 20 px: heavier lines, cropped to the drawing, centred."""
    g = app_glyph(name, w=4.4)
    b = g.split()[3].point(lambda v: 255 if v > 24 else 0).getbbox()
    g = g.crop(b)
    k = (size - 4) / max(g.width, g.height)
    g = g.resize((max(1, round(g.width * k)), max(1, round(g.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(g, ((size - g.width) // 2, (size - g.height) // 2))
    return out


# ---- power menu (72 px): cream with a gold detail; chosen (red tile): cream and pale gold ----------------
def power(action, focus):
    v = V(72, 72)
    c = CREAM
    g = (255, 226, 160) if focus else GOLD
    w = 4
    if action == "sleep":                                          # a crescent moon and a star
        S = 72 * 4
        m = Image.new("L", (S, S), 0)
        dm = ImageDraw.Draw(m)
        dm.ellipse((14 * 4, 16 * 4, 54 * 4, 56 * 4), fill=255)
        dm.ellipse((26 * 4, 8 * 4, 62 * 4, 44 * 4), fill=0)
        layer = Image.new("RGBA", (S, S), c + (255,))
        layer.putalpha(m.resize((72 * 4, 72 * 4)))
        big = Image.new("RGBA", v.im.size, (0, 0, 0, 0))
        big.alpha_composite(layer.resize(v.im.size, Image.LANCZOS))
        v.im.alpha_composite(big)
        star(v, 54, 18, 7, g)
    elif action == "reboot":                                       # a ring ending in an arrowhead
        cx, cy, rr = 36, 38, 19
        v.arc(cx, cy, rr, -20, 270, w, c)
        v.poly([(cx, cy - rr - 8), (cx, cy - rr + 8), (cx + 13, cy - rr)], g)
    elif action == "logout":                                       # a door with a gold arrow out
        v.line([(34, 14), (16, 14), (16, 58), (34, 58)], w, c)
        v.line([(28, 36), (54, 36)], w, g)
        v.line([(46, 27), (55, 36), (46, 45)], w, g)
    elif action == "shutdown":
        v.arc(36, 38, 19, -55, 235, w, c)
        v.line([(36, 12), (36, 34)], w, g)
    elif action == "saver":                                        # a battery holding a snowflake
        v.rrect(10, 22, 56, 50, 5, outline=c, width=w)
        v.rrect(56, 30, 61, 42, 2, fill=c)
        for a in range(0, 360, 60):
            x, y = 33 + 8 * math.cos(math.radians(a)), 36 + 8 * math.sin(math.radians(a))
            v.line([(33, 36), (x, y)], 2.6, g)
    return centred(v.final())


# ---- pointer: 48 px (2x of 24) ----------------------------------------------------------------------------------
ARROW = [(4, 3), (4, 35), (13, 27), (19, 40), (25, 37.5), (19, 25), (31, 25)]


def pointer(shape):
    v = V(48, 48)
    if shape in ("arrow", "progress"):                             # a holly-red arrow with a cream edge
        v.line(ARROW + [ARROW[0]], 4, CREAM, joint="curve")
        v.poly(ARROW, RED)
        img = v.final()
        if shape == "progress":
            img.alpha_composite(candy_cane(26, 22, 0.55))
        return img
    if shape == "hand":                                            # a red mitten with a cream cuff
        v.line([(16, 4), (24, 4)], 1, CREAM)
        mit = [(14, 9), (18, 3), (24, 4), (27, 12), (28, 22), (34, 18), (38, 21), (33, 32), (30, 37),
               (14, 37), (11, 26), (11, 16)]
        v.line(mit + [mit[0]], 4, CREAM, joint="curve")
        v.poly(mit, RED)
        v.rrect(11, 35, 32, 44, 3, fill=CREAM)
        v.line([(14, 38.5), (29, 38.5)], 1.2, DIM)
        return v.final()
    if shape == "text":
        for c, w in ((NIGHT, 5.5), (CREAM, 2.6)):
            v.line([(13, 6), (23, 6)], w, c)
            v.line([(18, 6), (18, 34)], w, c)
            v.line([(13, 34), (23, 34)], w, c)
        return v.final()
    if shape == "busy":
        img = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
        img.alpha_composite(candy_cane(6, 2, 1.0))
        return img


def candy_cane(x, y, k):
    """A candy cane, red and white stripes, at (x, y) scaled by k (1.0: 36 px tall)."""
    S = 8
    w, h = 48, 48
    m = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(m)
    sw = 6 * k * S
    pts = [(x + 10 * k, y + 38 * k)]                               # shaft and hook (centre line)
    pts += [(x + 10 * k, y + 14 * k)]
    for a in range(180, 361, 15):
        pts.append((x + 18 * k + 8 * k * math.cos(math.radians(a)), y + 14 * k + 8 * k * math.sin(math.radians(a))))
    pts.append((x + 26 * k, y + 19 * k))
    P = [(px * S, py * S) for px, py in pts]
    d.line(P, fill=255, width=round(sw), joint="curve")
    for px, py in (P[0], P[-1]):
        d.ellipse((px - sw / 2, py - sw / 2, px + sw / 2, py + sw / 2), fill=255)
    # stripes: diagonal bands across the mask
    stripes = Image.new("L", (w * S, h * S), 0)
    ds = ImageDraw.Draw(stripes)
    step = 7 * k * S
    for i in range(-20, 40):
        x0 = i * step
        ds.polygon([(x0, 0), (x0 + step / 2, 0), (x0 + step / 2 - h * S, h * S), (x0 - h * S, h * S)], fill=255)
    edge = m.filter(ImageFilter.MaxFilter(2 * round(1.5 * S) + 1))
    out = Image.new("RGBA", (w * S, h * S), NIGHT + (0,))
    out.putalpha(edge.point(lambda v: v * 0.85))                  # a dark edge so it reads on white
    white = Image.new("RGBA", (w * S, h * S), (255, 250, 242, 255))
    white.putalpha(m)
    out.alpha_composite(white)
    red = Image.new("RGBA", (w * S, h * S), RED_LIGHT + (255,))
    from PIL import ImageChops
    red.putalpha(ImageChops.multiply(m, stripes))
    out.alpha_composite(red)
    return out.resize((w, h), Image.LANCZOS)


HOTSPOTS = {"arrow": [4, 3], "hand": [18, 4], "text": [18, 20], "busy": [16, 20], "progress": [4, 3]}


# ---- wallpaper: a snowy village under the moon ---------------------------------------------------------------
SKY = [(0.0, (10, 15, 30)), (0.55, (24, 34, 62)), (0.78, (44, 58, 96))]
WINDOW = (245, 186, 80)
MOON = (244, 236, 214)


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _sky(t):
    for (t0, c0), (t1, c1) in zip(SKY, SKY[1:]):
        if t <= t1:
            return _lerp(c0, c1, (t - t0) / (t1 - t0))
    return SKY[-1][1]


def _hill(w, base, amp, waves, seed):
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, 6.28) for _ in waves]
    return [(x, base - sum(a * math.sin(x / wl + p) for (a, wl), p in zip(waves, ph)) * amp)
            for x in range(0, w + 1, 2)]


def wallpaper(W=960, H=720, S=3):
    """Night sky with stars and a glowing moon (kept below the sleigh's path, top 13 %), a village
    of lit windows and a church on the middle hill with a lit Christmas tree in front and smoke from
    some chimneys, snowy firs at both sides, a trodden path through bluish night snow (dark enough
    that the white snow pile on the taskbar edge shows) and a few moonlight sparkles."""
    w, h = W * S, H * S
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        d.line([(0, y), (w, y)], _sky(y / h))
    rnd = random.Random(1225)
    U = min(W, H) / 480 * S                                        # one design pixel at this size
    mx, my, mr = 0.80 * w, 0.27 * h, 0.045 * min(W, H) * S
    for _ in range(int(W * H / 1400)):
        x, y = rnd.uniform(0, w), (rnd.random() ** 1.6) * h * 0.62
        if math.hypot(x - mx, y - my) < mr * 3:
            continue
        b = rnd.randint(120, 235)
        r = U * (0.5 if rnd.random() < 0.8 else 0.9)
        d.ellipse([x - r, y - r, x + r, y + r], (b, b, min(255, b + 15)))
    for _ in range(5):                                             # a few twinkling stars
        x, y = rnd.uniform(0.05, 0.65) * w, rnd.uniform(0.2, 0.45) * h
        L = U * rnd.uniform(2.5, 4)
        d.line([(x - L, y), (x + L, y)], (230, 230, 245), max(1, round(U / 2)))
        d.line([(x, y - L), (x, y + L)], (230, 230, 245), max(1, round(U / 2)))
    glow = Image.new("L", (w, h))
    ImageDraw.Draw(glow).ellipse([mx - mr * 3.2, my - mr * 3.2, mx + mr * 3.2, my + mr * 3.2], 70)
    glow = glow.filter(ImageFilter.GaussianBlur(mr * 1.6))
    img = Image.composite(Image.new("RGB", (w, h), (120, 140, 190)), img, glow)
    d = ImageDraw.Draw(img)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], MOON)
    for cx, cy, cr in ((0.3, -0.2, 0.22), (-0.35, 0.25, 0.16), (0.1, 0.45, 0.12)):   # craters
        d.ellipse([mx + (cx - cr) * mr, my + (cy - cr) * mr, mx + (cx + cr) * mr, my + (cy + cr) * mr],
                  (228, 219, 196))
    far = _hill(w, h * 0.70, h * 0.035, [(1, w / 7), (0.5, w / 3)], 3)
    d.polygon(far + [(w, h), (0, h)], (36, 50, 88))
    mid = _hill(w, h * 0.78, h * 0.03, [(1, w / 5), (0.4, w / 2.2)], 8)
    d.polygon(mid + [(w, h), (0, h)], (104, 122, 162))

    def ground(x, line):
        return line[min(len(line) - 1, max(0, int(x / 2)))][1]
    lights = Image.new("L", (w, h))
    ld = ImageDraw.Draw(lights)
    body, roof = (36, 44, 70), (232, 238, 248)
    chimneys = []
    for hx, sc, church in ((0.245, 1.0, 0), (0.305, 0.8, 0), (0.49, 1.15, 1), (0.57, 0.9, 0), (0.64, 1.0, 0),
                           (0.705, 0.75, 0)):
        x = hx * w
        gy = ground(x, mid) + 3 * U
        bw, bh = 32 * U * sc, 22 * U * sc
        if church:
            d.rectangle([x - bw / 2, gy - bh * 1.2, x + bw / 2, gy], body)
            d.polygon([(x - bw / 2 - 2 * U, gy - bh * 1.2), (x, gy - bh * 1.9), (x + bw / 2 + 2 * U, gy - bh * 1.2)], roof)
            sx = x + bw * 0.25
            d.rectangle([sx - 5 * U, gy - bh * 2.2, sx + 5 * U, gy - bh * 1.2], body)
            d.polygon([(sx - 7 * U, gy - bh * 2.2), (sx, gy - bh * 3.1), (sx + 7 * U, gy - bh * 2.2)], roof)
            wins = [(x - bw * 0.18, gy - bh * 0.85, 4 * U, 8 * U), (sx - 2 * U, gy - bh * 1.9, 4 * U, 5 * U)]
        else:
            d.rectangle([x - bw / 2, gy - bh, x + bw / 2, gy], body)
            d.polygon([(x - bw / 2 - 3 * U, gy - bh), (x, gy - bh - bw * 0.45), (x + bw / 2 + 3 * U, gy - bh)], roof)
            d.rectangle([x + bw * 0.18, gy - bh - bw * 0.42, x + bw * 0.18 + 4 * U, gy - bh - bw * 0.2], body)
            chimneys.append((x + bw * 0.18 + 2 * U, gy - bh - bw * 0.42))
            wins = [(x - bw * 0.3, gy - bh * 0.7, 5 * U * sc, 5 * U * sc), (x + bw * 0.08, gy - bh * 0.7, 5 * U * sc, 5 * U * sc)]
        for wx, wy, ww, wh in wins:
            d.rectangle([wx, wy, wx + ww, wy + wh], WINDOW)
            ld.ellipse([wx - ww * 1.5, wy - wh * 1.5, wx + ww * 2.5, wy + wh * 2.5], 120)
    # the village Christmas tree, in front of the houses: lights, a gold star and their glow
    tx, tg = 0.395 * w, ground(0.395 * w, mid) + 9 * U
    th, tw = 74 * U, 34 * U
    tiers = []
    for k in range(4):
        top = tg - th + k * th * 0.2
        bot = tg - th * 0.12 - (3 - k) * th * 0.17
        half = tw * (0.30 + 0.22 * k)
        tiers.append((top, bot, half))
        d.polygon([(tx, top), (tx - half, bot), (tx + half, bot)], (26, 66, 60))
        d.polygon([(tx, top), (tx - half * 0.35, top + (bot - top) * 0.35), (tx + half * 0.3, top + (bot - top) * 0.3)], roof)
    d.rectangle([tx - 3 * U, tg - th * 0.12, tx + 3 * U, tg], (52, 40, 40))
    trng = random.Random(24)
    bulbs = ((245, 186, 80), (232, 84, 70), (255, 236, 200))
    for k, (top, bot, half) in enumerate(tiers):                  # a row of bulbs along each tier's edge
        for i in range(3 + k * 2):
            f = (i + 0.5) / (3 + k * 2)
            bx = tx - half * 0.85 + 2 * half * 0.85 * f
            by = bot - 2.5 * U - abs(f - 0.5) * 3 * U + trng.uniform(-1, 1) * U
            c = bulbs[(i + k) % 3]
            r = 1.5 * U
            d.ellipse([bx - r, by - r, bx + r, by + r], c)
            ld.ellipse([bx - 4 * r, by - 4 * r, bx + 4 * r, by + 4 * r], 70)
    sy = tg - th - 1 * U                                           # the star on top
    pts = []
    for i in range(10):
        rr = 6 * U if i % 2 == 0 else 2.6 * U
        a = math.radians(-90 + i * 36)
        pts.append((tx + rr * math.cos(a), sy + rr * math.sin(a)))
    d.polygon(pts, (250, 200, 90))
    ld.ellipse([tx - 16 * U, sy - 16 * U, tx + 16 * U, sy + 16 * U], 150)
    lights = lights.filter(ImageFilter.GaussianBlur(5 * U))
    img = Image.composite(Image.new("RGB", (w, h), (250, 190, 100)), img, lights.point(lambda v: v * 0.55))
    # chimney smoke: thin pale wisps drifting up and to the right
    smoke = Image.new("L", (w, h))
    sd = ImageDraw.Draw(smoke)
    for n, (cx, cy) in enumerate(chimneys):
        if n % 2:                                                  # every other house has the fire lit
            continue
        for i in range(9):
            t = i / 8
            r = (2 + 5 * t) * U
            x = cx + 10 * U * t + 3 * U * math.sin(t * 5 + n)
            y = cy - 3 * U - 34 * U * t
            sd.ellipse([x - r, y - r, x + r, y + r], int(90 * (1 - t) + 20))
    smoke = smoke.filter(ImageFilter.GaussianBlur(2.5 * U))
    img = Image.composite(Image.new("RGB", (w, h), (196, 206, 228)), img, smoke)
    d = ImageDraw.Draw(img)
    front = _hill(w, h * 0.88, h * 0.025, [(1, w / 4), (0.5, w / 1.7)], 21)
    d.polygon(front + [(w, h), (0, h)], (132, 150, 188))
    d.line(front, (170, 186, 218), max(1, round(2 * U)))
    # a trodden path from the front toward the village, in the snow's shadow colour
    path, yend = [], tg + 2 * U                                    # ends at the tree
    for i in range(41):
        t = i / 40
        cx = w * 0.56 + (tx - w * 0.56) * t + w * 0.05 * math.sin(t * math.pi)
        yy = h - (h - yend) * t
        half = (w * 0.06) * (1 - t) ** 1.6 + 1.5 * U
        path.append((cx, yy, half))
    left = [(x - hw, y) for x, y, hw in path]
    right = [(x + hw, y) for x, y, hw in path][::-1]
    pm = Image.new("L", (w, h))
    ImageDraw.Draw(pm).polygon(left + right, 255)
    pm = pm.filter(ImageFilter.GaussianBlur(2 * U))
    img = Image.composite(Image.new("RGB", (w, h), (114, 131, 170)), img, pm.point(lambda v: v * 0.8))
    d = ImageDraw.Draw(img)
    # moonlight sparkles on the front snow
    srng = random.Random(1224)
    for _ in range(int(W * H / 6000)):
        x = srng.uniform(0, w)
        y = srng.uniform(ground(x, front) + 4 * U, h)
        b = srng.randint(200, 255)
        r = U * srng.choice((0.4, 0.4, 0.6))
        d.ellipse([x - r, y - r, x + r, y + r], (b, b, 255))
    for _ in range(4):
        x = srng.uniform(0.3, 0.75) * w
        y = srng.uniform(ground(x, front) + 10 * U, h - 40 * U)
        L = 2.2 * U
        d.line([(x - L, y), (x + L, y)], (245, 248, 255), max(1, round(U / 2)))
        d.line([(x, y - L), (x, y + L)], (245, 248, 255), max(1, round(U / 2)))
    for tx, ts in ((0.06, 1.25), (0.13, 0.95), (0.19, 0.7), (0.87, 1.1), (0.94, 1.35), (0.25, 0.55), (0.76, 0.6)):
        x = tx * w
        gy = ground(x, front) + 4 * U
        th, tw = 70 * U * ts, 34 * U * ts
        for k in range(3):                                         # three tiers with snow on top
            top = gy - th + k * th * 0.26
            bot = gy - th * 0.18 - (2 - k) * th * 0.20
            half = tw * (0.45 + 0.28 * k)
            d.polygon([(x, top), (x - half, bot), (x + half, bot)], (22, 52, 52))
            d.polygon([(x, top), (x - half * 0.45, top + (bot - top) * 0.42), (x + half * 0.38, top + (bot - top) * 0.38)], roof)
        d.rectangle([x - 3 * U * ts, gy - th * 0.18, x + 3 * U * ts, gy], (40, 34, 36))
    return img.resize((W, H), Image.LANCZOS)


# ---- theme.json and CSS -------------------------------------------------------------------------------------
N, P, SF, SH, L, CR, DM, GD, GH, RD, RL, FR = (HEX(c) for c in (NIGHT, PANEL, SURFACE, SURFACE_HI, LINE, CREAM, DIM,
                                                                GOLD, GOLD_HI, RED, RED_LIGHT, FIR))
DARK_TEXT = "#1c1406"
THEME = {
    "schema": 1, "id": "handtop-christmas", "name": "Christmas Eve", "base": "dark", "author": "Handtop",
    "description": "A snowy village under the moon: night blue, candle gold, holly red and fir green. Snow falls on the desktop.",
    "license": "Theme CC BY 4.0; font Nunito OFL 1.1",
    "effects": ["snow"],
    "palette": {"bg": N, "surface": SF, "surface_hi": SH, "border": L, "fg": CR, "fg_dim": DM,
                "accent": GD, "accent_fg": GH, "on_accent": DARK_TEXT, "warn": GD, "error": RL,
                "brightness": GD, "success": HEX(GREEN)},
    "colors": {
        "taskbar.bg": P, "taskbar.fg": CR, "taskbar.border": L, "taskbar.apps_bg": RD, "taskbar.apps_fg": "#fff6e6",
        "taskbar.active_bg": SH, "taskbar.warn": GD, "taskbar.critical": RL,
        "titlebar.active_bg": FR, "titlebar.inactive_bg": SF, "titlebar.active_fg": CR,
        "titlebar.inactive_fg": DM, "titlebar.active_button": GH, "titlebar.inactive_button": DM,
        "drawer.bg": N, "drawer.fg": CR, "drawer.entry_bg": SF, "drawer.hover_bg": RD,
        "powermenu.backdrop": N + "f0", "powermenu.button_bg": SF, "powermenu.button_border": L,
        "powermenu.fg": CR, "powermenu.hover_bg": RD, "powermenu.hover_border": GD, "powermenu.focus": GD,
        "notify.bg": SF, "notify.fg": CR, "notify.border": GD,
        "osk.bg": P, "osk.key": SF, "osk.border": L, "osk.fg": CR, "osk.spec": SH, "osk.spec_border": L,
        "osk.spec_fg": CR, "osk.sel": FR, "osk.sel_border": GD, "osk.sel_fg": CR, "osk.latch": GD,
        "osk.latch_sel": GH, "osk.latch_border": GD, "osk.badge": RL, "osk.hit": RD, "osk.hit_border": GD,
        "osk.hit_fg": CR,
        "terminal.bg": "#0f1526", "terminal.fg": CR, "terminal.cursor": GD, "terminal.cursor_text": DARK_TEXT,
        "terminal.selection_bg": FR, "terminal.selection_fg": CR,
        "osd.bg": SF + "f0", "osd.volume_border": L, "osd.volume_level": RL, "osd.brightness_border": L,
        "osd.brightness_level": GD, "osd.text": CR,
    },
    "wallpaper": {"color": N, "image": "images/wallpaper.png", "mode": "fill"},
    "gtk": {"color_scheme": "prefer-dark", "theme": "Adwaita", "icon_theme": "Adwaita"},
    "cursor": {"size": 24, "hotspots": HOTSPOTS},
    "fonts": {"ui": "Nunito", "mono": "Noto Sans Mono", "scale": 1.0},
    "borders": 1,
}

CSS = {
    "taskbar": f"""/* Christmas Eve: a night-blue strip; Apps is a holly-red tab with a gift box; the active window
   is lit by a candle-gold line; the clock in warm cream. */
#custom-apps {{ margin: 0; padding: 0 12px 0 31px; font-weight: bold; }}
#custom-apps:hover {{ background-color: #c9443a; }}
#taskbar button {{ margin: 0 1px; padding: 0 8px; border-bottom: 2px solid transparent; }}
#taskbar button.active {{ border-bottom-color: {GD}; }}
#taskbar button:hover {{ background-color: {SH}; }}
#clock {{ font-weight: bold; }}
""",
    "drawer": f"""/* Christmas Eve: soft round tiles; the chosen app glows holly red (css/apps.css hover wins here). */
entry {{ border-radius: 10px; border: 1px solid {L}; background-color: {SF}; }}
button {{ border-radius: 10px; }}
""",
    "powermenu": f"""/* Christmas Eve: round night-blue tiles; the chosen one turns holly red with a gold edge. */
button {{ border-radius: 14px; font-weight: bold; }}
""",
    "apps": f"""/* Christmas Eve: rounded, warm accents in GTK 3 apps (Adwaita dark). GTK also reads this in the
   taskbar, app drawer and power menu, so the selectors stay narrow. */
button.suggested-action {{ background-image: none; box-shadow: none; background-color: {GD}; border-color: {GD}; color: {DARK_TEXT}; }}
button.suggested-action:hover {{ background-color: {GH}; border-color: {GH}; }}
button.suggested-action label {{ color: {DARK_TEXT}; }}
button.destructive-action {{ background-image: none; box-shadow: none; background-color: {RD}; border-color: {RD}; color: #fff6e6; }}
button.destructive-action:hover {{ background-color: #c9443a; border-color: #c9443a; }}
treeview.view:selected, .view:selected, iconview:selected, row:selected, placessidebar row:selected,
textview text selection, entry selection {{ background-color: {FR}; color: {CR}; }}
check:checked, radio:checked, switch:checked {{ background-image: none; background-color: {GD}; border-color: {GD}; color: {DARK_TEXT}; }}
progressbar progress, scale highlight {{ background-image: none; background-color: {GD}; border-color: {GD}; }}
headerbar {{ background-image: none; background-color: {FR}; box-shadow: none; }}
headerbar .title, headerbar .subtitle {{ color: {CR}; }}   /* not every label: buttons keep theirs */
""",
}


def main(out):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src", "theme"))
    from handtop_theme import schema as S
    os.makedirs(out, exist_ok=True)

    def save(img, rel):
        p = os.path.join(out, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        img.save(p, optimize=True)

    with open(os.path.join(out, "theme.json"), "w", encoding="utf-8") as f:
        json.dump(THEME, f, indent=2)
        f.write("\n")
    save(rim(panel_apps(), RED), "icons/taskbar/apps.png")
    save(panel_power(), "icons/taskbar/power.png")
    for m in S.INPUT_MODES:
        save(inputmode(m), f"icons/taskbar/inputmode-{m}.png")
    for ch in (False, True):
        for low in (False, True):
            for n in range(6):
                for sv in (False, True):
                    name = f"battery{'-charging' if ch else ''}{'-low' if low else ''}-{n}{'-saver' if sv else ''}"
                    save(battery(n, ch, low, sv), f"icons/taskbar/{name}.png")
    for u in S.UPDATE_BADGES:
        save(update_badge(u.endswith("failed")), f"icons/taskbar/{u}.png")
    for w_ in S.WIFI:
        save(wifi(w_), f"icons/tray/{w_}.png")
    for b in S.BLUETOOTH:
        save(bluetooth(b), f"icons/tray/{b}.png")
    for name in S.HANDTOP_APPS + S.DEFAULT_APPS:
        save(app(name), f"icons/apps/{name}.png")
        for size in (22, 20):
            save(rim(app_small(name, size), PANEL, 1), f"icons/apps/{name}@{size}.png")   # taskbar, title bars
    for act in S.POWER_ACTIONS:
        save(power(act, False), f"icons/power-menu/{act}.png")
        save(power(act, True), f"icons/power-menu/{act}-focus.png")
    for t in S.USB_TARGETS:
        save(usbtarget(t), f"icons/controller/usbtarget-{t}.png")
    for shape in S.CURSOR_SHAPES:
        save(pointer(shape), f"cursors/{shape}.png")
    save(wallpaper(), "images/wallpaper.png")
    save_variants(out, wallpaper)
    for part, css in CSS.items():
        p = os.path.join(out, "css", f"{part}.css")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(css)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "src/theme/themes/handtop-christmas")
