"""Per-output artwork, scaling, cache and session hand-off. No display or hardware needed."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
import zipfile

import pytest

from conftest import REPO, minimal, png, write_theme
from handtop_theme import builtin, current, customize, display, package, render, theme
from handtop_theme import schema as S
from handtop_theme import wallpaper as wp


def test_scaling_default_and_builtins(tmp_path, builtins):
    for tid in builtin.IDS:
        t = theme.load(os.path.join(builtins, tid), builtins)
        assert not t.problems
        smooth = tid in ("handtop-glass", "handtop-signal")
        assert t.wallpaper_scaling == ("smooth" if smooth else "pixel"), tid
    t = theme.load(write_theme(tmp_path, minimal()), builtins)
    assert t.wallpaper_scaling == "smooth"  # even on a pixel base


@pytest.mark.parametrize("value", [None, "nearest", "PIXEL", 1, [], {}])
def test_refuse_bad_scaling_on_import(tmp_path, builtins, value):
    archive = tmp_path / "bad.handtop-theme"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("theme.json", json.dumps(minimal(wallpaper_scaling=value)))
    with pytest.raises(theme.ThemeError, match="wallpaper_scaling"):
        package.import_theme(archive, tmp_path / "user", builtins, decode=False)
    assert not (tmp_path / "user/my-blue").exists()


@pytest.mark.parametrize("kind", S.WALLPAPER_SCALING)
def test_scaling_round_trip_and_snapshot(tmp_path, builtins, ops, kind):
    path = write_theme(tmp_path, minimal(wallpaper_scaling=kind, wallpaper={"image": S.WALLPAPER_FILE}),
                       {S.WALLPAPER_FILE: png(8, 6), S.wallpaper_file((3, 5)): png(3, 5)})
    archive = package.export_theme(path, tmp_path / "theme.handtop-theme", builtins)
    user = tmp_path / "user"
    t = package.import_theme(archive, user, builtins, decode=False)
    assert t.wallpaper_scaling == kind
    dup = package.duplicate(t.path, "copy", "Copy", user, builtins)
    assert customize.preview_theme(dup, {}, accent="#d70a53").wallpaper_scaling == kind
    customize.customize(dup.path, accent="#d70a53")
    state = render.render(theme.load(dup.path, builtins), tmp_path / "state", ops, ())
    package.delete("copy", user)
    applied = wp.snapshot(state)
    assert applied.scaling == kind and applied.tid == "copy"
    assert applied.image.read_bytes() == png(8, 6)
    assert applied.variants[(3, 5)].read_bytes() == png(3, 5)


def test_composition(tmp_path):
    default = tmp_path / "wallpaper.png"
    default.write_bytes(png(64, 48))
    variants = {(160, 90): "wide", (80, 80): "square", (60, 100): "portrait", (320, 180): "large"}
    assert wp.choose((1280, 960), default, variants) == default
    assert wp.choose((160, 90), default, variants) == "wide"
    assert wp.choose((2560, 1080), default, variants) == "large"
    assert wp.choose((1080, 1920), default, variants) == "portrait"
    assert wp.choose((720, 720), default, variants) == "square"
    assert wp.choose((800, 750), None, variants) == "square"
    assert wp.choose((800, 750), None, {}) is None


@pytest.mark.parametrize("target,fill,fit", [
    ((1920, 1080), (0, -180, 1920, 1440), (320, 60, 1280, 960)),
    ((1080, 1920), (-740, 0, 2560, 1920), (220, 720, 640, 480)),
    ((2560, 1080), (0, -420, 2560, 1920), (640, 60, 1280, 960)),
    ((720, 480), (-280, -240, 1280, 960), (40, 0, 640, 480)),
    ((319, 239), (-161, -121, 640, 480), (-161, -121, 640, 480)),
])
def test_integer_placement(target, fill, fit):
    assert wp.placement((640, 480), target, "fill", "pixel") == fill
    assert wp.placement((640, 480), target, "fit", "pixel") == fit
    assert wp.placement((640, 480), target, "center", "pixel") == fit


def test_transformed_outputs():
    mode = {"width": 3840, "height": 2160, "current": True}
    screen = dict(enabled=True, modes=[{"current": False}, mode], scale=2)
    outs = [dict(screen, name="normal"), dict(screen, name="portrait", transform="90"),
            dict(screen, name="flipped", transform="flipped-270", scale=1.5),
            dict(screen, name="off", enabled=False)]
    sizes = wp.output_sizes(outs)
    assert sizes == {"normal": ((1920, 1080), 2), "portrait": ((1080, 1920), 2),
                     "flipped": ((1440, 2560), 2)}
    assert wp.placement((640, 480), sizes["normal"][0], "fill", "pixel") == (0, -180, 1920, 1440)
    with pytest.raises(ValueError):
        wp.output_sizes([dict(screen, name="unknown", modes=[])])


def pattern(tmp_path):
    cairo = pytest.importorskip("cairo")
    path = tmp_path / "pattern.png"
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, 3, 2)
    cr = cairo.Context(s)
    for y in range(2):
        for x in range(3):
            cr.set_source_rgb(x / 2, y, (x + y) % 2)
            cr.rectangle(x, y, 1, 1)
            cr.fill()
    s.write_to_png(str(path))
    return path


def pixels(path):
    import cairo
    s = cairo.ImageSurface.create_from_png(str(path))
    data = s.get_data()
    return [[int.from_bytes(data[i:i+4], sys.byteorder) & 0xffffff
             for i in range(row, row + 4 * s.get_width(), 4)]
            for row in range(0, len(data), s.get_stride())]


@pytest.mark.parametrize("factor", [1, 2, 3, 4, 5, 6, 7, 10])
def test_every_pixel_becomes_a_square(tmp_path, factor):
    src = pattern(tmp_path)
    dest = tmp_path / "out.png"
    wp.render(dest, (3 * factor, 2 * factor), src, "#123456", "fill", "pixel")
    expected = [[p for p in row for _ in range(factor)] for row in pixels(src) for _ in range(factor)]
    assert pixels(dest) == expected


def test_fit_fill_tile_and_smooth(tmp_path):
    src = pattern(tmp_path)
    dest = tmp_path / "out.png"
    original = pixels(src)
    wp.render(dest, (10, 10), src, "#123456", "fit", "pixel")
    assert pixels(dest) == [[original[(y-2)//3][x//3] if 2 <= y < 8 and x < 9 else 0x123456
                             for x in range(10)] for y in range(10)]
    wp.render(dest, (9, 10), src, "#123456", "fill", "pixel")
    assert pixels(dest) == [[original[y//5][(x+3)//5] for x in range(9)] for y in range(10)]
    wp.render(dest, (10, 10), src, "#123456", "tile", "pixel")
    assert pixels(dest) == [[original[y % 2][x % 3] for x in range(10)] for y in range(10)]
    wp.render(dest, (9, 6), src, "#123456", "fill", "smooth")
    assert set(sum(pixels(dest), [])) - set(sum(original, []))
    assert wp.placement((3, 2), (12, 10), "center", "smooth") == (4, 4, 3, 2)
    assert wp.placement((3, 2), (12, 10), "stretch", "smooth") == (0, 0, 12, 10)
    wp.render(dest, (3, 2), None, "#123456", "center", "pixel")
    assert pixels(dest) == [[0x123456] * 3] * 2


def test_cache_contents_invalidation_and_scale(tmp_path, monkeypatch):
    src = pattern(tmp_path)
    item = wp.Wallpaper("mine", "hash", "#123456", "fit", "pixel", src, {})
    def fetch(wall=item, size=(10, 10), scale=1):
        return wp.cached(wall, size, tmp_path, scale)
    path, hit = fetch()
    assert not hit and wp.ENTRY.fullmatch(path.name) and path.name.endswith("-10x10.png")
    with monkeypatch.context() as m:
        m.setattr(wp, "render", lambda *a: pytest.fail("cache hit redrew image"))
        assert fetch() == (path, True)
    path.write_bytes(path.read_bytes()[:-12])
    assert fetch() == (path, False)
    doubled = fetch(scale=2)[0]
    assert pixels(doubled) == [[p for p in row for _ in range(2)] for row in pixels(path) for _ in range(2)]
    others = [fetch(item._replace(**change))[0] for change in
              ({"theme_hash": "new"}, {"mode": "fill"}, {"scaling": "smooth"}, {"color": "#123457"})]
    t = src.stat().st_mtime_ns
    src.write_bytes(png(3, 2))
    os.utime(src, ns=(t, t))
    assert len({path, doubled, *others, fetch(size=(5, 5))[0], fetch()[0]}) == 8


def test_failed_write_and_bounded_cache(tmp_path, monkeypatch):
    def interrupted(path, *args):
        path.write_bytes(b"unfinished")
        raise OSError("disk full")
    monkeypatch.setattr(wp, "render", interrupted)
    with pytest.raises(OSError, match="disk full"):
        wp.cached(wp.Wallpaper("mine", "", "#123456", "fit", "smooth", None, {}), (4, 3), tmp_path)
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(wp, "MAX_FILES", 3)
    monkeypatch.setattr(wp, "MAX_BYTES", 8)
    files = [tmp_path / f"mine-0123456789abcdef-{n}x1.png" for n in range(1, 7)]
    for n, path in enumerate(files):
        path.write_bytes(b"1234")
        os.utime(path, (n, n))
    extra = tmp_path / "user.png"
    extra.touch()
    wp.prune(tmp_path, {files[0]})
    assert set(tmp_path.iterdir()) == {files[0], files[-1], extra}


@pytest.fixture
def session(monkeypatch, tmp_path):
    loader = importlib.machinery.SourceFileLoader("session", str(Path(REPO) / "overlay/usr/local/bin/rg35xxh-wallpaper"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    monkeypatch.setattr(wp, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(current, "STATE", str(tmp_path / "state"))
    monkeypatch.setattr(mod, "outputs", lambda: {"A": ((800, 600), 1), "B": ((640, 480), 1)})
    return mod


def test_session_handoff_and_coalescing(session, monkeypatch):
    events = []
    def start(name, args, replacing):
        assert args == ["-i", f"{name}.png", "-m", "center"]
        assert replacing == (name == "A")
        events.append(f"ready {name}")
        return SimpleNamespace(poll=lambda: None, name=name)
    monkeypatch.setattr(session, "start", start)
    monkeypatch.setattr(session, "stop", lambda child: events.append(f"stop {child.name}"))
    monkeypatch.setattr(session, "prepare", lambda t, size, scale: "A.png" if size[0] == 800 else "B.png")
    clients = {"A": ("before.png", SimpleNamespace(name="old")), "gone": (None, SimpleNamespace(name="gone"))}
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as requests:
        monkeypatch.setenv("WAYLAND_DISPLAY", f"test-{os.getpid()}")
        requests.bind(display.wallpaper_address())
        assert display.refresh_wallpaper()
        session.refresh(clients, requests)
        assert events == []  # new request during render, discard stale result
        requests.recv(64)
        session.refresh(clients, requests)
        session.refresh(clients, requests)
        assert events == ["ready A", "stop old", "ready B", "stop gone"]
        assert set(clients) == {"A", "B"}
        monkeypatch.setattr(session, "prepare", lambda *a: "changed.png")
        def fail(*args):
            raise OSError("failed")
        monkeypatch.setattr(session, "start", fail)
        session.refresh(clients, requests)
        monkeypatch.setattr(session, "prepare", fail)
        session.refresh(clients, requests)
        monkeypatch.setattr(session, "outputs", fail)
        session.refresh(clients, requests)
        assert len(events) == 4  # old clients survive failures


@pytest.mark.parametrize("buffered", [False, True])
def test_only_retire_after_a_buffered_commit(session, monkeypatch, buffered):
    read_fd, write_fd = os.pipe()
    child = SimpleNamespace(stderr=os.fdopen(read_fd, "rb"), poll=lambda: None)
    stopped = []
    monkeypatch.setattr(session.subprocess, "Popen", lambda *a, **k: child)
    monkeypatch.setattr(session, "stop", stopped.append)
    with child.stderr, os.fdopen(write_fd, "wb") as stream:
        stream.write(b"wl_surface@3.commit()\nwl_display@1.delete_id(4)\n")
        if buffered:
            stream.write(b"wl_surface@3.attach(wl_buffer@9, 0, 0)\nwl_surface@3.commit()\n"
                         b"wl_display@1.delete_id(9)\n")
        stream.close()
        if buffered:
            assert session.start("A", [], True) is child
            assert not stopped
        else:
            with pytest.raises(RuntimeError, match="did not present"):
                session.start("A", [], True)
            assert stopped == [child]
