"""Host-side tests of the Display app's layout, rotation and mode confirmation."""
import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
from copy import deepcopy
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


@pytest.fixture(autouse=True)
def display_files(monkeypatch, tmp_path):
    for name in ("MODES_FILE", "MIRROR_STATE", "POINTER_LAYOUT", "PICKER_FLAG", "PICKER_PID", "OSK_FLAG", "LOG"):
        monkeypatch.setattr(display, name, str(tmp_path / name))
    monkeypatch.setenv("LABWC_PID", "test-session")


def monitor(w, h, scale=1.0, transform="normal"):
    return {"name": "HDMI-A-1", "make": "Test", "model": "Monitor", "serial": "01",
            "enabled": True, "scale": scale, "transform": transform,
            "position": {"x": 0, "y": 0},
            "modes": [{"width": w, "height": h, "refresh": 60.0, "current": True}]}


def handheld(w=640, h=480, *, connector=None, transform="normal"):
    return {"name": connector or display.INTERNAL, "enabled": True, "scale": 1.0, "transform": transform,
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


@pytest.mark.parametrize("transform,size", [
    ("normal", (1920, 1080)), ("90", (1080, 1920)), ("180", (1920, 1080)), ("270", (1080, 1920)),
    ("flipped", (1920, 1080)), ("flipped-90", (1080, 1920)), ("flipped-180", (1920, 1080)),
    ("flipped-270", (1080, 1920)),
])
def test_logical_size_for_each_rotation(transform, size):
    ext = monitor(1920, 1080, transform=transform)
    assert display.logical_size(ext, display.current_mode(ext)) == size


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
    monkeypatch.setattr(display, "picker_open", flag.exists)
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
    assert calls == [("--output", "HDMI-A-1", "--on", "--mode", f"{width}x{height}", "--transform", "normal",
                      "--pos", "0,0"),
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


def test_apply_recovers_native_panel_when_monitor_stays_off(monkeypatch):
    mon = monitor(1920, 1080)
    mon["enabled"] = False
    panel = handheld(720, 720)
    outs = {mon["name"]: mon, panel["name"]: panel}
    calls, notifications = [], []
    monkeypatch.setattr(display, "outputs", lambda timeout=5: outs)
    monkeypatch.setattr(display, "randr", lambda *a: calls.append(a))
    monkeypatch.setattr(display, "mode", lambda: "extend")
    monkeypatch.setattr(display, "log", lambda msg: None)
    monkeypatch.setattr(display, "notify_later", lambda text, **kwargs: notifications.append(text))
    display._apply()
    expected = ("--output", "HDMI-A-1", "--on", "--mode", "1920x1080@60.000Hz", "--pos", "0,0")
    assert calls == [expected, expected,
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


def test_picker_fits_five_rows_and_rotation_at_640x480_and_uses_extra_space():
    baseline = display.PickerLayout(640, 480)
    assert baseline.card_rect(2) == (428, 64, 188, 150)
    assert baseline.res_list == (24, 238, 262, 140)
    assert baseline.rate_list == (298, 238, 196, 140)
    assert baseline.test == (506, 238, 110, 40)
    assert baseline.close == (512, 428, 104, 40)
    assert baseline.rotation_rect(0) == (144, 386, 112, 34)
    assert baseline.rotation_rect(3) == (504, 386, 112, 34)
    assert baseline.box == (100, 136, 440, 208)
    wide = display.PickerLayout(720, 480)
    square = display.PickerLayout(720, 720)
    assert wide.card_rect(2)[2] > baseline.card_rect(2)[2]
    assert wide.res_list[2] > baseline.res_list[2]
    assert wide.rate_list[2] > baseline.rate_list[2]
    assert square.res_list[3] > wide.res_list[3]
    assert square.close == (592, 668, 104, 40)
    assert square.box == (140, 256, 440, 208)


@pytest.mark.parametrize("entry,settings", [
    ("1920x1080@60.000", ("1920x1080@60.000", None)),
    ({"mode": "1920x1080@60", "transform": "90"}, ("1920x1080@60.000", "90")),
    ({"mode": "640x480@60.000", "transform": "270"}, (None, "270")),
    ({"mode": ["garbage"], "transform": "180"}, (None, "180")),
    ({"mode": "1920x1080@60.000", "transform": {"bad": 90}}, ("1920x1080@60.000", None)),
    ({"mode": "1920x1080@nan", "transform": 90}, (None, None)),
    ([], (None, None)),
])
def test_saved_settings_support_old_and_new_entries(entry, settings):
    ext = monitor(1920, 1080)
    Path(display.MODES_FILE).write_text(json.dumps({display.monitor_key(ext): entry}), encoding="utf-8-sig")
    assert display.saved_settings(ext) == settings


@pytest.mark.parametrize("garbage", ["", "{ truncated", "null", "[1,2,3]"])
def test_saved_settings_tolerate_garbage(garbage):
    Path(display.MODES_FILE).write_text(garbage, encoding="utf-8")
    assert display.saved_settings(monitor(1920, 1080)) == (None, None)


def test_save_replaces_synced_file_and_preserves_the_other_monitors(monkeypatch):
    ext = monitor(1920, 1080)
    path = Path(display.MODES_FILE)
    old = {"Old monitor": "640x480@60.000", "Other monitor": {"mode": "720x480@60.000", "transform": "180"}}
    path.write_text(json.dumps(old), encoding="utf-8")
    fsync, replace = os.fsync, os.replace
    stages = []

    def sync(fd):
        stages.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        fsync(fd)

    def commit(source, target):
        assert json.loads(path.read_text(encoding="utf-8")) == old
        assert Path(source).parent == path.parent
        assert Path(target) == path
        stages.append("rename")
        replace(source, target)

    monkeypatch.setattr(display.os, "fsync", sync)
    monkeypatch.setattr(display.os, "replace", commit)
    display.save_spec(ext, "1920x1080@60.000", "90")
    assert stages == ["file", "rename", "directory"]
    assert json.loads(path.read_text(encoding="utf-8")) == {
        **old, display.monitor_key(ext): {"mode": "1920x1080@60.000", "transform": "90"}
    }


def test_failed_rename_leaves_the_saved_pair_and_no_temporary_file(monkeypatch):
    ext = monitor(1920, 1080)
    display.save_spec(ext, "1920x1080@60.000", "180")

    def fail(*_):
        raise OSError("no space")

    monkeypatch.setattr(display.os, "replace", fail)
    with pytest.raises(OSError):
        display.save_spec(ext, "1920x1080@60.000", "90")
    assert display.saved_settings(ext) == ("1920x1080@60.000", "180")
    path = Path(display.MODES_FILE)
    assert set(path.parent.glob(path.name + ".*")) == {path.with_suffix(".lock")}


def test_mode_args_only_send_a_transform_when_specified():
    ext = monitor(1920, 1080, transform="270")
    assert display.mode_args(ext) == ["--mode", "1920x1080@60.000Hz"]
    assert display.mode_args(ext, "1920x1080@239.998", "90") == [
        "--mode", "1920x1080@239.998Hz", "--transform", "90"]
    assert display.mode_args(ext, "640x480", "normal") == ["--mode", "640x480", "--transform", "normal"]
    assert display.mode_args(dict(ext, modes=[])) == ["--preferred"]


def simulated_compositor(monkeypatch, ext, panel, *, reject=lambda args: False):
    """Keep transforms across disable/enable, but report them only while an output is on."""
    state = {o["name"]: o for o in (ext, panel)}
    calls = []

    def outputs(timeout=5):
        outs = deepcopy(state)
        for o in outs.values():
            if not o["enabled"]:
                o.pop("transform")
                for md in o["modes"]:
                    md["current"] = False
        return outs

    def randr(_, name, *args):
        calls.append((name, *args))
        o = state[name]
        if reject(args):
            return False
        if "--off" in args:
            o["enabled"] = False
            return True
        o["enabled"] = True
        if "--mode" in args:
            spec = args[args.index("--mode") + 1].removesuffix("Hz")
            for md in o["modes"]:
                mode_spec = display.mode_spec(md)
                md["current"] = spec in (mode_spec, mode_spec.split("@")[0])
        if "--transform" in args:
            o["transform"] = args[args.index("--transform") + 1]
        if "--pos" in args:
            x, y = map(int, args[args.index("--pos") + 1].split(","))
            o["position"] = {"x": x, "y": y}
        return True

    monkeypatch.setattr(display, "outputs", outputs)
    monkeypatch.setattr(display, "randr", randr)
    monkeypatch.setattr(display, "mako_reload", lambda: None)
    return calls


def picker_state(ext, layout="extend"):
    st = {"ext": deepcopy(ext), "current": layout, "confirm": None}
    display.sync_selection(st)
    return st


def test_rotation_only_enables_test_and_keep(monkeypatch):
    ext = monitor(1920, 1080)
    wallpapers = []
    monkeypatch.setattr(display, "refresh_wallpaper", lambda: wallpapers.append(ext["enabled"]))
    panel = handheld()
    calls = simulated_compositor(monkeypatch, ext, panel)
    st = picker_state(ext)
    assert display.candidate(st) is None
    st["rotation_sel"] = "90"
    assert display.candidate(st) == ("1920x1080@60.000", "90")
    display.test_mode(st)
    assert st["confirm"]["transform"] == "90"
    assert calls[-1] == (ext["name"], "--on", "--mode", "1920x1080@60.000Hz", "--transform", "90",
                         "--pos", display.FAR)
    assert not Path(display.MODES_FILE).exists()
    display.end_test(st, display.confirm_click("keep", 1))
    assert not ext["enabled"]
    assert st["kept"]
    assert st["notice"] == "Kept. Close to use it on the monitor."
    assert display.saved_settings(ext) == ("1920x1080@60.000", "90")
    monkeypatch.setattr(display, "mode", lambda: "extend")
    applied = display.apply()
    assert panel["position"] == {"x": 220, "y": 1920}
    assert display.result_text("extend", applied) == "Extend · 1920x1080 @ 60 Hz · rotated 90°"
    assert wallpapers == [True, False, True]  # test, picker restored, final layout


def test_mode_only_keep_preserves_an_unsaved_current_transform(monkeypatch):
    ext = monitor(1920, 1080, transform="270")
    ext["modes"].append({"width": 1920, "height": 1080, "refresh": 59.94})
    calls = simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    st["rate_sel"] = 59.94
    assert st["rotation"] == "270"
    display.test_mode(st)
    assert st["confirm"]["transform"] == "270"
    assert "--transform" not in calls[0]
    display.end_test(st, True)
    assert display.saved_settings(ext) == ("1920x1080@59.940", None)
    assert ext["transform"] == "270"


def test_mirror_mode_test_keeps_the_saved_rotation_for_other_layouts(monkeypatch):
    ext = monitor(1920, 1080, transform="normal")
    ext["modes"].append({"width": 1920, "height": 1080, "refresh": 59.94})
    display.save_spec(ext, "1920x1080@60.000", "90")
    calls = simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext, "mirror")
    st["rate_sel"] = 59.94
    display.test_mode(st)
    assert st["confirm"]["transform"] == "normal"
    assert calls[0][calls[0].index("--transform") + 1] == "normal"
    display.end_test(st, True)
    assert display.saved_settings(ext) == ("1920x1080@59.940", "90")


@pytest.mark.parametrize("changed", ["mode", "transform", "identity"])
def test_test_readback_mismatch_prevents_keep_and_restores_the_previous_pair(monkeypatch, changed):
    ext = monitor(1920, 1080, transform="180")
    display.save_spec(ext, "1920x1080@60.000", "180")
    ext["modes"].append({"width": 1280, "height": 720, "refresh": 60.0})
    calls = simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    st["rotation_sel"] = "90"
    real_randr = display.randr

    def changed_randr(*args):
        result = real_randr(*args)
        if "90" in args:
            if changed == "mode":
                ext["modes"][0]["current"] = False
                ext["modes"][1]["current"] = True
            elif changed == "transform":
                ext["transform"] = "270"
            else:
                ext["serial"] = "02"
        return result

    monkeypatch.setattr(display, "randr", changed_randr)
    display.test_mode(st)
    assert st["confirm"] is None
    assert st["error"] == "Couldn't apply this rotation"
    assert display.saved_settings(st["ext"]) == ("1920x1080@60.000", "180")
    if changed == "identity":
        assert len(calls) == 1
    else:
        assert calls[1] == (ext["name"], "--on", "--mode", "1920x1080@60.000Hz", "--transform", "180",
                            "--pos", display.FAR)
        assert display.current_mode(ext) == ext["modes"][0]
        assert ext["transform"] == "180"
        assert not ext["enabled"]


def test_right_click_over_keep_cancels_like_stock_b(monkeypatch):
    ext = monitor(1920, 1080, transform="270")
    simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    st["rotation_sel"] = "90"
    display.test_mode(st)
    assert st["confirm"]
    assert display.confirm_click("keep", 2) is None
    assert display.confirm_click("keep", 3) is False
    display.end_test(st, display.confirm_click("keep", 3))
    assert not st.get("notice")
    assert not Path(display.MODES_FILE).exists()
    assert not ext["enabled"] and ext["transform"] == "270"


@pytest.mark.parametrize("event", ["timeout", "replacement", "unplug", "session ends"])
def test_cancelled_confirmations_leave_the_saved_file_unchanged(monkeypatch, event):
    ext = monitor(1920, 1080, transform="180")
    display.save_spec(ext, "1920x1080@60.000", "180")
    before = Path(display.MODES_FILE).read_bytes()
    calls = simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    st["rotation_sel"] = "90"
    display.test_mode(st)
    assert st["confirm"]
    if event == "timeout":
        deadline = st["confirm"]["deadline"]
        monkeypatch.setattr(display.time, "monotonic", lambda: deadline)
    elif event == "replacement":
        ext["serial"] = "02"
    elif event == "unplug":
        monkeypatch.setattr(display, "outputs", lambda timeout=5: {display.INTERNAL: handheld()})
    display.end_test(st, event != "session ends")
    assert Path(display.MODES_FILE).read_bytes() == before
    if event in ("replacement", "unplug"):
        assert len(calls) == 1
    else:
        assert not ext["enabled"] and ext["transform"] == "180"


@pytest.mark.parametrize("saved", [None, "90"])
@pytest.mark.parametrize("leave_for", ["extend", "monitor"])
def test_mirror_uses_normal_and_restores_the_saved_or_original_transform(monkeypatch, saved, leave_for):
    ext = monitor(1920, 1080, transform="270")
    ext["modes"].append({"width": 640, "height": 480, "refresh": 60.0})
    panel = handheld(480, 640, transform="90")
    calls = simulated_compositor(monkeypatch, ext, panel)
    layout = "mirror"
    monkeypatch.setattr(display, "mode", lambda: layout)
    if saved:
        display.save_spec(ext, "1920x1080@60.000", saved)
    snapshot = deepcopy(ext)
    ext["enabled"] = False
    display._apply(before_picker=snapshot)
    assert ext["transform"] == "normal"
    assert display.mode_spec(display.current_mode(ext)) == "640x480@60.000"
    display._apply()
    layout = leave_for
    display._apply(osk=True)
    assert ext["transform"] == (saved or "270")
    assert panel["transform"] == "90"
    assert all("--transform" not in call for call in calls if call[0] == display.INTERNAL)
    assert panel["position"] == ({"x": 220, "y": 1920} if leave_for == "extend" else {"x": 4000, "y": 0})
    assert display.mirror_transforms() == {}
    if leave_for == "monitor":
        display._apply(osk=False)
        assert not panel["enabled"]
        assert ext["transform"] == (saved or "270")


def test_fallback_repositions_the_rotated_panel_and_writes_applied_pointer_rectangles(monkeypatch):
    ext = monitor(1920, 1080, transform="270")
    ext["modes"].append({"width": 1280, "height": 720, "refresh": 60.0, "preferred": True})
    panel = handheld(480, 640, transform="90")
    ext["enabled"] = False
    display.save_spec(ext, "1920x1080@60.000", "90")
    monkeypatch.setattr(display, "mode", lambda: "extend")
    calls = simulated_compositor(monkeypatch, ext, panel, reject=lambda args: "1920x1080@60.000Hz" in args)
    applied = display.apply()
    assert [call[call.index("--transform") + 1] for call in calls if "--transform" in call] == [
        "90", "normal", "normal"]
    assert panel["position"] == {"x": 320, "y": 720}
    rects = json.loads(Path(display.POINTER_LAYOUT).read_text(encoding="utf-8"))
    assert rects == [{"name": "HDMI-A-1", "x": 0, "y": 0, "w": 1280, "h": 720, "scale": 1.836},
                     {"name": display.INTERNAL, "x": 320, "y": 720, "w": 640, "h": 480, "scale": 1.0}]
    assert display.result_text("extend", applied) == "Extend · 1280x720 @ 60 Hz"
    assert "transform=normal" in display.summary(applied)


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


def test_randr_reports_nonzero_exit(monkeypatch):
    def fail(cmd, check, timeout):
        assert check and timeout == 5
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(display.subprocess, "run", fail)
    assert display.randr("--output", "HDMI-A-1", "--off") is False


def test_missing_notify_send_does_not_raise(monkeypatch):
    def run(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(display.subprocess, "run", run)
    display.notify("hello")


def test_cards_rotation_and_mode_only_select_until_apply(monkeypatch):
    ext = monitor(1920, 1080)
    calls = simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    finished = []
    display.select_card(st, display.MODES.index("mirror"))
    assert display.layout_of(st) == "mirror" and st["current"] == "extend"
    assert display.pending(st) == ("mirror", None)
    assert display.pending_text(st) == "Mirror"
    assert not calls and not Path(display.MODES_FILE).exists()    # selecting changes nothing
    display.select_card(st, display.MODES.index("extend"))         # the layout in use: nothing pending
    assert display.pending(st) == (None, None) and display.pending_text(st) == ""
    display.select_card(st, display.MODES.index("monitor"))
    display.apply_selection(st, finished.append)
    assert finished == ["monitor"] and not calls                  # a layout alone applies without a test


def test_mirror_selection_ignores_rotation(monkeypatch):
    ext = monitor(1920, 1080, transform="90")
    simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    assert st["rotation"] == "90"
    display.select_card(st, display.MODES.index("mirror"))
    assert st["rotation"] == "normal" and st["rotation_sel"] is None and display.candidate(st) is None
    display.select_card(st, display.MODES.index("extend"))
    assert st["rotation"] == "90"


def test_apply_with_a_rotation_tests_first_and_finishes_only_on_keep(monkeypatch):
    ext = monitor(1920, 1080)
    simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    finished = []
    display.select_card(st, display.MODES.index("monitor"))
    st["rotation_sel"] = "90"
    assert display.pending_text(st) == "Monitor only, rotated 90°"
    display.apply_selection(st, finished.append)
    assert st["confirm"]["transform"] == "90" and not finished      # the test runs first
    assert not display.finish_after_test(st, display.end_test(st, False), finished.append)
    assert not finished and display.pending(st)[0] == "monitor"     # switched back: still selected
    st["rotation_sel"] = "90"
    display.apply_selection(st, finished.append)
    assert display.finish_after_test(st, display.end_test(st, True), finished.append)
    assert finished == ["monitor"] and display.saved_settings(ext) == ("1920x1080@60.000", "90")


def test_test_button_keep_does_not_close(monkeypatch):
    ext = monitor(1920, 1080)
    simulated_compositor(monkeypatch, ext, handheld())
    st = picker_state(ext)
    finished = []
    st["rotation_sel"] = "180"
    display.test_mode(st)                                          # Test, not Apply
    assert not display.finish_after_test(st, display.end_test(st, True), finished.append)
    assert not finished and display.pending(st) == (None, None)
