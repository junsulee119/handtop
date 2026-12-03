"""Wallpaper assets, size selection and fallback."""
import os
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from conftest import REPO, minimal, png, write_theme
from handtop_theme import builtin, current, customize, display, package, render, theme
from handtop_theme import schema as S


def test_all_builtins_cover_profile_sizes(builtins):
    sizes = {(720, 480)}
    for path in (Path(REPO) / "ports/profiles/models").glob("*.toml"):
        mode = tomllib.loads(path.read_text(encoding="utf-8"))["display"]
        sizes.add((mode["width"], mode["height"]))
    sizes.discard(display.DEFAULT_SIZE)
    for tid in builtin.IDS:
        t = theme.load(os.path.join(builtins, tid), builtins)
        assert t.problems == [], tid
        assert t.wallpaper_variants.keys() >= sizes, tid
        assert t.wallpaper_for(display.DEFAULT_SIZE) == t.wallpaper["image"], tid
        assert t.wallpaper_for((800, 600)) == t.wallpaper["image"], tid


@pytest.mark.parametrize("size,min_width", [((640, 480), 150), ((720, 480), 176),
                                           ((720, 720), 176), ((800, 600), 203)])
def test_render_for_internal_mode(tmp_path, builtins, ops, monkeypatch, size, min_width):
    monkeypatch.setattr(render, "screen_size", lambda: size)
    t = theme.load(os.path.join(builtins, "handtop-light"), builtins)
    out = Path(render.render(t, tmp_path / "theme", ops))
    assert (out / "wallpaper.png").read_bytes() == Path(t.wallpaper_for(size)).read_bytes()
    assert f"min-width: {min_width}px;" in (out / "wlogout.css").read_text()
    assert current.read_env(out / "theme.env")["WALLPAPER_MODE"] == "center"


def test_variant_only_wallpaper_has_solid_fallback(tmp_path, builtins, ops, monkeypatch):
    size = (720, 720)
    t = theme.load(os.path.join(builtins, "handtop-high-contrast"), builtins)
    monkeypatch.setattr(render, "screen_size", lambda: size)
    out = Path(render.render(t, tmp_path / "theme", ops))
    assert (out / "wallpaper.png").read_bytes() == Path(t.wallpaper_variants[size]).read_bytes()
    monkeypatch.setattr(render, "screen_size", lambda: display.DEFAULT_SIZE)
    render.render(t, out, ops)
    assert not (out / "wallpaper.png").exists()
    env = current.read_env(out / "theme.env")
    assert env["WALLPAPER"] == "" and env["WALLPAPER_COLOR"] == "#000000"


def test_single_wallpaper_archive_keeps_image_and_mode(tmp_path, builtins, ops, monkeypatch):
    data = minimal(wallpaper={"image": S.WALLPAPER_FILE, "mode": "fit"})
    image = png(100, 200)
    path = write_theme(str(tmp_path), data, {S.WALLPAPER_FILE: image})
    archive = package.export_theme(path, tmp_path / "single.handtop-theme", builtins)
    t = package.import_theme(archive, tmp_path / "import", builtins, decode=False)
    monkeypatch.setattr(render, "screen_size", lambda: (720, 720))
    out = Path(render.render(t, tmp_path / "theme", ops))
    assert (out / "wallpaper.png").read_bytes() == image
    assert current.read_env(out / "theme.env")["WALLPAPER_MODE"] == "fit"
    assert t.wallpaper_variants == {}


def test_wrong_variant_dimensions_are_rejected(tmp_path, builtins):
    rel = S.wallpaper_file((720, 720))
    path = write_theme(str(tmp_path), minimal(), {rel: png(720, 480)})
    t = theme.load(path, builtins)
    assert [(p.where, p.message) for p in t.errors] == [(rel, "is 720x480, must be 720x720")]


def test_bad_builtin_variant_keeps_legacy_wallpaper(tmp_path, builtins):
    data = minimal(id="handtop-glass", wallpaper={"image": S.WALLPAPER_FILE, "mode": "fill"})
    rel = S.wallpaper_file((720, 720))
    path = write_theme(str(tmp_path), data, {S.WALLPAPER_FILE: png(640, 480), rel: png(640, 480)})
    t = theme.load(path, builtins)
    assert not t.errors and [p.where for p in t.problems] == [rel]
    assert t.wallpaper_for((720, 720)) == os.path.join(path, S.WALLPAPER_FILE)


def test_new_background_drops_wallpaper_variants(tmp_path, builtins):
    t = package.duplicate(os.path.join(builtins, "handtop-dark"), "my-copy", "Copy",
                          tmp_path / "themes", builtins)
    size = (720, 720)
    assert t.wallpaper_for(size) == t.wallpaper_variants[size]
    new_bg = "#eceff4"
    preview = customize.preview_theme(t, {}, background=new_bg)
    assert preview.wallpaper_for(size) is None and t.wallpaper_for(size)
    customize.customize(t.path, background=new_bg)
    assert theme.load(t.path, builtins).wallpaper_for(size) is None


def test_preview_picks_the_canvas_at_the_requested_size(tmp_path, builtins):
    pytest.importorskip("cairo")
    from handtop_theme import preview

    square = (720, 720)
    path = write_theme(str(tmp_path), minimal(wallpaper={"image": S.WALLPAPER_FILE}),
                       {S.WALLPAPER_FILE: png(640, 480),
                        S.wallpaper_file(square): png(*square, (0, 255, 0, 255))})
    t = theme.load(path, builtins)
    legacy = preview.draw(t, 352, 264)
    scaled = preview.draw(t, 396, 396, screen=square)
    assert tuple(legacy.get_data()[:4]) == (0, 0, 255, 255)
    assert tuple(scaled.get_data()[:4]) == (0, 255, 0, 255)


def test_display_helper_and_missing_module(monkeypatch, capsys):
    module = "handtop_profile.display"
    helper = ModuleType(module)
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")

    def internal_size():
        assert os.environ["HANDTOP_INTERNAL_OUTPUT"] == "HEADLESS-1"
        return 720, 720

    helper.internal_size = internal_size
    monkeypatch.setattr(sys, "path", sys.path.copy())
    try:
        display.screen_size.cache_clear()
        monkeypatch.setitem(sys.modules, module, helper)
        assert display.screen_size() == (720, 720)
        display.screen_size.cache_clear()
        monkeypatch.setitem(sys.modules, module, None)
        assert display.screen_size() == display.DEFAULT_SIZE
        assert display.screen_size() == display.DEFAULT_SIZE
        assert capsys.readouterr().err.count("using 640x480") == 1
    finally:
        display.screen_size.cache_clear()
