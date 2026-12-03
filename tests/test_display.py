"""Unit tests for the Display app's layout code (overlay/usr/local/bin/rg35xxh-display), with
wlr-randr and notify-send replaced: nothing touches a real output. Run from the repo:
python3 -m pytest -q tests. The cases come from the codebase audit of 2026-10-30 (M09, M10)."""
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

BIN = Path(__file__).resolve().parents[1] / "overlay/usr/local/bin"


def load_app(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    app = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(app)
    return app


display = load_app("rg35xxh-display")


def monitor(w, h, scale=1.0, transform="normal"):
    return {"name": "HDMI-A-1", "enabled": True, "scale": scale, "transform": transform,
            "position": {"x": 0, "y": 0},
            "modes": [{"width": w, "height": h, "refresh": 60.0, "current": True}]}


def handheld(w=640, h=480, *, connector=None):
    return {"name": connector or display.INTERNAL, "enabled": True, "scale": 1.0, "transform": "normal",
            "position": {"x": 0, "y": 0},
            "modes": [{"width": w, "height": h, "refresh": 60.0, "current": True, "preferred": True}]}


# ---- M09: the extend layout uses the monitor's size in layout coordinates
def test_logical_size():
    md = {"width": 3840, "height": 2160}
    assert display.logical_size(monitor(3840, 2160), md) == (3840, 2160)
    assert display.logical_size(monitor(3840, 2160, scale=2), md) == (1920, 1080)
    assert display.logical_size(monitor(3840, 2160, scale=1.5), md) == (2560, 1440)
    assert display.logical_size(monitor(3840, 2160, scale=2, transform="90"), md) == (1080, 1920)
    assert display.logical_size(monitor(3840, 2160, transform="flipped-270"), md) == (2160, 3840)


def layout_calls(monkeypatch, tmp_path, mon, panel, layout="extend", *, osk=False, picker=False):
    outs = {panel["name"]: panel}
    if mon is not None:
        outs[mon["name"]] = mon
    flag = tmp_path / "picker"
    if picker:
        flag.touch()
    calls = []
    monkeypatch.setattr(display, "outputs", lambda timeout=5: outs)
    monkeypatch.setattr(display, "randr", lambda *a: calls.append(a))
    monkeypatch.setattr(display, "mode", lambda: layout)
    monkeypatch.setattr(display, "PICKER_FLAG", str(flag))
    monkeypatch.setattr(display, "saved_spec", lambda ext: None)
    display._apply(osk=osk)
    return calls


@pytest.mark.parametrize("width,height,position", [(640, 480, "640,1080"),
                                                   (720, 720, "600,1080"),
                                                   (720, 480, "600,1080")])
def test_extend_places_handheld_below_a_scaled_monitor(monkeypatch, tmp_path, width, height, position):
    # A 4K monitor at scale 2 occupies 1920x1080 in the layout.
    panel = handheld(width, height)
    calls = layout_calls(monkeypatch, tmp_path, monitor(3840, 2160, scale=2), panel)
    assert calls[-1] == ("--output", display.INTERNAL, "--on", "--mode", f"{width}x{height}@60.000Hz",
                         "--pos", position)


def test_extend_at_scale_1_unchanged(monkeypatch, tmp_path):
    calls = layout_calls(monkeypatch, tmp_path, monitor(1920, 1080), handheld())
    assert calls[-1][-1] == "640,1080"


def test_extend_uses_preferred_mode_instead_of_current(monkeypatch, tmp_path):
    panel = handheld(720, 720)
    panel["modes"][0]["current"] = False
    panel["modes"].insert(0, {"width": 640, "height": 480, "refresh": 59.98, "current": True})
    calls = layout_calls(monkeypatch, tmp_path, monitor(1920, 1080), panel)
    assert calls[-1] == ("--output", display.INTERNAL, "--on", "--mode", "720x720@60.000Hz",
                         "--pos", "600,1080")


@pytest.mark.parametrize("width,height", [(640, 480), (720, 720), (720, 480)])
def test_mirror_matches_panel_resolution_at_shared_origin(monkeypatch, tmp_path, width, height):
    calls = layout_calls(monkeypatch, tmp_path, monitor(width, height), handheld(width, height), "mirror")
    assert calls == [("--output", "HDMI-A-1", "--on", "--mode", f"{width}x{height}", "--pos", "0,0"),
                     ("--output", display.INTERNAL, "--on", "--mode", f"{width}x{height}@60.000Hz", "--pos", "0,0")]


def test_picker_keeps_native_panel_on_before_turning_monitor_off(monkeypatch, tmp_path):
    calls = layout_calls(monkeypatch, tmp_path, monitor(1920, 1080), handheld(720, 480), picker=True)
    assert calls == [("--output", display.INTERNAL, "--on", "--mode", "720x480@60.000Hz", "--pos", "0,0"),
                     ("--output", "HDMI-A-1", "--off")]


def test_no_preferred_mode_leaves_mode_selection_to_compositor(monkeypatch, tmp_path):
    panel = handheld(720, 720)
    panel["modes"][0]["preferred"] = False
    calls = layout_calls(monkeypatch, tmp_path, None, panel)
    assert calls == [("--output", display.INTERNAL, "--on", "--pos", "0,0")]


def test_monitor_only_wakes_native_panel_for_keyboard(monkeypatch, tmp_path):
    mon = monitor(1920, 1080)
    panel = handheld()
    calls = layout_calls(monkeypatch, tmp_path, mon, panel, "monitor")
    assert calls[-1] == ("--output", display.INTERNAL, "--off")
    calls = layout_calls(monkeypatch, tmp_path, mon, panel, "monitor", osk=True)
    assert calls[-1] == ("--output", display.INTERNAL, "--on", "--mode", "640x480@60.000Hz",
                         "--pos", "4000,0")


def test_check_recovers_native_panel_when_monitor_stays_off(monkeypatch, tmp_path):
    mon = monitor(1920, 1080)
    mon["enabled"] = False
    panel = handheld(720, 720)
    outs = {mon["name"]: mon, panel["name"]: panel}
    calls, notifications = [], []
    monkeypatch.setattr(display, "outputs", lambda timeout=5: outs)
    monkeypatch.setattr(display, "randr", lambda *a: calls.append(a))
    monkeypatch.setattr(display, "mode", lambda: "extend")
    monkeypatch.setattr(display, "PICKER_FLAG", str(tmp_path / "picker"))
    monkeypatch.setattr(display, "log", lambda msg: None)
    monkeypatch.setattr(display, "notify_later", lambda text, **kwargs: notifications.append(text))
    display.check("mode refused")
    assert calls == [("--output", "HDMI-A-1", "--on", "--mode", "1920x1080@60.000Hz"),
                     ("--output", display.INTERNAL, "--on", "--mode", "720x720@60.000Hz", "--pos", "0,0")]
    assert "Handheld screen stays on" in notifications[0]


def test_pointer_layout_uses_the_same_size(monkeypatch, tmp_path):
    out = tmp_path / "layout"
    monkeypatch.setattr(display, "POINTER_LAYOUT", str(out))
    monkeypatch.setattr(display, "outputs", lambda timeout=5: {"HDMI-A-1": monitor(3840, 2160, scale=2, transform="90")})
    display.write_pointer_layout()
    (rect,) = json.loads(out.read_text())
    assert (rect["w"], rect["h"]) == (1080, 1920)


def test_pointer_speed_uses_panel_diagonal_when_panel_is_off():
    mon = monitor(1920, 1080)
    for size, factor in [((640, 480), 2.754), ((720, 720), 2.163)]:
        panel = handheld(*size)
        panel["enabled"] = panel["modes"][0]["current"] = False
        (rect,) = display._rects({mon["name"]: mon, panel["name"]: panel})
        assert rect["scale"] == factor


def test_picker_keeps_baseline_geometry_and_uses_extra_space():
    baseline = display.PickerLayout(640, 480)
    assert baseline.card_rect(2) == (428, 84, 188, 150)
    assert baseline.res_list == (24, 262, 262, 140)
    assert baseline.rate_list == (298, 262, 196, 140)
    assert baseline.test == (506, 262, 110, 40)
    assert baseline.close == (512, 410, 104, 40)
    assert baseline.box == (100, 136, 440, 208)
    wide = display.PickerLayout(720, 480)
    square = display.PickerLayout(720, 720)
    assert wide.card_rect(2)[2] > baseline.card_rect(2)[2]
    assert wide.res_list[2] > baseline.res_list[2]
    assert wide.rate_list[2] > baseline.rate_list[2]
    assert square.res_list[3] > wide.res_list[3]
    assert square.close == (592, 650, 104, 40)
    assert square.box == (140, 256, 440, 208)


def test_profile_connector_and_fallback_size(monkeypatch):
    helper = ModuleType("handtop_profile.display")
    helper.internal_output = lambda: "HEADLESS-1"
    helper.internal_size = lambda outputs=None: (720, 720)
    monkeypatch.setitem(sys.modules, "handtop_profile.display", helper)

    app = load_app("rg35xxh-display")
    panel = handheld(720, 480, connector="HEADLESS-1")
    mon = monitor(1920, 1080)
    outs = {panel["name"]: panel, mon["name"]: mon}
    assert app.INTERNAL == "HEADLESS-1"
    assert app.external(outs) is mon
    assert app.mirror_size(outs) == "720x480"
    assert app.mirror_size({}) == "720x720"

    chooser = load_app("rg35xxh-external-controller")
    names = ["HDMI-A-1", "HEADLESS-1"]
    screen = SimpleNamespace(get_monitor_plug_name=names.__getitem__)
    gdk_display = SimpleNamespace(get_default_screen=lambda: screen,
                                  get_n_monitors=lambda: len(names),
                                  get_monitor=lambda i: SimpleNamespace(
                                      get_geometry=lambda: SimpleNamespace(width=720, height=480)))
    assert chooser.window_size(gdk_display) == (720, 440)
    names.pop()
    assert chooser.window_size(gdk_display) == (720, 680)


def test_missing_profile_helper_uses_baseline_once(monkeypatch, capsys):
    monkeypatch.delenv("HANDTOP_INTERNAL_OUTPUT", raising=False)
    monkeypatch.setitem(sys.modules, "handtop_profile.display", None)
    app = load_app("rg35xxh-display")
    assert app.INTERNAL == "DSI-1"
    assert app.mirror_size({}) == app.mirror_size({}) == "640x480"
    assert capsys.readouterr().err.count("display profile helper unavailable") == 1


# ---- M10: external commands have a time limit and never raise
def test_stuck_commands_time_out_and_do_not_raise(monkeypatch):
    seen = []

    def run(cmd, **kw):
        seen.append((cmd[0], kw.get("timeout")))
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(display.subprocess, "run", run)
    display.randr("--output", "HDMI-A-1", "--off")
    display.notify("hello")
    assert seen == [("wlr-randr", 5), ("notify-send", 3)]


def test_missing_notify_send_does_not_raise(monkeypatch):
    def run(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(display.subprocess, "run", run)
    display.notify("hello")
