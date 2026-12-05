"""Draw handtop-seasonal frames without a display (--dump) at pretended dates."""
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1]
W, H = 640, 440
GREY = bytes([0x50] * 3)


@pytest.fixture(scope="module")
def seasonal(tmp_path_factory):
    if not shutil.which("cc") or not shutil.which("wayland-scanner") or subprocess.run(
            ["pkg-config", "--exists", "wayland-client", "wayland-protocols"]).returncode:
        pytest.skip("a C compiler and the Wayland development files are required")
    out = tmp_path_factory.mktemp("seasonal")
    subprocess.run(["make", "-s", "-C", SRC, f"GEN={out}/gen", f"CFLAGS=-O2 -Werror"], check=True, timeout=60)
    binary = out / "handtop-seasonal"
    shutil.move(SRC / "handtop-seasonal", binary)
    return binary


def dump(seasonal, home, when, seconds=3, size=(W, H), **env):
    path = home / "frame.ppm"
    run = subprocess.run([seasonal, "--dump", path, str(size[0]), str(size[1]), str(seconds)],
                         env={"HOME": str(home), "HANDTOP_SEASONAL_NOW": when, "HANDTOP_SEASONAL_SLEIGH": "1",
                              "TZ": "UTC", **env}, timeout=10)
    if run.returncode:
        return None
    data = path.read_bytes()
    return data[len(f"P6\n{size[0]} {size[1]}\n255\n"):]


def pile_height(px, size=(W, H)):
    """Rows of snow at the bottom of the tallest column."""
    w, h = size
    best = 0
    for x in range(w):
        n = 0
        for y in range(h - 1, -1, -1):
            i = 3 * (y * w + x)
            if px[i:i + 3] == GREY:
                break
            n += 1
        best = max(best, n)
    return best


@pytest.fixture
def home(tmp_path):
    return tmp_path


def test_only_in_the_season(seasonal, home):
    for when in ("2026-12-19 23:00", "2026-12-28 00:30", "2026-07-01 12:00", "2026-12-05 12:00"):
        assert dump(seasonal, home, when) is None, when
    for when in ("2026-12-20 00:10", "2026-12-24 12:00", "2026-12-27 06:00"):
        assert dump(seasonal, home, when) is not None, when


def test_pile_grows_to_christmas_then_melts(seasonal, home):
    heights = [pile_height(dump(seasonal, home, f"2026-12-{d} 12:00")) for d in (20, 22, 24, 25, 26, 27)]
    assert heights[0] < heights[1] < heights[2] <= heights[3]
    assert heights[3] > heights[4] > heights[5]
    assert heights[3] <= 12 + 1


def test_snow_and_sleigh_drawn(seasonal, home):
    px = dump(seasonal, home, "2026-12-24 21:00", seconds=4)
    top = px[:3 * W * H // 3]
    assert any(top[i:i + 3] != GREY for i in range(0, len(top), 3))       # flakes or the sleigh
    assert bytes.fromhex("e0352b") in px or any(px[i] > 0x80 and px[i + 1] < 0x50 for i in range(0, len(px), 3))


def test_off_switch_and_theme_effect(seasonal, home):
    (home / ".config/rg35xxh").mkdir(parents=True)
    (home / ".config/rg35xxh/seasonal").write_text("off\n")
    assert dump(seasonal, home, "2026-12-24 12:00") is None
    theme = home / ".local/state/rg35xxh/theme"
    theme.mkdir(parents=True)
    (theme / "theme.env").write_text("THEME_ID='x'\nEFFECTS='snow'\n")
    assert dump(seasonal, home, "2026-06-01 12:00") is not None           # the theme's own snow
    assert dump(seasonal, home, "2026-12-24 12:00") is not None


def test_no_greeting_from_a_dump(seasonal, home):
    assert dump(seasonal, home, "2026-12-25 09:00") is not None
    assert not (home / ".local/state/rg35xxh/seasonal-greeted").exists()


def test_bigger_screens(seasonal, home):
    for size in ((720, 690), (1280, 690), (480, 610)):
        assert dump(seasonal, home, "2026-12-25 12:00", size=size) is not None


def test_sleigh_moonlit_on_dark_themes(seasonal, home):
    theme = home / ".local/state/rg35xxh/theme"
    theme.mkdir(parents=True)
    def sleigh_pixels(base):
        (theme / "theme.env").write_text(f"THEME_ID='x'\nTHEME_BASE='{base}'\n")
        px = dump(seasonal, home, "2026-12-24 21:00", seconds=4)
        top = px[:3 * W * 90]                                            # the sleigh flies up here
        return {top[i:i + 3] for i in range(0, len(top), 3)}
    dark, light = sleigh_pixels("dark"), sleigh_pixels("light")
    def near(pixels, rgb):                                              # over the grey background
        return any(all(abs(p[c] - rgb[c]) <= 6 for c in range(3)) for p in pixels)
    moonlit, silhouette = (190, 201, 218), (31, 34, 41)
    assert near(dark, moonlit) and not near(dark, silhouette)
    assert near(light, silhouette) and not near(light, moonlit)
