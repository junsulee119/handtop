"""The Christmas Eve wallpaper as pixel art (tools/themes/gen_christmas.py): a snowy village at night
drawn at a low resolution (320x240 for 4:3, 240x240 square, 240x160 wide) and scaled up by a whole
number with hard edges. A dithered sky with stars and a glowing moon, far hills, a village of timber
houses with lit windows, wreaths and chimney smoke, a stone church, a lit Christmas tree with a star,
a lamp, snowy firs and a trodden path; warm light from windows and lamps falls on the snow and walls,
never on the sky. Drawn pixel by pixel from a fixed seed, so every build gives the same picture."""
import math
import random

from PIL import Image

# ---- palette --------------------------------------------------------------------------------
SKY = [(9, 13, 28), (13, 19, 40), (18, 26, 54), (24, 34, 68), (32, 44, 84), (42, 56, 100)]
STAR = [(120, 132, 170), (170, 182, 214), (230, 236, 250)]
MOON = [(250, 243, 222), (232, 222, 194), (212, 200, 168), (190, 176, 142)]
HALO = [(34, 46, 86), (44, 58, 104)]
FAR = [(26, 36, 70), (40, 52, 92), (74, 88, 130)]                  # far hills: dark, mid, snow cap
SNOW = [(52, 64, 108), (70, 84, 132), (92, 108, 158), (118, 134, 182), (150, 166, 208), (196, 208, 236), (238, 243, 252)]
WOOD = [(36, 26, 32), (54, 40, 46), (74, 56, 60)]
WALL = [(46, 46, 70), (62, 62, 90), (80, 78, 108)]
STONE = [(52, 56, 82), (70, 74, 102), (88, 92, 122)]
GOLD = [(140, 90, 40), (214, 146, 62), (245, 190, 92), (255, 228, 160)]
FIR = [(12, 30, 32), (18, 44, 44), (26, 60, 56), (38, 78, 68)]
RED = (210, 58, 48)
GREEN = (52, 120, 76)
SMOKE = [(84, 96, 134), (112, 124, 160)]

BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


class Canvas:
    def __init__(s, w, h):
        s.w, s.h = w, h
        s.px = [[SKY[0]] * w for _ in range(h)]

    def set(s, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < s.w and 0 <= y < s.h and c is not None:
            s.px[y][x] = c

    def get(s, x, y):
        return s.px[y][x] if 0 <= x < s.w and 0 <= y < s.h else None

    def dith(s, x, y, t, a, b):
        """a or b by an ordered dither at level t (0..1)."""
        s.set(x, y, b if t * 16 > BAYER[y % 4][x % 4] + 0.5 else a)

    def image(s, scale):
        im = Image.new("RGB", (s.w, s.h))
        im.putdata([c for row in s.px for c in row])
        return im.resize((s.w * scale, s.h * scale), Image.NEAREST)


def sky(cv, horizon):
    for y in range(cv.h):
        t = min(1, y / horizon) * (len(SKY) - 1)
        i = min(int(t), len(SKY) - 2)
        for x in range(cv.w):
            cv.dith(x, y, t - i, SKY[i], SKY[i + 1])


def stars(cv, rnd, top, bottom, avoid):
    for _ in range(int(cv.w * (bottom - top) / 130)):
        x, y = rnd.randrange(cv.w), int(top + (rnd.random() ** 1.5) * (bottom - top))
        if math.hypot(x - avoid[0], y - avoid[1]) < avoid[2]:
            continue
        cv.set(x, y, STAR[rnd.choice((0, 0, 0, 1, 1, 2))])
    for _ in range(6):                                                # a few twinkles
        x, y = rnd.randrange(8, cv.w - 8), rnd.randrange(top + 10, int(bottom * 0.8))
        if math.hypot(x - avoid[0], y - avoid[1]) < avoid[2] + 6:
            continue
        cv.set(x, y, STAR[2])
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cv.set(x + dx, y + dy, STAR[1])
        for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
            cv.set(x + dx, y + dy, STAR[0])


def moon(cv, cx, cy, r):
    for y in range(int(cy - r * 3), int(cy + r * 3) + 1):            # dithered halo
        for x in range(int(cx - r * 3), int(cx + r * 3) + 1):
            d = math.hypot(x - cx, y - cy)
            if r < d < r * 3:
                t = (1 - (d - r) / (2 * r)) ** 1.6
                c = cv.get(x, y)
                if c is None:
                    continue
                cv.dith(x, y, t * 0.9, c, HALO[1] if t > 0.5 else HALO[0])
    for y in range(int(cy - r), int(cy + r) + 1):
        for x in range(int(cx - r), int(cx + r) + 1):
            d = math.hypot(x - cx + 0.5, y - cy + 0.5)
            if d <= r:
                lit = (x - cx) * -0.5 + (y - cy) * -0.6                 # light from the upper left
                c = MOON[0] if lit > r * 0.25 else MOON[1]
                if d > r - 1.2:
                    c = MOON[1] if c == MOON[0] else MOON[2]
                cv.set(x, y, c)
    for ox, oy, rr in ((0.3, -0.2, 0.28), (-0.35, 0.3, 0.2), (0.2, 0.45, 0.14), (-0.1, -0.45, 0.12)):
        for y in range(int(cy + (oy - rr) * r), int(cy + (oy + rr) * r) + 1):
            for x in range(int(cx + (ox - rr) * r), int(cx + (ox + rr) * r) + 1):
                if math.hypot(x - cx - ox * r, y - cy - oy * r) <= rr * r:
                    cv.set(x, y, MOON[2])
                    if math.hypot(x - cx - ox * r + 1, y - cy - oy * r + 1) > rr * r:
                        cv.set(x, y, MOON[3])


def ridge(cv, base, amp, waves, seed):
    rnd = random.Random(seed)
    ph = [rnd.uniform(0, 6.28) for _ in waves]
    return [base - amp * sum(a * math.sin(x / wl + p) for (a, wl), p in zip(waves, ph)) for x in range(cv.w)]


def fill_below(cv, line, shade):
    for x in range(cv.w):
        for y in range(int(line[x]), cv.h):
            cv.set(x, y, shade(x, y, y - line[x]))


def far_hills(cv, line):
    def shade(x, y, depth):
        if depth < 1.2:
            return FAR[2]
        if depth < 3 and (x + y) % 3 == 0:
            return FAR[2]
        return FAR[1] if depth < 6 else FAR[0]
    fill_below(cv, line, shade)


def snowfield(cv, line, levels, sparkle=None, rnd=None):
    """Snow: a bright lip, then darker with depth, dithered between levels."""
    def shade(x, y, depth):
        if depth < 1:
            return levels[-1]
        t = max(0.0, 1 - depth / 40) * (len(levels) - 2)
        i = min(int(t), len(levels) - 3)
        f = t - i
        if f < 0.35:
            return levels[i]
        if f > 0.65:
            return levels[i + 1]
        return levels[i + 1] if (f - 0.35) / 0.3 > BAYER[y % 4][x % 4] / 16 else levels[i]
    fill_below(cv, line, shade)
    if sparkle:
        for _ in range(sparkle):
            x = rnd.randrange(cv.w)
            y = rnd.randrange(int(line[x]) + 3, cv.h)
            cv.set(x, y, SNOW[-1])


def fir(cv, x0, base, h, rnd, light=True):
    """A snowy fir: jagged tiers, darker on the left, snow on each tier's upper edge, a trunk."""
    tiers = max(3, h // 7)
    top = base - h
    for y in range(top, base - 2):
        k = (y - top) / (h - 2)
        tier_pos = (k * tiers) % 1
        half = (0.15 + 0.85 * k) * h * 0.36 * (0.55 + 0.45 * tier_pos)
        for x in range(int(x0 - half), int(x0 + half) + 1):
            side = (x - x0) / max(half, 1)
            c = FIR[2] if side > 0.15 else FIR[1]
            if side < -0.6:
                c = FIR[0]
            if tier_pos < 0.28 and abs(side) < 0.9 - tier_pos:       # snow on the tier's top
                c = SNOW[-1] if side > -0.2 else SNOW[-2]
            elif tier_pos < 0.4 and rnd.random() < 0.15:
                c = SNOW[-2]
            cv.set(x, y, c)
    cv.set(x0, top - 1, SNOW[-2])
    for y in range(base - 2, base + 1):
        for x in range(x0 - 1, x0 + 1):
            cv.set(x, y, WOOD[1])


def window(cv, x, y, glow):
    """A 5x5 window: four warm panes, a dark cross, a snowy sill."""
    for dy in range(5):
        for dx in range(5):
            c = GOLD[3] if dx in (0, 1) and dy in (0, 1) else GOLD[2]
            if dx == 2 or dy == 2:
                c = WOOD[0]
            cv.set(x + dx, y + dy, c)
    for dx in range(-1, 6):
        cv.set(x + dx, y + 5, SNOW[-2])
    glow.append((x + 2, y + 6))


def house(cv, x, ground, w, h, glow, rnd, chimney=True, wreath=False):
    """A timber house: plaster wall with dark beams, a steep roof thick with snow, warm windows."""
    roof = w // 2 + 2
    top = ground - h
    for y in range(top, ground):
        for xx in range(x, x + w):
            c = WALL[1] if (xx - x) > w * 0.4 else WALL[0]
            if xx in (x, x + w - 1) or (y - top) % 6 == 0:
                c = WOOD[1]
            cv.set(xx, y, c)
    for i in range(roof + 1):                                           # roof: snow on top, eaves
        for xx in range(x - 2 + i, x + w + 2 - i):
            y = top - i
            c = SNOW[-1] if xx < x + w / 2 + 2 else SNOW[-2]
            if i == 0:
                c = SNOW[-3]
            cv.set(xx, y, c)
    for xx in range(x - 2, x + w + 2):                                  # icicle edge
        if rnd.random() < 0.35:
            cv.set(xx, top + 1, SNOW[-2])
    if chimney:
        cx = x + w - 4
        for y in range(top - roof + 1, top - roof // 2 + 1):
            cv.set(cx, y, STONE[1]); cv.set(cx + 1, y, STONE[0])
        cv.set(cx, top - roof, SNOW[-1]); cv.set(cx + 1, top - roof, SNOW[-1])
    wins = [x + 2, x + w - 7] if w >= 18 else [x + 2]
    for wx in wins:
        window(cv, wx, top + 3, glow)
    dx = x + w - 6 if w < 18 else x + w // 2 - 1                       # door
    for y in range(ground - 7, ground):
        for xx in (dx, dx + 1, dx + 2):
            cv.set(xx, y, WOOD[2] if xx < dx + 2 else WOOD[1])
    cv.set(dx + 2, ground - 4, GOLD[2])                                 # door knob
    if wreath:
        for ddx, ddy in ((0, -6), (1, -7), (2, -6), (1, -5)):
            cv.set(dx + ddx, ground + ddy, GREEN)
        cv.set(dx + 1, ground - 6, RED)
    return (x + w - 4, top - roof) if chimney else None


def church(cv, x, ground, glow):
    w, h = 22, 18
    top = ground - h
    for y in range(top, ground):
        for xx in range(x, x + w):
            cv.set(xx, y, STONE[1] if xx > x + 6 else STONE[0])
    for i in range(13):
        for xx in range(x - 2 + i, x + w + 2 - i):
            cv.set(xx, top - i, SNOW[-1] if xx < x + w / 2 + 1 else SNOW[-2])
    sx = x + w - 7                                                      # tower and spire
    for y in range(top - 24, top + 1):
        for xx in range(sx, sx + 7):
            cv.set(xx, y, STONE[2] if xx > sx + 2 else STONE[1])
    for i in range(16):
        for xx in range(sx - 1 + i // 2, sx + 8 - i // 2):
            cv.set(xx, top - 24 - i, SNOW[-1] if xx <= sx + 3 else SNOW[-2])
    cv.set(sx + 3, top - 41, GOLD[2]); cv.set(sx + 3, top - 40, GOLD[2])
    window(cv, sx + 2, top - 19, glow)                                  # the belfry
    for y in range(top + 4, top + 13):                                  # a tall arched window
        for xx in range(x + 4, x + 8):
            if y > top + 4 or xx in (x + 5, x + 6):
                cv.set(xx, y, GOLD[3] if xx == x + 5 else GOLD[2])
    glow.append((x + 6, top + 13))
    for y in range(ground - 8, ground):                                 # door with a wreath
        for xx in range(x + 10, x + 14):
            cv.set(xx, y, WOOD[2] if xx < x + 13 else WOOD[1])
    for dx, dy in ((1, -9), (2, -9), (0, -8), (3, -8), (0, -7), (3, -7), (1, -6), (2, -6)):
        cv.set(x + 10 + dx, ground + dy, GREEN)
    cv.set(x + 11, ground - 6, RED); cv.set(x + 12, ground - 6, RED)


def xmas_tree(cv, x0, base, h, glow, rnd):
    top = base - h
    tiers = 4
    for y in range(top, base - 2):
        k = (y - top) / (h - 2)
        tp = (k * tiers) % 1
        half = (0.12 + 0.88 * k) * h * 0.38 * (0.6 + 0.4 * tp)
        for x in range(int(x0 - half), int(x0 + half) + 1):
            side = (x - x0) / max(half, 1)
            c = FIR[3] if side > 0.2 else FIR[2]
            if side < -0.5:
                c = FIR[1]
            if tp < 0.2 and abs(side) < 0.7:
                c = SNOW[-2]
            cv.set(x, y, c)
    bulbs = [GOLD[2], RED, (120, 180, 255), GOLD[3]]
    n = 0
    for y in range(top + 4, base - 3, 3):                               # strings of lights, sloping
        k = (y - top) / (h - 2)
        half = (0.12 + 0.88 * k) * h * 0.38 * 0.9
        for i, x in enumerate(range(int(x0 - half) + 1, int(x0 + half), 3)):
            yy = y + (i % 2)
            cv.set(x, yy, bulbs[n % 4]); n += 1
            glow.append((x, yy, 0.35))
    for y in range(base - 2, base + 1):
        cv.set(x0, y, WOOD[1]); cv.set(x0 - 1, y, WOOD[0])
    sy = top - 2                                                        # the star
    for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, -2), (1, 1), (-1, 1)):
        cv.set(x0 + dx, sy + dy, GOLD[3] if abs(dx) + abs(dy) < 2 else GOLD[2])
    glow.append((x0, sy, 1.4))
    for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3)):                  # the star's rays
        cv.set(x0 + dx, sy + dy, GOLD[1])


def lamp(cv, x, ground, glow):
    for y in range(ground - 11, ground):
        cv.set(x, y, WOOD[0])
    for dx in (-1, 0, 1):
        cv.set(x + dx, ground - 12, WOOD[1])
        cv.set(x + dx, ground - 13, GOLD[3] if dx == 0 else GOLD[2])
        cv.set(x + dx, ground - 14, SNOW[-1])
    glow.append((x, ground - 13, 1.6))


def light(cv, glow):
    """Warm light from windows, bulbs and lamps: a dithered gold tint on what's around them."""
    base = [row[:] for row in cv.px]
    for gx, gy, *k in glow:
        k = k[0] if k else 1.0
        r = int(7 * k)
        for y in range(gy - r, gy + r + 1):
            for x in range(gx - r, gx + r + 1):
                c = cv.get(x, y)
                if c is None or c in GOLD or c == RED or c in SKY or c in STAR or c in HALO or c in FIR:
                    continue                                    # light falls on snow and walls only
                d = math.hypot(x - gx, (y - gy) * 1.3) / r
                if d >= 1:
                    continue
                warm = tuple(min(255, int(v + (g - v) * (0.42 if d < 0.45 else 0.22))) for v, g in zip(base[y][x], (255, 190, 104)))
                if d < 0.75:
                    cv.set(x, y, warm)
                else:
                    cv.dith(x, y, (1 - d) * 3, cv.px[y][x], warm)


def smoke(cv, chimneys, rnd):
    for n, (x, y) in enumerate(chimneys):
        if n % 2:
            continue
        for i in range(14):
            sx = x + int(i * 0.5 + math.sin(i * 0.7 + n) * 1.5)
            sy = y - 2 - i
            if rnd.random() < 0.75 - i * 0.04:
                cv.set(sx, sy, SMOKE[1] if i < 6 else SMOKE[0])
                if i > 4 and rnd.random() < 0.5:
                    cv.set(sx + 1, sy, SMOKE[0])


def _trodden(cv, x, y, edge):
    c = cv.get(x, y)
    if c in SNOW:
        cv.set(x, y, SNOW[max(0, SNOW.index(c) - (1 if edge else 2))])


def _stretch(cv, start, end, half0, half1, bend, visible):
    """One visible stretch of the path from start (near) to end (far): its centre swings by bend
    pixels along the way and it narrows from half0 to half1 with distance."""
    (x0, y0), (x1, y1) = start, end
    for y in range(int(min(y0, y1)), int(max(y0, y1)) + 1):
        t = (y0 - y) / max(1, y0 - y1)                                  # 0 near, 1 far
        cx = x0 + (x1 - x0) * t + bend * math.sin(t * math.pi)
        half = half0 + (half1 - half0) * t
        for x in range(int(cx - half), int(cx + half) + 1):
            if visible(x, y):
                _trodden(cv, x, y, abs(x - cx) > half - 1.2)


def path(cv, x_bottom, x_tree, y_tree, mid, front):
    """A trodden path seen over a hill: it climbs the near slope to the crest and disappears behind
    it, then shows again on the far slope, coming up from behind the crest a little to one side and
    winding up to the tree. Two stretches, each with its own two edges."""
    xc = int(x_bottom + (x_tree - x_bottom) * 0.35)                     # where it goes over the crest
    near_end = (xc, front[xc] + 1)
    _stretch(cv, (x_bottom, cv.h), near_end, 15, 3.5, -10,
             lambda x, y: 0 <= x < cv.w and y > front[x])
    xr = int(xc + (x_tree - xc) * 0.25)                                 # where it shows again
    far_start = (xr, front[xr] - 1)
    _stretch(cv, far_start, (x_tree, y_tree), 3.2, 1.2, 4,
             lambda x, y: 0 <= x < cv.w and mid[x] < y < front[x])


def scene(W, H, seed=1225):
    rnd = random.Random(seed)
    cv = Canvas(W, H)
    horizon = int(H * 0.72)
    sky(cv, horizon)
    mx, my, mr = int(W * 0.78), int(H * 0.24), max(9, int(min(W, H) * 0.045))
    stars(cv, rnd, 0, int(H * 0.62), (mx, my, mr * 3))
    moon(cv, mx, my, mr)
    far = ridge(cv, H * 0.68, H * 0.03, [(1, W / 9), (0.5, W / 4)], 3)
    far_hills(cv, far)
    mid = ridge(cv, H * 0.77, H * 0.022, [(1, W / 6), (0.4, W / 2.5)], 8)
    snowfield(cv, mid, SNOW[0:6])
    glow, chimneys = [], []
    cx = W // 2
    ground = lambda x: int(mid[min(cv.w - 1, max(0, x))]) + 3       # noqa: E731
    village = [(-86, 20, 15, False), (-62, 16, 12, True), (20, 22, 15, True), (48, 18, 13, False), (72, 16, 12, True)]
    for dx, w, h, wr in village:
        x = cx + dx
        c = house(cv, x, ground(x + w // 2), w, h, glow, rnd, chimney=True, wreath=wr)
        if c:
            chimneys.append(c)
    church(cv, cx - 12, ground(cx - 1), glow)
    tx = cx - 30
    front = ridge(cv, H * 0.87, H * 0.02, [(1, W / 4), (0.5, W / 1.6)], 21)
    xmas_tree(cv, tx, ground(tx) + 6, 42, glow, rnd)
    lamp(cv, cx + 4, int(front[cx + 4]) + 2, glow)
    snowfield(cv, front, SNOW[1:], sparkle=int(W / 6), rnd=rnd)
    path(cv, int(W * 0.58), tx + 4, ground(tx) + 5, mid, front)
    firs = ((10, 46), (24, 36), (38, 28), (W - 12, 50), (W - 28, 38), (W - 44, 26), (64, 20), (W - 70, 18))
    if W < 300:                                     # a narrow canvas: keep the village clear
        firs = ((6, 44), (18, 34), (W - 8, 48), (W - 20, 36))
    for x, s in firs:
        fir(cv, x, int(front[min(W - 1, x)]) + 6 if s > 30 else ground(x) + 2, s, rnd)
    smoke(cv, chimneys, rnd)
    light(cv, glow)
    return cv



def wallpaper(W=640, H=480):
    """The wallpaper at W x H: the scene at a third (or half) of the size, scaled up."""
    k = 3 if W % 3 == 0 and H % 3 == 0 else 2
    return scene(W // k, H // k).image(k)
