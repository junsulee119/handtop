"""Exercise the two installed shell entry points with fake profiles and commands."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

BIN = Path(__file__).resolve().parents[3] / "overlay/usr/local/bin"
pytestmark = pytest.mark.skipif(not shutil.which("dash"), reason="requires dash")


@pytest.fixture
def launcher(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    commands = {
        "pgrep": 'echo "pgrep $*" >> "$CALLS"; [ "${DRAWER_OPEN:-0}" = 1 ]',
        "nwg-drawer": 'printf "%s\\n" "$@"',
        "notify-send": 'echo "notify-send $*" >> "$CALLS"',
        "sleep": 'echo "sleep $*" >> "$CALLS"',
    }
    for name, body in commands.items():
        command = fake_bin / name
        command.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        command.chmod(0o755)
    state = tmp_path / "state"
    theme = state / "rg35xxh/theme"
    theme.mkdir(parents=True)
    (theme / "nwg-drawer.css").write_text("window {}\n", encoding="utf-8")
    fake_pkg = tmp_path / "handtop_profile"
    fake_pkg.mkdir()
    (fake_pkg / "__init__.py").touch()
    calls = tmp_path / "calls"
    calls.touch()
    env = {
        **os.environ, "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_STATE_HOME": str(state), "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "CALLS": str(calls), "DRAWER_OPEN": "0",
        "GDK_BACKEND": "wayland", "WAYLAND_DISPLAY": str(tmp_path / "unavailable"),
    }

    def run(name, width=640, sticks=True, available=True, **overrides):
        if available:
            (fake_pkg / "display.py").write_text(
                f"def internal_size(): return ({width}, 480)\n"
                f"def has_sticks(): return {sticks!r}\n", encoding="utf-8",
            )
        result = subprocess.run(["dash", str(BIN / name)], env={**env, **overrides},
                                capture_output=True, text=True, timeout=5)
        return result, calls.read_text(encoding="utf-8").splitlines()

    return run


@pytest.mark.parametrize("width,columns", [(640, 4), (720, 4), (800, 5), (1280, 8), (100, 1)])
def test_drawer_columns_keep_the_existing_flags(launcher, width, columns):
    result, calls = launcher("rg35xxh-drawer", width=width)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == (
        f"-s handtop.css -c {columns} -is 56 -spacing 4 -nofs -nocats "
        "-closebtn right -fm thunar -term foot -ovl"
    ).split()
    assert calls == ["pgrep -x nwg-drawer"]


def test_drawer_toggle_does_not_need_a_profile(launcher):
    result, _ = launcher("rg35xxh-drawer", available=False, DRAWER_OPEN="1")
    assert result.returncode == 0
    assert result.stdout.strip() == "-close"
    assert not result.stderr


def test_missing_drawer_helper_keeps_four_columns(launcher):
    result, _ = launcher("rg35xxh-drawer", available=False)
    assert result.returncode == 0
    assert result.stdout.splitlines()[3] == "4"
    assert result.stderr.count("profile helper unavailable") == 1


def test_no_sticks_exits_before_looking_up_the_daemon(launcher):
    result, calls = launcher("rg35xxh-recenter-sticks", sticks=False)
    assert result.returncode == 0
    assert calls == ["notify-send -t 4000 Re-center sticks This model has no analog sticks."]


@pytest.mark.parametrize("available", [True, False])
def test_recenter_with_sticks_still_checks_for_the_daemon(launcher, available):
    result, calls = launcher("rg35xxh-recenter-sticks", available=available)
    assert result.returncode == 1
    assert calls == [r"pgrep -x -f python3 -m rg35xxh_inputd\.daemon",
                     "notify-send -t 4000 Re-center sticks Input daemon is not running"]
    assert result.stderr.count("profile helper unavailable") == int(not available)
