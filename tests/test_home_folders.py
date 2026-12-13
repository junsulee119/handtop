"""Exercise the login unit against a disposable home, never the caller's."""
from configparser import ConfigParser
import os
from pathlib import Path
import shutil
import subprocess

import pytest


TOP = Path(__file__).resolve().parents[1]
FOLDERS = {"Downloads", "Music", "Pictures", "Videos"}


@pytest.mark.parametrize("existing", [False, True])
def test_home_folders(tmp_path, existing):
    unit = ConfigParser()
    unit.read(TOP / "overlay/etc/systemd/user/handtop-user-dirs.service")
    service = unit["Service"]
    program = service["ExecStart"]
    if not shutil.which(program):
        pytest.skip("install xdg-user-dirs to exercise the real updater")
    assert unit["Install"]["WantedBy"] == "default.target"
    assert service["Environment"] == "LC_ALL=C XDG_CONFIG_DIRS=/etc/xdg/handtop:/etc/xdg"
    env = dict(HOME=str(tmp_path), LANG="ko_KR.UTF-8", LANGUAGE="ko", PATH=os.defpath)
    env.update(item.split("=", 1) for item in service["Environment"].split())
    env["XDG_CONFIG_DIRS"] = str(TOP / "overlay/etc/xdg/handtop") + ":/etc/xdg"

    def login():
        subprocess.run([program], env=env, check=True, timeout=10)
        return (tmp_path / ".config/user-dirs.dirs").read_text()

    saved = tmp_path / "Pictures/mine"
    music = tmp_path / "Music"
    if existing:
        saved.parent.mkdir()
        saved.write_text("keep")
        music.write_text("user file")
    config = login()
    assert {p.name for p in tmp_path.iterdir()} == FOLDERS | {".config"}
    if not existing:
        for name in FOLDERS:
            assert (tmp_path / name).is_dir()
            assert f'="$HOME/{name}"' in config
        assert login() == config
        return
    assert music.read_text() == "user file" and saved.read_text() == "keep"
    assert 'XDG_DOWNLOAD_DIR="$HOME/Downloads"' in config
    (tmp_path / "Videos").rmdir()
    for _ in range(2):
        config = login()
        assert 'XDG_VIDEOS_DIR="$HOME/"' in config
        assert not (tmp_path / "Videos").exists()
        assert music.read_text() == "user file" and saved.read_text() == "keep"


def test_image_package_boundary():
    def packages(name):
        lines = (TOP / f"build/packages/{name}.list").read_text().splitlines()
        return {line.split("#")[0].strip() for line in lines}

    games = {"chocolate-doom", "freedoom"}
    assert "xdg-user-dirs" in packages("desktop")
    assert games <= packages("image")
    assert games.isdisjoint(packages("base") | packages("desktop"))
