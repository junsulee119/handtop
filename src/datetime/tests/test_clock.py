import os
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handtop_datetime import clock


WAYBAR = Path(__file__).resolve().parents[3] / "overlay/usr/local/bin/rg35xxh-waybar"


@pytest.fixture
def config(monkeypatch, tmp_path):
    home = tmp_path / "home"
    config_home = tmp_path / "config"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.delenv("WAYBAR_CONFIG_DIR", raising=False)
    return home, config_home


def selected_format():
    return subprocess.check_output(["dash", str(WAYBAR), "--clock-format"], text=True, timeout=3).strip()


@pytest.mark.parametrize(("saved", "expected"), [(None, "24"), ("24", "24"), ("12", "12"), ("odd", "24")])
def test_reads_narrow_clock_preference(config, saved, expected):
    _home, config_home = config
    pref = config_home / "rg35xxh/clock-format"
    if saved is not None:
        pref.parent.mkdir(parents=True)
        pref.write_text(saved + "\n", encoding="ascii")
    assert selected_format() == expected


@pytest.mark.parametrize("path", ["xdg", "default", "legacy", "explicit"])
def test_user_waybar_config_takes_precedence(config, path, monkeypatch):
    home, config_home = config
    pref = config_home / "rg35xxh/clock-format"
    pref.parent.mkdir(parents=True)
    pref.write_text("12\n", encoding="ascii")
    locations = {
        "xdg": config_home / "waybar/config.jsonc",
        "default": home / ".config/waybar/config",
        "legacy": home / "waybar/config.jsonc",
        "explicit": home / "panel/config",
    }
    user_config = locations[path]
    user_config.parent.mkdir(parents=True)
    user_config.write_text("{}", encoding="ascii")
    if path == "explicit":
        monkeypatch.setenv("WAYBAR_CONFIG_DIR", str(user_config.parent))
    assert selected_format() == "custom"
    assert pref.read_text(encoding="ascii") == "12\n"


def test_css_alone_does_not_override_format(config):
    _home, config_home = config
    (config_home / "waybar").mkdir(parents=True)
    (config_home / "waybar/style.css").touch()
    assert selected_format() == "24"


def test_one_reload_per_change(config, monkeypatch):
    _home, config_home = config
    pref = config_home / "rg35xxh/clock-format"
    reloads = []

    def waybar(option):
        if option == "--clock-format":
            return selected_format()
        assert option == "--reload"
        reloads.append(pref.read_text(encoding="ascii").strip())

    monkeypatch.setattr(clock, "_waybar", waybar)
    for selection in ("12", "24", "12", "12"):
        assert clock.set_format(selection) == (selection, True)
    assert reloads == ["12", "24", "12"]
    assert list(pref.parent.iterdir()) == [pref]
    assert os.stat(pref).st_mode & 0o777 == 0o600


def test_no_write_or_reload_with_user_config(config, monkeypatch):
    home, config_home = config
    (home / "waybar").mkdir(parents=True)
    (home / "waybar/config").touch()

    def waybar(option):
        assert option == "--clock-format"
        return selected_format()

    monkeypatch.setattr(clock, "_waybar", waybar)
    assert clock.set_format("12") == ("custom", True)
    assert not (config_home / "rg35xxh/clock-format").exists()


def test_reload_failure_keeps_preference(config, monkeypatch):
    _home, config_home = config

    def waybar(option):
        if option == "--clock-format":
            return "24"
        raise subprocess.CalledProcessError(1, ["rg35xxh-waybar", option])

    monkeypatch.setattr(clock, "_waybar", waybar)
    assert clock.set_format("12") == ("12", False)
    assert (config_home / "rg35xxh/clock-format").read_text(encoding="ascii") == "12\n"
