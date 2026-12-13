from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handtop_doom import games


def settings(path):
    return dict(line.split(maxsplit=1) for line in path.read_text().splitlines())


@pytest.mark.parametrize("sticks", [0, 1, 2])
def test_first_launch(tmp_path, sticks):
    directory = tmp_path / "chocolate-doom"
    games.seed_config(directory, sticks)
    main = settings(directory / "default.cfg")
    extra = settings(directory / "chocolate-doom.cfg")
    assert main["use_joystick"] == "1" and main["use_mouse"] == "0"
    assert extra["joystick_guid"] == '"030081b85e0400008e02000010010000"'
    assert "joystick_index" not in extra
    assert extra["fullscreen"] == "1"
    assert extra["fullscreen_width"] == extra["fullscreen_height"] == "0"
    assert extra["joyb_menu_activate"] == "6"
    assert extra["joystick_physical_button6"] == ("6" if sticks else "7")
    assert extra["use_gamepad"] == ("1" if sticks else "0")
    assert extra["joystick_x_axis"] == ("0" if sticks else "131328")
    assert extra["joystick_strafe_axis"] == ("2" if sticks == 2 else "-1")
    before = {p: p.stat().st_mtime_ns for p in directory.iterdir()}
    games.seed_config(directory, 0)
    assert before == {p: p.stat().st_mtime_ns for p in directory.iterdir()}


@pytest.mark.parametrize("existing", ["default.cfg", "chocolate-doom.cfg"])
def test_partial_and_edited_config(tmp_path, existing):
    (tmp_path / existing).write_bytes(b"my edit\r\n")
    games.seed_config(tmp_path, 2)
    assert (tmp_path / existing).read_bytes() == b"my edit\r\n"
    assert len(list(tmp_path.glob("*.cfg"))) == 2


def test_link_and_racing_setup(tmp_path, monkeypatch):
    (tmp_path / "default.cfg").symlink_to(tmp_path / "absent")

    def race(source, dest):
        dest.write_text("setup")
        raise FileExistsError

    monkeypatch.setattr(games.os, "link", race)
    games.seed_config(tmp_path, 2)
    assert not (tmp_path / "absent").exists()
    assert (tmp_path / "chocolate-doom.cfg").read_text() == "setup"
    assert len(list(tmp_path.iterdir())) == 2


def test_missing_game(tmp_path):
    assert all(not row.command and row.reason for row in games.entries(tmp_path, []))


def test_engines_and_data(tmp_path):
    for engine in ("doom", "setup", "heretic", "hexen", "strife"):
        program = tmp_path / ("chocolate-" + engine)
        program.touch()
        program.chmod(0o755)
    missing = games.entries(tmp_path, [])
    assert missing[0].reason == missing[1].reason == "needs Freedoom"
    assert missing[2].command == (str(tmp_path / "chocolate-setup"),)
    assert all(row.reason == "needs the game's data files" for row in missing[3:])
    files = ("freedoom1.wad", "freedoom2.wad", "Heretic.WAD", "HEXEN.WAD", "STRIFE1.WAD")
    for name in files:
        (tmp_path / name).touch()
    rows = games.entries(tmp_path, [tmp_path / "absent", tmp_path])
    for row, engine, file in zip(rows[:2] + rows[3:], ("doom", "doom", "heretic", "hexen", "strife"), files):
        assert row.command == (str(tmp_path / ("chocolate-" + engine)), "-iwad", str(tmp_path / file))
        assert not row.reason


def test_user_and_explicit_wads(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    directory = tmp_path / "games/doom"
    directory.mkdir(parents=True)
    (directory / "heretic1.wad").touch()
    file = tmp_path / "hexen.wad"
    file.touch()
    monkeypatch.setenv("DOOMWADPATH", str(file))
    monkeypatch.delenv("DOOMWADDIR", raising=False)
    wads = games.find_wads(games.wad_paths())
    assert wads["hexen.wad"] == str(file)
    assert wads["heretic1.wad"] == str(directory / "heretic1.wad")
