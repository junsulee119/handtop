"""Draw sample boot frames without opening the framebuffer or journal."""
import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

JOURNAL = (b"Starting alpha.service - Alpha service...\n"
           b"Started beta.service - Boot process completed.\n"
           b"Failed to start gamma.service - Some long message that goes across the whole "
           b"available width in the boot log.\n")
LEGACY_SHA256 = "910ec3d63d365160d573676fd81f2cd7171a1a3cb993eba2ed005d2b5ccd786a"


@pytest.fixture(scope="module")
def splash(tmp_path_factory):
    cc = shutil.which("cc")
    if not cc:
        pytest.skip("a C compiler is required")
    binary = tmp_path_factory.mktemp("bootsplash") / "rg35xxh-bootsplash"
    source = Path(__file__).resolve().parents[1] / "rg35xxh-bootsplash.c"
    subprocess.run([cc, "-O2", "-Wall", "-Wextra", "-Werror", "-o", binary, source],
                   check=True, timeout=30)
    return binary


def dump(splash, path, size=(), frame=9):
    subprocess.run([splash, "--dump", path, str(frame), *map(str, size)],
                   input=JOURNAL, check=True, timeout=5)
    return path.read_bytes()


def test_legacy_frame_is_identical(splash, tmp_path):
    out = tmp_path / "frame.ppm"
    baseline = dump(splash, out)
    assert hashlib.sha256(baseline).hexdigest() == LEGACY_SHA256
    assert dump(splash, out, (640, 480)) == baseline
    assert dump(splash, out, (800, 600)) == baseline


@pytest.mark.parametrize("size,log_edge", [((720, 480), 424), ((720, 720), 664)])
def test_native_layout_fills_generated_canvas(splash, tmp_path, size, log_edge):
    out = tmp_path / "frame.ppm"
    raw = dump(splash, out, size)
    header = f"P6\n{size[0]} {size[1]}\n255\n".encode()
    assert raw.startswith(header) and len(raw) - len(header) == size[0] * size[1] * 3
    # The box reaches the new right/bottom margins on the full native canvas.
    offset = len(header) + (log_edge * size[0] + 696 - 8) * 3
    assert raw[offset:offset + 3] == bytes.fromhex("333a48")
    assert dump(splash, out, size, frame=10) != raw


def test_christmas_snow_only_on_the_background(splash, tmp_path, monkeypatch):
    plain = dump(splash, tmp_path / "plain.ppm")
    monkeypatch.setenv("HANDTOP_SEASONAL_NOW", "2026-12-24 08:00")
    snowy = dump(splash, tmp_path / "snow.ppm")
    assert len(snowy) == len(plain) and snowy != plain
    header = len(b"P6\n640 480\n255\n")
    bg, flake = bytes.fromhex("1e2430"), bytes.fromhex("eaf0f8")
    for i in range(header, len(plain), 3):
        if plain[i:i + 3] != snowy[i:i + 3]:
            assert plain[i:i + 3] == bg and snowy[i:i + 3] == flake
    monkeypatch.setenv("HANDTOP_SEASONAL_NOW", "2026-12-23 08:00")
    assert dump(splash, tmp_path / "eve.ppm") == plain
