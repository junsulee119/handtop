"""Choose, paint and cache a theme wallpaper in logical output pixels.

Only the Theme app reads theme folders. The session uses its checked snapshot in STATE.
Cairo is already on the device and is only needed on a cache miss or for a preview.
"""
import hashlib
import math
import os
from pathlib import Path
import re
import struct
import tempfile
import time
from functools import lru_cache
from typing import NamedTuple

from . import current, pngcheck, schema as S
from .theme import wallpaper_files

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "handtop/wallpaper"
STOCK = Path("/usr/local/share/rg35xxh/wallpaper-dark.png")
MAX_FILES = 12
MAX_BYTES = 64 << 20
ENTRY = re.compile(r"[a-z0-9-]{1,40}-[0-9a-f]{16}-[0-9]+x[0-9]+\.png")


def output_sizes(outputs):
    """Enabled outputs only. Same rounding and transform as rg35xxh-display.logical_size."""
    sizes = {}
    for o in outputs:
        if not o.get("enabled"):
            continue
        md = next((m for m in o["modes"] if m.get("current")), None)
        if not md:
            raise ValueError("enabled output has no current mode")
        scale = float(o.get("scale") or 1)
        w, h = round(md["width"] / scale), round(md["height"] / scale)
        if str(o.get("transform")).endswith(("90", "270")):
            w, h = h, w
        if min(w, h) < 1 or not o["name"]:
            raise ValueError("invalid output")
        # swaybg centres images in a wl_shm buffer, whose scale is the integer wl_output
        # scale. Keep composition in logical pixels even when each occupies a 2x2 block.
        sizes[o["name"]] = (w, h), math.ceil(scale)
    return sizes


def dimensions(path):
    """Read only the PNG header. Full checks are done at theme import and apply."""
    with open(path, "rb") as f:
        header = f.read(24)
    if len(header) != 24 or not header.startswith(pngcheck.SIG + b"\0\0\0\rIHDR"):
        raise ValueError(f"bad PNG header in {path}")
    return struct.unpack(">II", header[16:])


def choose(size, image, variants):
    """Closest shape, with equal penalties for cropping either axis. A named size wins ties
    with the same-sized default. For equal shapes prefer the nearest native resolution."""
    if size in variants:
        return variants[size]
    if not variants:
        return image
    candidates = dict(variants)
    if image:
        candidates.setdefault(dimensions(image), image)
    w, h = size

    def rank(source):
        iw, ih = source
        a, b = iw * h, ih * w
        return max(a, b) / min(a, b), abs(iw - w) + abs(ih - h), source

    return candidates[min(candidates, key=rank)]


def placement(source, size, mode, scaling):
    """(left, top, width, height), including the cropped part of an oversized image."""
    iw, ih = source
    w, h = size
    if mode == "tile":
        return 0, 0, iw, ih
    if scaling == "pixel":
        if mode in ("fill", "stretch"):
            factor = max((w + iw - 1) // iw, (h + ih - 1) // ih)
        else:  # centre the largest whole copy that fits, never shrink a pixel
            factor = max(1, min(w // iw, h // ih))
        dw, dh = iw * factor, ih * factor
    elif mode == "stretch":
        return 0, 0, w, h
    elif mode in ("fill", "fit"):
        factor = (max if mode == "fill" else min)(w / iw, h / ih)
        dw, dh = max(1, round(iw * factor)), max(1, round(ih * factor))
    else:
        dw, dh = iw, ih
    return (w - dw) // 2, (h - dh) // 2, dw, dh


def paint(cr, image, mode, scaling, size):
    """Draw directly into the output surface, even for a very wide or tall crop."""
    import cairo
    iw, ih = image.get_width(), image.get_height()
    x, y, w, h = placement((iw, ih), size, mode, scaling)
    cr.save()
    if mode != "tile":
        cr.rectangle(x, y, w, h)
        cr.clip()
        cr.translate(x, y)
        cr.scale(w / iw, h / ih)
    cr.set_source_surface(image)
    pattern = cr.get_source()
    # Repeat the edge colour under the smooth filter so no background bleeds into a fill.
    pattern.set_extend(cairo.EXTEND_REPEAT if mode == "tile" else cairo.EXTEND_PAD)
    if scaling == "pixel" or mode in ("tile", "center"):
        pattern.set_filter(cairo.FILTER_NEAREST)
    elif w <= iw and h <= ih:
        pattern.set_filter(cairo.FILTER_GOOD)  # match swaybg's downsampling on the handheld
    else:
        pattern.set_filter(cairo.FILTER_BEST)
    cr.paint()
    cr.restore()


def render(path, size, source, color, mode, scaling, buffer_scale=1):
    import cairo
    w, h = size
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, w * buffer_scale, h * buffer_scale)
    cr = cairo.Context(surface)
    cr.scale(buffer_scale, buffer_scale)
    cr.set_source_rgb(*current.rgba(color))
    cr.paint()
    if source:
        paint(cr, cairo.ImageSurface.create_from_png(str(source)), mode, scaling, size)
    surface.write_to_png(str(path))


def _revision(source):
    st = os.stat(source)
    return st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size


@lru_cache(maxsize=16)
def _digest(path, revision):
    # Only the bytes contribute to the key. A fresh copy of the same theme is still a hit.
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Wallpaper(NamedTuple):
    tid: str
    theme_hash: str
    color: str
    mode: str
    scaling: str
    image: Path | None
    variants: dict


def snapshot(state):
    state = Path(state)
    env = current.read_env(state / "theme.env")
    if not env.get("WALLPAPER_COLOR"):
        return Wallpaper("handtop-dark", "", "#1e2430", "center", "pixel",
                         STOCK if STOCK.is_file() else None, {})
    image = state / S.WALLPAPER_FILE
    if not image.is_file():
        image = None
        if "WALLPAPER_SCALING" not in env and env.get("WALLPAPER"):  # pre-upgrade state
            image = state / "wallpaper.png"
    variants = {size: state / rel for rel, size in wallpaper_files(state).items()}
    return Wallpaper(env["THEME_ID"], env.get("WALLPAPER_HASH", ""), env["WALLPAPER_COLOR"],
                     env["WALLPAPER_MODE"], env.get("WALLPAPER_SCALING", "smooth"), image, variants)


def _complete(path, size):
    """Reject truncated entries without decompressing the image on a hit."""
    try:
        if path.is_symlink() or dimensions(path) != size:
            return False
        with path.open("rb") as f:
            f.seek(-12, os.SEEK_END)
            return f.read() == bytes.fromhex("00000000 49454e44 ae426082")  # IEND
    except (OSError, ValueError):
        return False


def cached(theme, size, directory=CACHE, buffer_scale=1):
    """Return (finished PNG, cache hit). A failed write never replaces a good entry."""
    tid, theme_hash, color, mode, scaling, image, variants = theme
    if not re.fullmatch(S.ID_RE, tid):
        raise ValueError("invalid theme id")
    source = choose(size, image, variants)
    revision = _revision(source) if source else None
    digest = _digest(source, revision) if source else ""
    key = f"2:{theme_hash}:{color}:{mode}:{scaling}:{digest}:{buffer_scale}"
    token = hashlib.sha256(key.encode()).hexdigest()[:16]
    path = directory / f"{tid}-{token}-{size[0]}x{size[1]}.png"
    if _complete(path, (size[0] * buffer_scale, size[1] * buffer_scale)):
        if time.time() - path.stat().st_mtime > 3600:
            os.utime(path, follow_symlinks=False)
        return path, True
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".render-", delete=False) as tmp:
        name = Path(tmp.name)
    try:
        render(name, size, source, color, mode, scaling, buffer_scale)
        if source and _revision(source) != revision:
            raise OSError("wallpaper changed during rendering")
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)
    return path, False


def prune(directory, active):
    """Keep recent files within both bounds. Never remove a running client's image."""
    files = []
    for path in directory.iterdir():
        if re.fullmatch(r"\.render-[a-z0-9_]{8}", path.name) and time.time() - path.lstat().st_mtime > 86400:
            path.unlink(missing_ok=True)
        if ENTRY.fullmatch(path.name) and not path.is_symlink() and path.is_file():
            st = path.stat()
            files.append((path in active, st.st_mtime_ns, path, st.st_size))
    total = 0
    for i, (keep, _, path, length) in enumerate(sorted(files, reverse=True)):
        if keep or (i < MAX_FILES and total + length <= MAX_BYTES):
            total += length
        else:
            path.unlink(missing_ok=True)
