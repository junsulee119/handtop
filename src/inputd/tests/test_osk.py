"""Output selection and panel sizing without a Wayland session."""
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def load_osk(monkeypatch):
    gi = ModuleType("gi")
    gi.require_version = lambda *args: None
    repository = ModuleType("gi.repository")
    repository.Gdk = SimpleNamespace(Display=SimpleNamespace(get_default=lambda: None))
    repository.GLib = repository.Gtk = repository.GtkLayerShell = SimpleNamespace()
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    monkeypatch.setattr(sys, "path", sys.path.copy())

    def load(output="DSI-1"):
        monkeypatch.setitem(sys.modules, "handtop_profile", ModuleType("handtop_profile"))
        helper = ModuleType("handtop_profile.display")
        helper.internal_output = lambda: output
        monkeypatch.setitem(sys.modules, "handtop_profile.display", helper if output else None)
        path = Path(__file__).resolve().parents[1] / "rg35xxh_inputd" / "osk.py"
        spec = importlib.util.spec_from_file_location("osk_under_test", path)
        osk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(osk)
        return osk

    return load


@pytest.mark.parametrize(("output", "outputs", "index"), [
    ("DSI-1", [("HDMI-A-1", "Portable HDMI", 80), ("DSI-1", "Unknown", 0)], 1),
    ("DSI-1", [(None, "DSI-1", 70), ("DSI-1", "Unknown", 0)], 1),
    ("DSI-1", [(None, "Unknown", 70), (None, "DSI-1", 0)], 1),
    ("HEADLESS-1", [("HEADLESS-2", "Unknown", 0), ("HEADLESS-1", "Unknown", 0)], 1),
    ("DSI-1", [("HDMI-A-1", "Portable HDMI", 70), (None, "Handheld", 81)], 1),
    ("DSI-1", [("HDMI-A-1", "DSI-1", 70), (None, "Unknown", 0)], None),
])
def test_internal_monitor(load_osk, monkeypatch, output, outputs, index):
    osk = load_osk(output)
    connectors = [connector for connector, _, _ in outputs]
    monitors = [
        SimpleNamespace(get_model=lambda model=model: model,
                        get_width_mm=lambda width_mm=width_mm: width_mm)
        for _, model, width_mm in outputs
    ]
    screen = SimpleNamespace(get_monitor_plug_name=connectors.__getitem__)
    display = SimpleNamespace(get_n_monitors=lambda: len(monitors),
                              get_monitor=monitors.__getitem__,
                              get_default_screen=lambda: screen)
    monkeypatch.setattr(osk.Gdk.Display, "get_default", lambda: display)
    assert osk._internal_monitor(osk.internal_output()) is (None if index is None else monitors[index])


def test_missing_profile_helper(load_osk, monkeypatch, caplog):
    monkeypatch.delenv("HANDTOP_INTERNAL_OUTPUT", raising=False)
    osk = load_osk(None)
    assert osk.internal_output() == "DSI-1"
    monkeypatch.setenv("HANDTOP_INTERNAL_OUTPUT", "HEADLESS-1")
    assert osk.internal_output() == "HEADLESS-1"
    assert caplog.text.count("handtop_profile.display unavailable") == 1


def test_panel_glyph_follows_width(load_osk):
    osk = load_osk()
    keyboard = osk.OnScreenKeyboard.__new__(osk.OnScreenKeyboard)
    classes = set()
    context = SimpleNamespace(add_class=classes.add, remove_class=classes.discard)
    window = SimpleNamespace(get_style_context=lambda: context)
    for width, compact in ((640, True), (720, False), (640, True)):
        keyboard._on_size_allocate(window, SimpleNamespace(width=width))
        assert ("compact" in classes) is compact
