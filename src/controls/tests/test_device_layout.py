"""Profile-dependent choices and pixel-art geometry, without a display."""
import sys
from pathlib import Path
from types import ModuleType

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handtop_controls import actions, art, device  # noqa: E402


@pytest.mark.parametrize("sticks,lid", [(True, False), (False, False), (False, True), (True, True)])
def test_capabilities_from_profile(monkeypatch, sticks, lid):
    profile = ModuleType("handtop_profile")
    profile.load = lambda: {"input.lid": lid}
    display = ModuleType("handtop_profile.display")
    display.has_sticks = lambda: sticks
    monkeypatch.setitem(sys.modules, "handtop_profile", profile)
    monkeypatch.setitem(sys.modules, "handtop_profile.display", display)
    assert device.capabilities() == (sticks, lid)


def test_missing_helper_uses_h_controls(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "handtop_profile.display", None)
    assert device.capabilities() == (True, False)
    assert len(caplog.records) == 1
    assert "profile helper unavailable" in caplog.text


def test_missing_profile_uses_h_controls_without_reloading(monkeypatch):
    profile = ModuleType("handtop_profile")
    profile.load = lambda: None
    display = ModuleType("handtop_profile.display")
    display.has_sticks = lambda: pytest.fail("The missing profile was already checked")
    monkeypatch.setitem(sys.modules, "handtop_profile", profile)
    monkeypatch.setitem(sys.modules, "handtop_profile.display", display)
    assert device.capabilities() == (True, False)


def test_buttons_and_actions_match_available_hardware():
    assert actions.button_actions("y", True) == actions.SIMPLE
    assert actions.button_actions("up", True) == [("pointer", "Move the pointer")] + actions.SIMPLE
    assert actions.button_actions("y", False) == [
        ("scroll_modifier", "Hold: D-pad scrolls"),
    ] + actions.SIMPLE
    assert actions.describe("scroll_modifier") == "Hold: D-pad scrolls"
    assert {"copy", "paste"} <= dict(actions.button_actions("y", False)).keys()
    assert all(actions.available(k, True) for k, _ in actions.BUTTONS)
    assert all(not actions.available(k, False) for k in ("l3", "r3", "a+l3", "r3+down"))
    assert actions.available("y+down", False)
    assert "when a stick drifts" in actions.warning("up", True)
    assert actions.warning("up", False).startswith("The D-pad moves the pointer in desktop mode.")


@pytest.mark.parametrize("width,extra", [(618, 0), (640, 0), (641, 0), (698, 29), (720, 40), (1280, 320)])
def test_art_width_changes_in_whole_pixels(width, extra):
    assert art.extra_width(width) == extra


def test_wider_art_moves_the_right_targets_without_changing_their_size():
    painter = art.Painter()
    painter.face = {}
    baseline = painter.hit_areas()
    painter.extra_width = art.extra_width(720)
    wide = painter.hit_areas()
    for button in ("l1", "l2", "l3", "select"):
        assert wide[button] == baseline[button]
    for button in ("r1", "r2", "r3", "start"):
        x0, y0, x1, y1 = baseline[button]
        assert wide[button] == (x0 + 40, y0, x1 + 40, y1)
    painter.show_sticks = False
    assert painter.hit_areas() == {k: v for k, v in wide.items() if k not in ("l3", "r3")}
